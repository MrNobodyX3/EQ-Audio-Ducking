"""Inspect source audio and assemble the two timeline lanes at sample precision."""

from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass, replace
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import numpy as np

from beats import detect_beats
from duck_music import (
    audio_format, commit_output, decoded, render_layers, validate_output, write_float_wav,
)

LANES = ("Dialogue", "Music")
PEAK_RATE = 8000
FADE_CURVES = ("linear", "smooth", "fast", "slow")


@dataclass(frozen=True)
class Asset:
    path: Path
    duration: int  # milliseconds
    rate: int
    channels: int
    peaks: bytes
    beats: tuple = ()


@dataclass(frozen=True)
class Clip:
    key: int
    lane: str
    asset: Asset
    start: int
    source_in: int
    source_out: int
    gain: float = 1.0
    fade_in: int = 0
    fade_out: int = 0
    in_curve: str = "linear"
    out_curve: str = "linear"
    # Source-relative milliseconds and absolute control levels between zero and one.
    points: tuple[tuple[int, float], ...] = ()

    # A split may retain only part of a fade. Keep its original curve domain.
    in_skip: int | None = None
    out_skip: int | None = None

    @property
    def length(self):
        return self.source_out - self.source_in

    @property
    def end(self):
        return self.start + self.length

    @property
    def fades(self):
        fade_in = min(self.fade_in - (self.in_skip or 0), self.length)
        return fade_in, min(self.fade_out - (self.out_skip or 0), self.length - fade_in)

    def fade_domain(self, incoming):
        # Regular trims shorten the whole curve. A split keeps the original scale.
        skip = self.in_skip if incoming else self.out_skip
        if skip is None:
            return 0, self.fades[0 if incoming else 1]
        return skip, self.fade_in if incoming else self.fade_out

    @property
    def has_volume(self):
        if not self.points:
            return self.gain > 0
        return (any(level > 0 for time, level in self.points if self.source_in < time < self.source_out)
                or point_level(self, self.source_in) > 0 or point_level(self, self.source_out) > 0)


def split_clip(clip, position, key):
    """Split in timeline milliseconds, retaining source-relative automation."""
    if not clip.start < position < clip.end:
        raise ValueError("Choose a point inside the clip.")
    offset = position - clip.start
    source = clip.source_in + offset
    remaining = clip.end - position
    fade_in, fade_out = clip.fades
    left = replace(clip, source_out=source, fade_out=0, out_skip=None)
    right = replace(clip, key=key, start=position, source_in=source, fade_in=0, in_skip=None)
    if offset < fade_in:
        skip, total = clip.fade_domain(True)
        left = replace(left, fade_in=total, in_skip=skip)
        right = replace(right, fade_in=total, in_skip=skip + offset)
    if remaining < fade_out:
        skip, total = clip.fade_domain(False)
        left = replace(left, fade_out=total, out_skip=skip + remaining)
        right = replace(right, fade_out=total, out_skip=skip)
    return left, right


def join_unedited_splits(clips):
    """Keep continuous sample rounding and EQ history until either half is edited."""
    joined, aliases = [], {}
    for clip in clips:
        if joined and joined[-1].end == clip.start and joined[-1].source_out == clip.source_in:
            left = joined[-1]
            whole = replace(left, source_out=clip.source_out, fade_out=clip.fade_out,
                            out_skip=clip.out_skip)
            if split_clip(whole, clip.start, clip.key) == (left, clip):
                joined[-1] = whole
                aliases[clip.key] = left.key
                continue
        joined.append(clip)
    return joined, aliases


def fade_shape(x, curve):
    if curve == "smooth":
        return x * x * (3 - 2 * x)
    if curve == "fast":
        return 1 - (1 - x) ** 2
    if curve == "slow":
        return x * x
    return x


def point_level(clip, source_ms):
    if not clip.points:
        return clip.gain
    points = clip.points
    if points[0][0] > 0:
        points = ((0, clip.gain), *points)
    if points[-1][0] < clip.asset.duration:
        points = (*points, (clip.asset.duration, clip.gain))
    times, levels = zip(*points)
    return np.interp(source_ms, times, levels)


def volume_level(clip, local_ms):
    return point_level(clip, clip.source_in + local_ms)


def clip_amplitude(clip, local_ms):
    gain = volume_level(clip, local_ms) ** 3
    fade_in, fade_out = clip.fades
    if fade_in:
        skip, total = clip.fade_domain(True)
        gain = gain * fade_shape(np.clip((local_ms + skip) / total, 0, 1), clip.in_curve)
    if fade_out:
        skip, total = clip.fade_domain(False)
        gain = gain * fade_shape(np.clip((clip.length - local_ms + skip) / total, 0, 1), clip.out_curve)
    return gain


def level_text(amplitude):
    if amplitude <= 0:
        return "Mute"
    return f"{20 * np.log10(amplitude):.1f} dB".replace("-", "−")


def duration_of(clips):
    return max((clip.end for clip in clips), default=0)


def music_spans(clips):
    return tuple((clip.start, clip.end) for clip in clips if clip.lane == "Music" and clip.has_volume)


def music_layers(clips):
    """Group clips that can safely share a render. Close edges can share an FFT window."""
    music = sorted((clip for clip in clips if clip.lane == "Music" and clip.has_volume),
                   key=lambda clip: clip.start)
    if (len({clip.gain for clip in music}) <= 1
            and not any(clip.points or any(clip.fades) for clip in music)):
        return [music]
    layers = []
    for clip in music:
        for layer in layers:
            if layer[-1].end + 64 <= clip.start:
                layer.append(clip)
                break
        else:
            layers.append([clip])
    return layers or [[]]


def layer_baseline(layer):
    # Extend each clip's boundary gain into gaps, switching at their midpoints.
    boundaries = [(left.end + right.start) / 2 for left, right in zip(layer, layer[1:])]

    def baseline(times):
        indices = np.searchsorted(boundaries, times)
        cuts = np.zeros(len(times), dtype=np.float32)
        for index in np.unique(indices):
            clip = layer[index]
            mask = indices == index
            amplitude = clip_amplitude(clip, np.clip(times[mask] - clip.start, 0, clip.length))
            with np.errstate(divide="ignore"):
                cuts[mask] = -20 * np.log10(amplitude)
        return cuts

    if layer and any(clip.gain != 1 or clip.points or any(clip.fades) for clip in layer):
        return baseline
    return None


def inspect_asset(path, *, find_beats=False):
    path = Path(path).resolve(strict=True)
    rate, channels = audio_format(path)
    with TemporaryDirectory(prefix="ducking-waveform-") as folder:
        with decoded(path, Path(folder) / "peaks.raw", PEAK_RATE, min(2, channels)) as samples:
            # Bound the number of displayed peaks even for long recordings.
            block_size = max(80, (len(samples) + 4095) // 4096)
            blocks, remainder = divmod(len(samples), block_size)
            full = samples[:blocks * block_size].reshape(blocks, -1) if blocks else None
            peaks = np.max(np.abs(full), axis=1) if blocks else np.empty(0)
            if remainder:
                peaks = np.append(peaks, np.max(np.abs(samples[-remainder:])))
            values = np.nan_to_num(peaks, nan=0).clip(0, 1)
            # Make quiet speech visible without changing the rendered levels.
            envelope = np.round(np.sqrt(values) * 255).astype(np.uint8).tobytes()
            beats = detect_beats(samples, PEAK_RATE) if find_beats else ()
            return Asset(path, max(1, round(len(samples) * 1000 / PEAK_RATE)),
                         rate, channels, envelope, beats)


def stem_channels(clips, lane):
    return 2 if any(clip.asset.channels > 1 for clip in clips if clip.lane == lane) else 1


def render_timeline(clips, folder, progress, *, settings=None, observe_layer=None):
    """Place each source once. Preview also needs the two unprocessed stems."""
    if not clips:
        raise ValueError("Add audio to the timeline first.")
    for clip in clips:
        if (clip.lane not in LANES or clip.start < 0
                or not 0 <= clip.source_in < clip.source_out <= clip.asset.duration):
            raise ValueError(f"Invalid timing for {clip.asset.path.name}.")

    rate = max(clip.asset.rate for clip in clips)

    def frame(milliseconds):
        return round(milliseconds * rate / 1000)

    frames = max(1, frame(duration_of(clips)))
    layers = music_layers(clips) if settings is not None else []
    preview = observe_layer is not None
    outputs = {}
    completed = 0
    lanes = LANES if layers else ("Dialogue",)
    total = sum(clip.lane in lanes for clip in clips)
    raw_paths = []
    with ExitStack() as stack:
        def allocate(name, channels):
            path = folder / f"{name}.raw"
            raw_paths.append(path)
            raw = np.memmap(path, mode="w+", dtype="<f4", shape=(frames, channels))
            stack.callback(raw._mmap.close)
            return raw

        dialogue = allocate("Dialogue", stem_channels(clips, "Dialogue"))
        music_channels = stem_channels(clips, "Music")
        original = allocate("Music", music_channels) if preview and len(layers) > 1 else None
        by_key = {}
        inputs = []
        for index, layer in enumerate(layers):
            raw = allocate(f"layer-{index}", music_channels)
            by_key.update((clip.key, raw) for clip in layer)
            # Merge overlapping spans so a shared layer is never summed twice.
            spans = deque()
            for start, end in music_spans(layer):
                begin, stop = frame(start), frame(end)
                if spans and begin <= spans[-1][1]:
                    begin, previous = spans.pop()
                    stop = max(stop, previous)
                spans.append((begin, stop))
            observer = observe_layer(layer) if preview else None
            inputs.append((raw, layer_baseline(layer), observer, spans))

        for lane in lanes:
            channels = stem_channels(clips, lane)
            # Reuse a single decode for repeated placements of the same file.
            groups = {}
            for clip in clips:
                if clip.lane == lane and clip.has_volume:
                    groups.setdefault(clip.asset.path, []).append(clip)
            for path, placements in groups.items():
                progress(f"Placing {path.name}…", (.22 if layers else .9) * completed / total)
                source_path = folder / "source.raw"
                with decoded(path, source_path, rate, channels) as samples:
                    for clip in placements:
                        raw = dialogue if lane == "Dialogue" else by_key[clip.key]
                        left = frame(clip.start)
                        source = frame(clip.source_in)
                        clip_frames = frame(clip.end) - left
                        count = min(clip_frames, len(samples) - source)
                        if count > 0:
                            # Only touch the pages needed for this placement.
                            for offset in range(0, count, 262144):
                                size = min(262144, count - offset)
                                block = samples[source + offset:source + offset + size]
                                if clip.points or clip.fade_in or clip.fade_out:
                                    milliseconds = (np.arange(offset, offset + size)
                                                    * (clip.length / max(1, clip_frames - 1)))
                                    block = block * clip_amplitude(clip, milliseconds)[:, None]
                                elif clip.gain != 1:
                                    block = block * clip.gain ** 3
                                section = slice(left + offset, left + offset + size)
                                raw[section] += block
                                if lane == "Music" and original is not None:
                                    original[section] += block
                        completed += 1
                source_path.unlink()

        def save(lane, path, channels):
            outputs[lane] = folder / f"{lane}.wav"
            write_float_wav(path, outputs[lane], rate, channels)

        if preview or not layers:
            save("Dialogue", dialogue.filename, dialogue.shape[1])
        if preview:
            music = original if original is not None else inputs[0][0]
            save("Music", music.filename, music_channels)
        if layers:
            settings.validate()
            raw_output = folder / "ducked.raw"
            raw_paths.append(raw_output)
            render_layers(inputs, dialogue, rate, settings, raw_output,
                          lambda stage, fraction: progress(stage, .22 + .75 * fraction))
            progress("Saving the music WAV…", .96)
            save("Ducked", raw_output, music_channels)

    for path in raw_paths:
        path.unlink()
    progress("Timeline ready.", 1.0)
    return outputs


def source_versions(clips):
    """Invalidate preview reuse when any source file changes on disk."""
    versions = {}
    for path in {clip.asset.path for clip in clips}:
        stat = path.stat()
        versions[path] = (stat.st_size, stat.st_mtime_ns, stat.st_ino)
    return versions


def export_timeline(clips, lane, output, settings, *, overwrite=False, progress, preview=None):
    if lane not in LANES or not any(clip.lane == lane for clip in clips):
        raise ValueError(f"Add a {lane.lower()} clip before exporting.")
    output = validate_output(output, {clip.asset.path for clip in clips}, overwrite)
    with TemporaryDirectory(dir=output.parent, prefix=".ducking-") as folder:
        if (lane == "Music" and preview is not None and preview[0].is_file()
                and preview[1] == source_versions(clips)):
            progress("Saving the previewed music stem…", .5)
            rendered = Path(folder) / "Ducked.wav"
            shutil.copyfile(preview[0], rendered)
        else:
            joined, _ = join_unedited_splits(clips)
            stems = render_timeline(joined, Path(folder), progress,
                                    settings=settings if lane == "Music" else None)
            rendered = stems["Ducked" if lane == "Music" else lane]
        commit_output(rendered, output, overwrite)
    progress("Export complete.", 1.0)
    return output

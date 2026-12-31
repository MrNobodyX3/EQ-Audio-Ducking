"""Regression checks for shared timeline renders and preview reuse."""

from dataclasses import replace
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

import numpy as np

from duck_music import Settings, decoded
from preview import prepare_timeline_preview
from project_file import load_project, save_project
from timeline_audio import Asset, Clip, clip_amplitude, export_timeline, source_versions, split_clip


def progress(stage, fraction):
    pass


@unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
class TimelineRenderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.settings = Settings(attack_ms=200, release_ms=340)
        self.voice = self.asset("voice.wav", 1)
        self.music = self.asset("music.wav", 2)
        self.dialogue = Clip(10, "Dialogue", self.voice, 0, 0, 3400)
        self.first = Clip(1, "Music", self.music, 100, 0, 1500, fade_out=140)
        self.second = Clip(2, "Music", self.music, 1200, 100, 1900, gain=.6, fade_in=60)

    def asset(self, name, channels):
        path = self.folder / name
        rng = np.random.default_rng(channels)
        with wave.open(str(path), "wb") as stream:
            stream.setparams((channels, 2, 16000, 0, "NONE", ""))
            stream.writeframes(rng.integers(-3000, 3000, (54400, channels), dtype="<i2").tobytes())
        return Asset(path, 3400, 16000, channels, b"")

    def render(self, name, clips, **options):
        output = self.folder / (name + ".wav")
        return export_timeline(clips, "Music", output, self.settings, overwrite=True,
                               progress=progress, **options)

    def samples(self, output):
        with decoded(output, output.with_suffix(".raw"), 16000, 2) as data:
            return data.copy()

    def test_layer_mix_matches_independent_renders_including_gaps(self):
        first = self.samples(self.render("a", [self.dialogue, self.first]))
        second = self.samples(self.render("b", [self.dialogue, self.second]))
        mix = self.samples(self.render("mix", [self.dialogue, self.first, self.second]))
        np.testing.assert_array_equal(mix, first + second)
        self.assertFalse(mix[:1600].any())
        self.assertFalse(mix[48000:].any())

    def test_splits_preserve_fades_automation_and_render_after_reopen(self):
        clip = replace(self.second, fade_in=400, fade_out=500, in_curve="slow",
                       out_curve="smooth", points=((160, .2), (700, .8), (1650, .35)))
        first, rest = split_clip(clip, clip.start + 123, 3)
        middle, last = split_clip(rest, clip.end - 230, 4)
        parts = (first, middle, last)
        for part in parts:
            times = np.arange(part.length + 1)
            np.testing.assert_allclose(clip_amplitude(part, times),
                                       clip_amplitude(clip, times + part.start - clip.start))
        for boundary in (clip.start, clip.end):
            with self.assertRaises(ValueError):
                split_clip(clip, boundary, 5)
        path = self.folder / "split.eqduck"
        save_project(path, (self.dialogue, *parts), self.settings, snap=True, beats=False,
                     zoom=1, offset=0, mode="Ducked", channel=-1, hear_dialogue=True, active=4)
        loaded, _, _ = load_project(path)
        whole = self.render("whole", [self.dialogue, clip])
        split = self.render("split", loaded)
        self.assertEqual(whole.read_bytes(), split.read_bytes())
        _, trace = prepare_timeline_preview(loaded, self.settings, self.folder, progress)
        self.assertEqual(set(trace.clip_cuts), {2, 3, 4})

    def test_preview_reuse_and_source_change(self):
        clips = [self.dialogue, self.first, self.second]
        tracks, trace = prepare_timeline_preview(clips, self.settings, self.folder, progress)
        self.assertEqual(trace.dialogue_target.shape[-1], 2)
        preview = tracks["Ducked", False], source_versions(clips)
        fresh = self.render("fresh", clips)
        with patch("timeline_audio.render_timeline", side_effect=AssertionError):
            reused = self.render("reused", clips, preview=preview)
        self.assertEqual(reused.read_bytes(), fresh.read_bytes())
        with wave.open(str(self.voice.path), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", ""))
            stream.writeframes(bytes(32000))
        changed = self.render("changed", clips, preview=preview)
        self.assertNotEqual(changed.read_bytes(), fresh.read_bytes())

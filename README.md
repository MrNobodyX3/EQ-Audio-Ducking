# EQ Audio Ducking

EQ Audio Ducking makes room for dialogue by lowering the music at the frequencies where the dialogue is present. Arrange audio in the desktop timeline, compare the original and ducked mixes, and export separate WAV files for music and dialogue.

## Start the desktop app

- **macOS:** double-click [`start-mac.command`](start-mac.command).
- **Windows:** double-click [`start-win.bat`](start-win.bat).

The desktop app requires Python 3.10 or later with NumPy and Tkinter. Install the Python dependency with `python3 -m pip install -r requirements.txt` on macOS or `py -3 -m pip install -r requirements.txt` on Windows. FFmpeg, FFprobe, and FFplay must be on `PATH`. On Windows, the launcher looks for `py` or `python` in Command Prompt.

Download the latest source ZIP from the [GitHub Releases](https://github.com/MrNobodyX3/EQ-Audio-Ducking/releases) page. It includes the Mac and Windows launchers; FFmpeg remains a separate install.

Use **Save** or **⌘S** on macOS / **Ctrl+S** on Windows to save your timeline as an `.eqduck` project. **Open…** or **⌘O** / **Ctrl+O** restores it, including the clips, trims, fades, volume points, EQ settings, and snap options. The project file references the original audio files; files beside the project are stored as relative paths, while files elsewhere keep their full paths. Keep those audio files available when reopening the project. The app prompts you to save unsaved edits before loading another project or closing.

When launched from a Git clone of this repository on `main`, the app checks GitHub in the background. If your copy is behind, click **Update available…** for instructions. Close the app, run `git pull --ff-only origin main` in the project folder, and reopen it. For a ZIP download, download a fresh copy from GitHub to update.

## Build your timeline

- Click **+ Dialogue…** or **+ Music…** and select one or more audio files. You can also click the prompt in an empty lane. New files are appended to the end of that lane.
- Drag a waveform to move the clip. Drag its edges to trim it or recover trimmed audio. Overlapping clips in the same track are summed.
- Select a clip and click **Duplicate** (Ctrl+D or ⌘D) to place a copy directly after it. Other clips stay in place, so the copy can overlap them.
- Move the playhead inside a selected clip and click **Split** (Ctrl+B or ⌘B), or right-click the waveform and choose **Split Here**. Drag or remove either part independently. Split twice and remove the middle clip to leave a gap.
- Use Ctrl+X / Ctrl+C / Ctrl+V (⌘ on Mac) to cut, copy, and paste clips within the project. Paste uses the playhead and the original lane. Right-click the timeline for **Paste Here**. Undo and redo work for clip edits.
- For exact timing, select a clip and enter **Start**, **Source in**, or **Source out** in seconds or `m:ss.mmm`. Click **Apply** or press Enter. Use **Remove**, Delete, or Backspace to remove the selected clip.
- **Snap** aligns clips with the ruler grid, playhead, and other clip edges. **Beat Snap** shows a gold beat grid on music and snaps clip edges to it. The detector runs on import and adjusts beat spacing as the tempo changes. Quiet intros and outros use the tempo of the nearest tracked beats. Music without a detectable rhythm may have no grid.
- Click or drag the ruler to move the playhead. If the preview was playing, it resumes from the new position.
- Pan with two fingers, **Shift + scroll**, or a middle-button drag. Pinch over the timeline on a Mac trackpad to zoom around the pointer. You can also use **⌘ + scroll** on macOS, **Ctrl + scroll** on Windows, or the **−**, **+**, and **Fit** buttons.

## Edit volume and fades

Drag the volume line up or down to set the clip level. The bottom mutes the clip. Add points to shape a section of music or dialogue. The line runs straight between points. Dragging a segment moves its two endpoints, and neighboring ramps follow any shared point. The clip edges serve as endpoints before the first point and after the last.

| Volume action | macOS | Windows |
| --- | --- | --- |
| Add a point on the line | Option-click or double-click | Alt-click or double-click |
| Drag the line with finer control | Hold Shift | Hold Shift |
| Move a point in time without changing volume | Shift-drag the diamond | Shift-drag the diamond |
| Snap a volume drag to 1 dB | Hold ⌘ | Hold Ctrl |
| Snap a volume drag to 0.1 dB | Hold ⌘ + Shift | Hold Ctrl + Shift |
| Adjust the whole clip when it has points | Option + Shift-drag | Alt + Shift-drag |

Drag a diamond to change its time or level. Double-click a diamond to remove it, or choose **Remove Volume Point** from its right-click menu. From the volume line’s right-click menu, **Reset Section to Clip Level** returns both endpoints to the clip’s base level. **Reset Clip Volume** restores the original level and clears all points.

Drag the gold handle at the left or right end of a clip inward to set a fade. Right-click a handle to pick a curve by its thumbnail. Zoom in if a short clip is too narrow to show its handles. Volume resets preserve the fades. Use **Undo** and **Redo** to revisit clip edits.

## Set the dynamic EQ

| Setting | Default | Effect |
| --- | --- | --- |
| Ducking Amount | 80% | At 0%, music plays at its edited clip levels. At 100%, it follows the full dialogue target. |
| Lookahead | 80 ms | Starts the cut before an upcoming dialogue peak. |
| Release | 80 ms | Controls how long the cut holds and fades back after dialogue gets quieter. |

Drag a slider or type a whole number in its field. Use 0–100 for the percentage and 0–1000 for milliseconds. Press Enter to apply or Escape to cancel. **Reset EQ** restores all three defaults and preserves your clip edits.

Press **Play** again after changing a setting or editing a clip to refresh the preview.

## Preview and EQ graph

- **Original** plays the music with its clip levels, fades, and volume points.
- **Ducked** plays the dynamically processed music.
- **Dialogue** toggles the dialogue in the preview mix. Turn it off to listen to the music alone.
- At **Volume** 100%, the preview plays both stems at their rendered levels. Mono stems play at the same level in both stereo channels. The slider changes how loud you hear the preview and leaves the exported WAVs at their rendered levels.
- **Play** starts or pauses at the playhead. Press Space when the timeline has keyboard focus.
- The graph follows playback and scrubbing. The **dashed** line shows the dialogue target by frequency. The **green** line shows the total attenuation for the music clip at the playhead, including its volume, fades, and volume points. **Ducked** also shows the additional EQ cut. Overlapping clips can have separate green curves.
- With stereo audio, the preview offers **Both**, **Left**, and **Right**. Left and Right solo that side of the preview and show its EQ curve. In Both, distinct right-side cuts use a dashed green line. Channel selection leaves both sides of the export intact.

The EQ is frequency matched. Each frequency bin in the music responds to dialogue energy in that same range after dialogue levels, fades, and volume points are applied. The cut uses the remaining gap between the clip’s current attenuation and the dialogue target. The target uses a fixed −56 dBFS per-bin reference and is smoothed near silence. Lookahead eases cuts in ahead of peaks, while Release shapes the return after them.

Stereo music ducks independently on each side. Left dialogue drives left music and right dialogue drives right music, each with its own EQ and timing envelope. Mono dialogue drives both sides equally. Mono music stays mono and uses the combined dialogue power for its single EQ curve. The desktop and command-line exporters both use these rules.

## Export

- **Export Music WAV…** writes one WAV containing all arranged music with dynamic EQ applied. It contains no dialogue.
- **Export Dialogue WAV…** writes one WAV containing all arranged dialogue with its levels, fades, and volume points applied.

Both exports run from timeline zero to the end of the last clip, preserving leading, internal, and trailing gaps in each lane. They use 32-bit float PCM at the highest sample rate among the clips on the timeline. Each stem is mono if all its clips are mono, or stereo if the lane includes stereo or multichannel audio. WAV, AIFF, FLAC, MP3, M4A and other formats supported by your FFmpeg build can be imported.

## Command line

Use the command-line exporter when you want to process a pair of tracks without opening the desktop app:

```sh
python3 -B duck_music.py "music.wav" "dialogue.wav" "music - Ducked.wav"
```

Run `python3 -B duck_music.py --help` to see all options. The command-line interface supports Ducking Amount, Lookahead, Release, Music Attenuation, and `--overwrite` to allow replacing an existing output file. Terminal exports need NumPy, FFmpeg, and FFprobe; they do not use Tkinter or FFplay.

## License and credits

This project is released under the [MIT License](LICENSE). The beat detector is implemented in NumPy using ideas from [beat tracking with dynamic programming](https://www.ee.columbia.edu/~dpwe/pubs/Ellis07-beattrack.pdf) and [tracking with local tempo estimates](https://arxiv.org/abs/2308.10355). FFmpeg is an external executable and is not bundled with this project.

# EQ Audio Ducking v1.1.0

## What's new

- **Clip editing.** Duplicate, split, cut, copy, and paste dialogue or music clips with keyboard shortcuts or the clip menu. Split at the playhead or choose **Split Here** on the waveform. Splits preserve fades and volume automation.
- **Faster preview and export.** Overlapping music layers share dialogue analysis, and rendering uses fewer temporary audio conversions. Music export can reuse the full-quality preview when the timeline, EQ settings, and source files still match.
- **Clearer EQ controls.** Type exact values for ducking amount, lookahead, and release, or choose **Reset EQ** to restore the defaults.
- **Updated workspace.** Empty lanes offer clickable import prompts, the header shows the project name and unsaved edits, and the preview graph fits smaller windows.

## Download and requirements

Download and extract `EQ-Audio-Ducking-v1.1.0.zip`. The source archive includes the Mac and Windows launchers.

Install Python 3.10 or later with Tkinter and NumPy. Install FFmpeg and make sure `ffmpeg`, `ffprobe`, and `ffplay` are on your PATH. Start the app with `start-mac.command` on macOS or `start-win.bat` on Windows. See the README for setup instructions.

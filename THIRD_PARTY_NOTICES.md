# Third-party notices

CrispClip By FastAli includes or runs the following software.

## tiktok-lossless-upload (MIT License)

`crispclip/vendor/tiktok_lossless_patch.py` is an unmodified copy of `tiktok_lossless_patch.py`
from https://github.com/buwryme/tiktok-lossless-upload (commit listed in
`crispclip/vendor/UPSTREAM_COMMIT`). CrispClip calls only its `patch_bytes_obx` function, and never its
online settings download.

```
MIT License

Copyright (c) 2026 miles

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## FFmpeg (GPL v3)

The packaged apps include unmodified `ffmpeg` and `ffprobe` executables, run as separate programs.
These builds include libx264 and are licensed under the GNU General Public License v3.

- FFmpeg project and source code: https://ffmpeg.org/download.html
- Windows builds: https://github.com/BtbN/FFmpeg-Builds (build scripts and sources listed there)
- macOS builds: https://ffmpeg.martin-riedl.de (build scripts and sources listed there)
- License text: https://www.gnu.org/licenses/gpl-3.0.html

## Qt for Python / PySide6 (LGPL v3)

The app's window uses Qt for Python, dynamically linked and replaceable in the app folder.
https://www.qt.io/qt-for-python · License: https://www.gnu.org/licenses/lgpl-3.0.html

## PyInstaller

The apps are packaged with PyInstaller (GPL v2 with the bootloader exception, which allows
distributing packaged apps under any license). https://pyinstaller.org

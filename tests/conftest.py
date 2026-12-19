import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Tests never read or write this computer's real license state or Key Maker files.
import tempfile  # noqa: E402
os.environ.setdefault("CRISPCLIP_STATE_DIRS", tempfile.mkdtemp(prefix="cc_test_state_"))
os.environ.setdefault("CRISPCLIP_KEYMAKER_DIR", tempfile.mkdtemp(prefix="cc_test_keymaker_"))

# ...nor the real app's settings (save folder, update times): QSettings go to a throwaway folder.
from PySide6.QtCore import QSettings  # noqa: E402
QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tempfile.mkdtemp(prefix="cc_test_settings_"))

from crispclip.core.tools import find_tool  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(not (find_tool("ffmpeg") and find_tool("ffprobe")),
                                  reason="FFmpeg is not installed")


def make_clip(path, *, size="1280x720", rate=60, seconds=3, audio=True, extra_vf=None, vfr=False):
    cmd = [find_tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=44100:duration={seconds}"]
    vf = []
    if vfr:
        # Push every 7th frame late and drop every 13th, like a stuttering screen recording.
        vf.append("select='not(eq(mod(n,13),0))'")
        vf.append(f"setpts='PTS+if(eq(mod(N,7),0),0.4/({rate}*TB),0)'")
    if extra_vf:
        vf.append(extra_vf)
    if vf:
        cmd += ["-vf", ",".join(vf)]
    if vfr:
        cmd += ["-fps_mode", "passthrough"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd.append(str(path))
    subprocess.run(cmd, check=True)
    return str(path)

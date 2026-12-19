"""Launch the packaged app in self-test mode and confirm it finds its bundled FFmpeg."""

import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "CrispClip By FastAli"


def executable() -> str:
    if sys.platform == "darwin":
        return os.path.join(ROOT, "dist", f"{APP}.app", "Contents", "MacOS", APP)
    if os.name == "nt":
        return os.path.join(ROOT, "dist", APP, f"{APP}.exe")
    return os.path.join(ROOT, "dist", APP, APP)


def main():
    require_bundled = "--allow-system-ffmpeg" not in sys.argv
    out = tempfile.mkdtemp(prefix="crispclip_smoke_")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    proc = subprocess.run([executable(), "--selftest", out], env=env, timeout=180, capture_output=True, text=True)
    report_path = os.path.join(out, "selftest.json")
    if not os.path.isfile(report_path):
        print(proc.stdout, proc.stderr)
        raise SystemExit("Self-test wrote no report")
    report = json.load(open(report_path, encoding="utf-8"))
    print(json.dumps(report, indent=2))
    if proc.returncode != 0:
        raise SystemExit(f"Self-test failed with exit code {proc.returncode}")
    if require_bundled:
        for key in ("ffmpeg", "ffprobe"):
            path = os.path.normcase(os.path.abspath(report[key] or ""))
            if not path.startswith(os.path.normcase(os.path.join(ROOT, "dist"))):
                raise SystemExit(f"{key} is not the bundled copy: {report[key]}")
    if not os.path.isfile(os.path.join(out, "selftest_start.png")):
        raise SystemExit("Window did not render")
    print("Smoke test passed")


if __name__ == "__main__":
    main()

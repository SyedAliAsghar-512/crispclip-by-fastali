import os
import threading

import pytest

from conftest import make_clip, needs_ffmpeg
from crispclip.core import pipeline
from crispclip.core.checks import PROBLEM, WARNING
from crispclip.core.encoder import Cancelled
from crispclip.core.presets import MAX_QUALITY

pytestmark = needs_ffmpeg


def _run(src, preset, out_dir, **kw):
    analysis = pipeline.analyze(src)
    stages, progress = [], []
    result = pipeline.process(analysis, preset, str(out_dir),
                              on_stage=lambda k, label: stages.append(k),
                              on_progress=lambda f, eta: progress.append(f), **kw)
    return analysis, result, stages, progress


def test_landscape_60fps_max_quality(tmp_path):
    src = make_clip(tmp_path / "land.mp4", size="1920x1080", rate=60)
    analysis, result, stages, progress = _run(src, MAX_QUALITY, tmp_path / "out")
    assert stages == ["pass1", "pass2", "patch", "verify"]
    assert progress and progress[-1] == pytest.approx(1.0)
    assert result.all_ok, [(c.title, c.detail) for c in result.checks if not c.ok]
    assert (result.out_info.width, result.out_info.height) == (1920, 1080)
    assert result.out_info.avg_fps == 60
    assert result.plan.video_kbps == 20000


def test_portrait_30fps_without_audio(tmp_path):
    src = make_clip(tmp_path / "portrait.mp4", size="1080x1920", rate=30, audio=False)
    analysis, result, *_ = _run(src, MAX_QUALITY, tmp_path / "out", keep_normal_copy=True)
    assert result.all_ok, [(c.title, c.detail) for c in result.checks if not c.ok]
    assert (result.out_info.width, result.out_info.height) == (1080, 1920)
    assert result.out_info.avg_fps == 30
    assert result.out_info.acodec == "aac"  # silent track added for the patch
    assert result.plan.video_kbps == 12000  # 30 fps sources keep 30 fps at 12 Mbps
    assert os.path.basename(result.output_path) == "output.mp4"
    assert os.path.basename(result.normal_copy_path) == "output-normal.mp4"
    assert any(f.title == "No sound track" for f in analysis.findings())


def test_stuttering_clip_is_flagged_and_fixed(tmp_path):
    src = make_clip(tmp_path / "stutter.mp4", size="1280x720", rate=60, vfr=True)
    analysis, result, *_ = _run(src, MAX_QUALITY, tmp_path / "out")
    titles = {f.title: f.level for f in analysis.findings(MAX_QUALITY)}
    assert titles.get("Uneven frame timing (stutter)") == WARNING
    assert titles.get("Low resolution (720p)") == WARNING
    assert result.all_ok, [(c.title, c.detail) for c in result.checks if not c.ok]
    assert (result.out_info.width, result.out_info.height) == (1280, 720)  # never upscaled


def test_cancel_cleans_up(tmp_path):
    src = make_clip(tmp_path / "c.mp4", size="1920x1080", rate=60, seconds=4)
    analysis = pipeline.analyze(src)
    cancel = threading.Event()
    out = tmp_path / "out"

    def stop_soon(frac, eta):
        if frac > 0.05:
            cancel.set()

    with pytest.raises(Cancelled):
        pipeline.process(analysis, MAX_QUALITY, str(out), on_progress=stop_soon, cancel=cancel)
    assert list(out.iterdir()) == []  # temp folder removed, nothing half-written


def test_no_problems_for_clean_clip(tmp_path):
    src = make_clip(tmp_path / "clean.mp4", size="1080x1920", rate=60)
    analysis = pipeline.analyze(src)
    assert not [f for f in analysis.findings(MAX_QUALITY) if f.level == PROBLEM]


def test_output_names_count_up(tmp_path):
    src = make_clip(tmp_path / "n.mp4", size="1280x720", rate=30, seconds=1)
    analysis = pipeline.analyze(src)
    out = tmp_path / "out"
    names = [os.path.basename(pipeline.process(analysis, MAX_QUALITY, str(out)).output_path) for _ in range(3)]
    assert names == ["output.mp4", "output1.mp4", "output2.mp4"]


def test_smooth_playback_export_is_60fps_8mbps(tmp_path):
    from crispclip.core.presets import SMOOTH
    src = make_clip(tmp_path / "smooth.mp4", size="1920x1080", rate=30, seconds=4)
    analysis, result, stages, _ = _run(src, SMOOTH, tmp_path / "out")
    out = result.out_info
    assert result.all_ok, [c.title for c in result.checks if not c.ok]
    assert (out.width, out.height) == (1920, 1080) and round(out.avg_fps) == 60
    assert out.video_bitrate < 11_000_000  # about 8 Mbps, far under Max Quality's 20

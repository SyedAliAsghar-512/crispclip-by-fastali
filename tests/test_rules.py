"""Fast tests for presets and warning rules; no FFmpeg needed."""

from crispclip.core.checks import GOOD, INFO, PROBLEM, WARNING, review
from crispclip.core.media import FrameTiming, MediaInfo
from crispclip.core.presets import MAX_QUALITY, plan_output


def info(**kw):
    base = dict(path="x.mp4", size_bytes=100_000_000, duration=43.0, container="mov", video_index=0,
                width=1920, height=1080, rotation=0, vcodec="hevc", vprofile="Main", pix_fmt="yuv420p",
                bit_depth=8, avg_fps=59.99, r_fps=60.0, nb_frames=2579, video_bitrate=18_900_000,
                color_transfer="bt709", color_primaries="bt709", field_order="progressive", audio_index=1,
                acodec="aac", channels=2, sample_rate=44100, audio_bitrate=125_000, tags={})
    base.update(kw)
    return MediaInfo(**base)


STEADY = FrameTiming(frames=2579, typical_gap_ms=16.67, steady_fps=60, uneven_gaps=1, long_gaps=1, longest_gap_ms=33.3)


def titles(findings):
    return {f.title: f.level for f in findings}


def test_max_quality_recipe():
    plan = plan_output(info(), MAX_QUALITY)
    assert (plan.width, plan.height, plan.fps) == (1920, 1080, 60)
    assert (plan.video_kbps, plan.maxrate_kbps, plan.bufsize_kbps) == (20000, 24000, 40000)
    assert plan.audio_kbps == 192


def test_30fps_source_is_not_doubled():
    plan = plan_output(info(avg_fps=30, r_fps=30), MAX_QUALITY)
    assert plan.fps == 30 and plan.video_kbps == 12000


def test_24fps_keeps_its_rate():
    assert plan_output(info(avg_fps=23.976, r_fps=23.976), MAX_QUALITY).fps == 24


def test_120fps_becomes_60():
    assert plan_output(info(avg_fps=120, r_fps=120), MAX_QUALITY).fps == 60


def test_portrait_4k_is_resized_to_1080_wide():
    plan = plan_output(info(width=2160, height=3840), MAX_QUALITY)
    assert (plan.width, plan.height) == (1080, 1920)


def test_ipad_aspect_is_kept():
    plan = plan_output(info(width=2388, height=1668), MAX_QUALITY)
    assert plan.height == 1080 and plan.width == 1546


def test_small_video_is_not_upscaled():
    plan = plan_output(info(width=1280, height=720), MAX_QUALITY)
    assert (plan.width, plan.height) == (1280, 720)
    assert plan.video_kbps < 20000


def test_clean_source_findings():
    found = titles(review(info(), STEADY, 0.95, plan_output(info(), MAX_QUALITY), MAX_QUALITY, True))
    assert found["Resolution is 1080p"] == GOOD
    assert found["Steady frame timing (60 fps)"] == GOOD
    assert not any(level == PROBLEM for level in found.values())


def test_soft_capcut_clip_gets_notes():
    src = info(tags={"com.apple.quicktime.software": '{"TEEditor":"2","te_is_reencode":"1"}'})
    found = titles(review(src, STEADY, 0.984, plan_output(src, MAX_QUALITY), MAX_QUALITY, True))
    assert found["Already re-encoded by CapCut or the TikTok editor"] == INFO
    assert found["Picture looks softer than true 1080p"] == INFO


def test_hdr_without_tonemap_is_a_problem():
    src = info(color_transfer="arib-std-b67", color_primaries="bt2020", bit_depth=10)
    found = titles(review(src, STEADY, None, plan_output(src, MAX_QUALITY), MAX_QUALITY, False))
    assert found["HDR video, and colors can't be converted"] == PROBLEM
    assert plan_output(src, MAX_QUALITY).tonemap


def test_low_bitrate_and_stutter_are_warnings():
    src = info(vcodec="h264", video_bitrate=2_000_000, avg_fps=55)
    timing = FrameTiming(frames=2400, typical_gap_ms=16.67, steady_fps=60, uneven_gaps=300, long_gaps=150,
                         longest_gap_ms=120)
    found = titles(review(src, timing, None, plan_output(src, MAX_QUALITY), MAX_QUALITY, True))
    assert found["Low source bitrate (2.0 Mbps)"] == WARNING
    assert found["Uneven frame timing (stutter)"] == WARNING


def test_no_viewer_internet_speed_notes():
    for src in (info(), info(width=1280, height=720, avg_fps=30, r_fps=30)):
        found = titles(review(src, STEADY, None, plan_output(src), MAX_QUALITY, True))
        assert not any("internet" in title.lower() or "Mbps" in title and "bitrate" not in title.lower()
                       for title in found)


def test_smooth_playback_is_always_1080p60_at_8_mbps():
    from crispclip.core.presets import SMOOTH
    for fps in (60, 30, 59.94, 29.97):
        src = info(avg_fps=fps, r_fps=fps)
        plan = plan_output(src, SMOOTH)
        assert (plan.width, plan.height, plan.fps, plan.video_kbps) == (1920, 1080, 60, 8000)
    assert plan_output(info(), MAX_QUALITY).video_kbps == 20000  # Max Quality unchanged
    found = titles(review(info(avg_fps=30, r_fps=30), STEADY, None, plan_output(info(avg_fps=30, r_fps=30), SMOOTH),
                          SMOOTH, True))
    assert found.get("Output will be 60 fps") == INFO

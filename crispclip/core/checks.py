"""Turn video facts into plain-language findings: what is good, and what will cost quality."""

from __future__ import annotations

from dataclasses import dataclass

from .media import FrameTiming, MediaInfo
from .presets import OutputPlan, Preset

GOOD, INFO, WARNING, PROBLEM = "good", "info", "warning", "problem"
LEVEL_ORDER = {PROBLEM: 0, WARNING: 1, INFO: 2, GOOD: 3}

# Below this many bits per pixel per frame, H.264 sources already show blocks in fast motion.
LOW_BPP = {"h264": 0.06, "hevc": 0.04, "av1": 0.035, "vp9": 0.04}
SOFT_DETAIL_SCORE = 0.982


@dataclass
class Finding:
    level: str
    title: str
    detail: str
    fix: str = ""


def _mbps(bps: int) -> str:
    return f"{bps / 1_000_000:.1f} Mbps"


def review(info: MediaInfo, timing: FrameTiming | None, detail: float | None,
           plan: OutputPlan, preset: Preset, can_tonemap: bool) -> list[Finding]:
    out: list[Finding] = []
    add = out.append

    # Resolution
    if info.short_side >= 1080:
        note = " It will be resized to 1080p." if info.short_side > 1100 else ""
        add(Finding(GOOD, f"Resolution is {info.resolution_label}",
                    f"{info.width}×{info.height} is enough for full HD.{note}"))
    else:
        add(Finding(WARNING, f"Low resolution ({info.resolution_label})",
                    f"{info.width}×{info.height} is below 1080p. CrispClip keeps this size, because "
                    "stretching a video up adds file size but no detail.",
                    "Record or export at 1080p or higher."))

    # Frame timing and frame rate
    if timing and timing.frames > 2:
        if timing.is_steady:
            add(Finding(GOOD, f"Steady frame timing ({timing.steady_fps:.0f} fps)",
                        f"{timing.frames:,} frames, evenly spaced."
                        + (f" {timing.long_gaps} dropped frame(s), too few to notice." if timing.long_gaps else "")))
        else:
            add(Finding(WARNING, "Uneven frame timing (stutter)",
                        f"{timing.uneven_gaps:,} of {timing.frames:,} frames arrive early or late, and "
                        f"{timing.long_gaps:,} gaps look like dropped frames (longest {timing.longest_gap_ms:.0f} ms). "
                        f"CrispClip converts it to a steady {plan.fps} fps, but frames the recording "
                        "never captured can't be brought back.",
                        "Before recording: turn off Low Power Mode, close background apps, and keep "
                        "the device cool. In the game, use the highest frame rate setting."))
    if info.avg_fps and info.avg_fps < 50 and preset.allow_60fps:
        add(Finding(INFO, f"Output will be {plan.fps} fps",
                    f"The video runs at about {info.avg_fps:.0f} fps. CrispClip won't fake 60 fps by "
                    "repeating frames, because that adds size without adding smoothness.",
                    "For 60 fps, record at 60 fps and export at 60 fps from your editor."))
    if info.avg_fps > 61:
        add(Finding(INFO, f"{info.avg_fps:.0f} fps will become {plan.fps} fps",
                    "TikTok plays at most 60 fps, so extra frames are removed evenly."))

    # Source bitrate
    pixels_per_sec = max(1, info.width * info.height * max(1.0, info.avg_fps))
    bpp = info.video_bitrate / pixels_per_sec
    limit = LOW_BPP.get(info.vcodec, 0.06)
    if info.video_bitrate and bpp < limit:
        add(Finding(WARNING, f"Low source bitrate ({_mbps(info.video_bitrate)})",
                    "The video was already squeezed hard, so blocks or smearing in fast motion are part "
                    "of the file now. Re-encoding can't remove them.",
                    "Export from your editor at the highest bitrate, or use the original recording."))
    elif info.video_bitrate:
        add(Finding(GOOD, f"Healthy source bitrate ({_mbps(info.video_bitrate)})",
                    "The video has enough data to stay sharp."))

    # Earlier re-encode by an editing app
    if info.editor:
        add(Finding(INFO, f"Already re-encoded by {info.editor}",
                    "Each re-encode loses a little detail. Working from the original recording keeps the most.",
                    "In your editor, export at the highest resolution and bitrate it offers."))

    # Real detail check
    if detail is not None and detail >= SOFT_DETAIL_SCORE:
        add(Finding(INFO, "Picture looks softer than true 1080p",
                    f"Shrinking it to 720p and back changes almost nothing (score {detail:.3f}). "
                    "It may have been upscaled, heavily sharpened, or re-encoded before. Fine detail "
                    "can't be added back.",
                    "Use the original recording, and skip 'enhance' or heavy sharpening filters."))

    # HDR
    if info.is_hdr:
        if can_tonemap:
            add(Finding(WARNING, "HDR video",
                        "HDR often looks washed out or too bright after upload. CrispClip will convert "
                        "it to normal (SDR) colors.",
                        "On iPhone/iPad: Settings > Camera > Formats > turn off HDR Video."))
        else:
            add(Finding(PROBLEM, "HDR video, and colors can't be converted",
                        "This copy of FFmpeg can't convert HDR to normal colors, so the result may look washed out.",
                        "Export as SDR from your editor, or turn off HDR Video in camera settings."))
    elif info.bit_depth > 8:
        add(Finding(INFO, f"{info.bit_depth}-bit video", "It will be converted to standard 8-bit color."))

    if info.is_interlaced:
        add(Finding(WARNING, "Interlaced video",
                    "Interlaced video shows comb-like lines in motion. CrispClip will remove them.",
                    "Record in progressive mode (for example 1080p, not 1080i)."))

    # Audio
    if not info.has_audio:
        add(Finding(INFO, "No sound track",
                    "CrispClip adds a silent sound track, because the HD upload method needs one."))
    else:
        if info.channels == 1:
            add(Finding(INFO, "Mono sound", "It will be converted to stereo."))
        if info.audio_bitrate and info.audio_bitrate < 96_000:
            add(Finding(INFO, f"Low audio quality ({info.audio_bitrate // 1000} kbps)",
                        "Sound may be muffled. CrispClip can't add back what is missing.",
                        "Export audio at 192 kbps or more."))

    # Shape
    if not info.is_portrait:
        add(Finding(INFO, "Landscape video",
                    "In the TikTok feed it shows with black bars above and below. That's fine for "
                    "gameplay, but vertical 9:16 fills the whole screen."))

    # Size, length and playback speed
    gb = plan.est_bytes / 1e9
    if gb > 1.5:
        add(Finding(WARNING, f"Large output (about {gb:.1f} GB)",
                    "Long videos take a long time to upload, and the HD step needs free memory "
                    "about three times the file size.",
                    "Trim the clip, or choose Balanced."))
    if plan.viewer_mbps >= 15:
        add(Finding(WARNING, f"Viewers need about {plan.viewer_mbps} Mbps internet",
                    "TikTok will play this exact file and won't make smaller copies. Viewers on slow "
                    "mobile data may see loading pauses and swipe away.",
                    "If your viewers are mostly on mobile data, choose Balanced."))
    else:
        add(Finding(GOOD, f"Plays on about {plan.viewer_mbps} Mbps internet",
                    "Most 4G connections can play this without pauses."))

    out.sort(key=lambda f: LEVEL_ORDER[f.level])
    return out


UPLOAD_STEPS = [
    ("Upload from a computer",
     "Use TikTok Studio in a web browser (tiktok.com/tiktokstudio). The phone and iPad apps compress "
     "videos again before upload."),
    ("Upload the file exactly as it is",
     "Don't open or re-save it in CapCut, Photos, iMovie or any other editor. Saving it again removes the "
     "HD patch."),
    ("Don't edit inside TikTok",
     "Adding TikTok sounds, trims, filters, text or stickers makes TikTok re-encode the video."),
    ("Send the file directly",
     "Use AirDrop, a USB cable or a cloud drive. WhatsApp, Telegram and Messenger shrink videos."),
    ("Turn on HD if you see it",
     "If TikTok shows a 'high-quality upload' or 'Upload HD' option, turn it on."),
]

RISK_NOTES = [
    ("Against TikTok's rules",
     "The HD patch changes the file so TikTok skips its own compression. This may break TikTok's Terms of "
     "Service. Test on a second account first. You use it at your own risk."),
    ("It can stop working",
     "TikTok can change how uploads are processed at any time, and the patch may stop working."),
    ("The file carries a tag",
     "The open-source patcher writes a note into the file's details ('Patched by tiktok-lossless-upload')."),
    ("Last moment of sound",
     "The last 0.1 second of audio is replaced. The HD method needs this."),
]

"""The output preset and the per-video output plan."""

from __future__ import annotations

from dataclasses import dataclass

from .media import MediaInfo


@dataclass(frozen=True)
class Preset:
    key: str
    name: str
    summary: str
    allow_60fps: bool
    kbps_60: int  # video bitrate when the output is 60 fps
    kbps_30: int  # video bitrate when the output is 30 fps or less
    audio_kbps: int = 192
    force_60fps: bool = False  # always export 60 fps, whatever the source rate
    description: str = ""


MAX_QUALITY = Preset(
    key="max",
    name="Max Quality",
    summary="1080p · up to 60 fps · H.264 20 Mbps, two-pass · AAC 192 kbps",
    allow_60fps=True,
    kbps_60=20000,
    kbps_30=12000,
    description="Sharpest picture. Plays smoothly on fast Wi-Fi; slower connections may pause to load.",
)

SMOOTH = Preset(
    key="smooth",
    name="Smooth Playback",
    summary="1080p · 60 fps · H.264 8 Mbps, two-pass · AAC 192 kbps",
    allow_60fps=True,
    kbps_60=8000,
    kbps_30=8000,
    force_60fps=True,
    description="Plays without pausing on normal 4G and home Wi-Fi. Very fast motion is a little softer.",
)

PRESETS = {p.key: p for p in (MAX_QUALITY, SMOOTH)}


def preset_for(key: str | None) -> Preset:
    return PRESETS.get(key or "", MAX_QUALITY)


@dataclass
class OutputPlan:
    width: int
    height: int
    fps: int
    video_kbps: int
    maxrate_kbps: int
    bufsize_kbps: int
    audio_kbps: int
    tonemap: bool
    deinterlace: bool
    silent_audio: bool
    duration: float

    @property
    def total_kbps(self) -> int:
        return self.video_kbps + self.audio_kbps

    @property
    def est_bytes(self) -> int:
        return int(self.total_kbps * 1000 / 8 * self.duration)

    @property
    def viewer_mbps(self) -> float:
        """Internet speed a viewer needs to play the file without pauses (20% headroom)."""
        return round(self.total_kbps / 1000 * 1.2)


def _even(n: float) -> int:
    return max(2, int(round(n / 2)) * 2)


def plan_output(info: MediaInfo, preset: Preset = MAX_QUALITY) -> OutputPlan:
    src_fps = info.avg_fps or info.r_fps or 30
    if preset.force_60fps or (preset.allow_60fps and src_fps >= 50):
        fps = 60
    elif src_fps >= 29:
        fps = 30
    else:
        fps = max(1, round(src_fps))  # 24 or 25 fps footage keeps its own rate

    short = min(1080, info.short_side)  # never upscale: it adds size, not detail
    scale = short / max(1, info.short_side)
    if info.is_portrait:
        width, height = _even(short), _even(info.height * scale)
    else:
        width, height = _even(info.width * scale), _even(short)

    kbps = preset.kbps_60 if fps >= 50 else preset.kbps_30
    if short < 1080:  # smaller pictures need fewer bits for the same quality
        kbps = int(kbps * max(0.35, (width * height) / (1920 * 1080)))
    return OutputPlan(
        width=width,
        height=height,
        fps=fps,
        video_kbps=kbps,
        maxrate_kbps=int(kbps * 1.2),
        bufsize_kbps=kbps * 2,
        audio_kbps=preset.audio_kbps,
        tonemap=info.is_hdr,
        deinterlace=info.is_interlaced,
        silent_audio=not info.has_audio,
        duration=info.duration,
    )

"""Output presets and the per-video output plan."""

from __future__ import annotations

from dataclasses import dataclass

from .media import MediaInfo


@dataclass(frozen=True)
class Preset:
    key: str
    name: str
    tagline: str
    description: str
    allow_60fps: bool
    kbps_60: int  # video bitrate when the output is 60 fps
    kbps_30: int  # video bitrate when the output is 30 fps or less
    audio_kbps: int = 192


MAX_QUALITY = Preset(
    key="max",
    name="Max Quality",
    tagline="1080p · up to 60 fps · 20 Mbps",
    description="The 'check 2' recipe. Sharpest and smoothest. Best for viewers on Wi-Fi or fast 4G/5G.",
    allow_60fps=True,
    kbps_60=20000,
    kbps_30=12000,
)

BALANCED = Preset(
    key="balanced",
    name="Balanced",
    tagline="1080p · 30 fps · 6 Mbps",
    description="The 'check 3' recipe. Still sharper than normal TikTok uploads, and plays on slower mobile data.",
    allow_60fps=False,
    kbps_60=6000,
    kbps_30=6000,
)

PRESETS = [MAX_QUALITY, BALANCED]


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


def plan_output(info: MediaInfo, preset: Preset) -> OutputPlan:
    src_fps = info.avg_fps or info.r_fps or 30
    if preset.allow_60fps and src_fps >= 50:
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
    maxrate = int(kbps * 1.2)
    return OutputPlan(
        width=width,
        height=height,
        fps=fps,
        video_kbps=kbps,
        maxrate_kbps=maxrate,
        bufsize_kbps=kbps * 2,
        audio_kbps=preset.audio_kbps,
        tonemap=info.is_hdr,
        deinterlace=info.is_interlaced,
        silent_audio=not info.has_audio,
        duration=info.duration,
    )

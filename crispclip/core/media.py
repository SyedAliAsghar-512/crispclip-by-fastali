"""Read video facts with ffprobe: format, frame timing and real detail."""

from __future__ import annotations

import json
import os
import re
import statistics
from dataclasses import dataclass, field
from fractions import Fraction

from .tools import run, tool

HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}  # PQ (HDR10 / Dolby Vision) and HLG
EDITOR_MARKERS = {
    "TEEditor": "CapCut or the TikTok editor",
    "te_is_reencode": "CapCut or the TikTok editor",
    "CapCut": "CapCut",
    "InShot": "InShot",
    "VN Video Editor": "VN",
}


class ProbeError(RuntimeError):
    pass


def _fps(value: str | None) -> float:
    try:
        frac = Fraction(value or "0/1")
        return float(frac) if frac.denominator else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


def _int(value, default=0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass
class MediaInfo:
    path: str
    size_bytes: int
    duration: float
    container: str
    video_index: int
    width: int  # as displayed, after rotation
    height: int
    rotation: int
    vcodec: str
    vprofile: str
    pix_fmt: str
    bit_depth: int
    avg_fps: float
    r_fps: float
    nb_frames: int
    video_bitrate: int  # bits per second
    color_transfer: str
    color_primaries: str
    field_order: str
    audio_index: int | None
    acodec: str
    channels: int
    sample_rate: int
    audio_bitrate: int
    tags: dict = field(default_factory=dict)

    @property
    def has_audio(self) -> bool:
        return self.audio_index is not None

    @property
    def is_portrait(self) -> bool:
        return self.height > self.width

    @property
    def short_side(self) -> int:
        return min(self.width, self.height)

    @property
    def is_hdr(self) -> bool:
        return self.color_transfer in HDR_TRANSFERS

    @property
    def is_interlaced(self) -> bool:
        return self.field_order not in ("", "progressive", "unknown")

    @property
    def resolution_label(self) -> str:
        s = self.short_side
        for label, px in (("4K", 2160), ("1440p", 1440), ("1080p", 1080), ("720p", 720), ("540p", 540), ("480p", 480)):
            if s >= px * 0.97:
                return label
        return f"{s}p"

    @property
    def editor(self) -> str | None:
        blob = json.dumps(self.tags)
        for marker, name in EDITOR_MARKERS.items():
            if marker in blob:
                return name
        return None


def probe(path: str) -> MediaInfo:
    if not os.path.isfile(path):
        raise ProbeError("The file could not be found.")
    proc = run([tool("ffprobe"), "-v", "error", "-print_format", "json",
                "-show_format", "-show_streams", path], timeout=120)
    if proc.returncode != 0:
        raise ProbeError("This file could not be read as a video. " + proc.stderr.strip()[-300:])
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    fmt = data.get("format", {})

    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if video is None:
        raise ProbeError("This file has no video track.")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    rotation = 0
    for side in video.get("side_data_list", []) or []:
        if "rotation" in side:
            rotation = _int(side.get("rotation"))
    if not rotation:
        rotation = _int(video.get("tags", {}).get("rotate"))
    w, h = _int(video.get("width")), _int(video.get("height"))
    if abs(rotation) % 180 == 90:
        w, h = h, w

    duration = _float(fmt.get("duration")) or _float(video.get("duration"))
    size = _int(fmt.get("size")) or os.path.getsize(path)
    vbr = _int(video.get("bit_rate"))
    if not vbr and duration:
        vbr = int(size * 8 / duration)

    pix_fmt = video.get("pix_fmt", "") or ""
    depth = _int(video.get("bits_per_raw_sample"))
    if not depth:
        m = re.search(r"p(\d{2})(le|be)$", pix_fmt)
        depth = int(m.group(1)) if m else 8

    tags = dict(fmt.get("tags", {}) or {})
    tags.update({f"video.{k}": v for k, v in (video.get("tags", {}) or {}).items()})

    return MediaInfo(
        path=path,
        size_bytes=size,
        duration=duration,
        container=(fmt.get("format_name") or "").split(",")[0],
        video_index=_int(video.get("index")),
        width=w,
        height=h,
        rotation=rotation,
        vcodec=video.get("codec_name", "") or "",
        vprofile=video.get("profile", "") or "",
        pix_fmt=pix_fmt,
        bit_depth=depth,
        avg_fps=_fps(video.get("avg_frame_rate")),
        r_fps=_fps(video.get("r_frame_rate")),
        nb_frames=_int(video.get("nb_frames")),
        video_bitrate=vbr,
        color_transfer=video.get("color_transfer", "") or "",
        color_primaries=video.get("color_primaries", "") or "",
        field_order=video.get("field_order", "") or "",
        audio_index=_int(audio.get("index")) if audio else None,
        acodec=(audio or {}).get("codec_name", "") or "",
        channels=_int((audio or {}).get("channels")),
        sample_rate=_int((audio or {}).get("sample_rate")),
        audio_bitrate=_int((audio or {}).get("bit_rate")),
        tags=tags,
    )


@dataclass
class FrameTiming:
    frames: int
    typical_gap_ms: float
    steady_fps: float
    uneven_gaps: int  # gaps that differ from the typical gap by more than 25%
    long_gaps: int  # gaps at least 1.5x the typical gap: dropped or frozen frames
    longest_gap_ms: float

    @property
    def uneven_share(self) -> float:
        return self.uneven_gaps / max(1, self.frames - 1)

    @property
    def is_steady(self) -> bool:
        return self.uneven_share < 0.01 and self.long_gaps <= max(2, self.frames // 1000)


def frame_timing(info: MediaInfo) -> FrameTiming:
    proc = run([tool("ffprobe"), "-v", "error", "-select_streams", str(info.video_index),
                "-show_entries", "packet=pts_time", "-of", "csv=p=0", info.path], timeout=600)
    times = sorted(_float(line.strip().rstrip(","), -1) for line in proc.stdout.splitlines()
                   if line.strip() and not line.startswith("N/A"))
    times = [t for t in times if t >= 0]
    if len(times) < 3:
        return FrameTiming(len(times), 0, 0, 0, 0, 0)
    gaps = [(b - a) * 1000 for a, b in zip(times, times[1:]) if b > a]
    if not gaps:
        return FrameTiming(len(times), 0, 0, 0, 0, 0)
    typical = statistics.median(gaps)
    uneven = sum(1 for g in gaps if abs(g - typical) > typical * 0.25)
    long_ = sum(1 for g in gaps if g >= typical * 1.5)
    return FrameTiming(
        frames=len(times),
        typical_gap_ms=typical,
        steady_fps=1000 / typical if typical else 0,
        uneven_gaps=uneven,
        long_gaps=long_,
        longest_gap_ms=max(gaps),
    )


def detail_score(info: MediaInfo, target_w: int, target_h: int) -> float | None:
    """How much of the clip survives a trip down to 2/3 size and back (1.0 = nothing lost).

    A very high score means the picture holds little more detail than the smaller size,
    as happens when a clip was upscaled or blurred by an earlier re-encode.
    """
    if info.short_side < 1000 or info.duration < 1:
        return None
    small_w = max(2, int(target_w * 2 / 3) // 2 * 2)
    small_h = max(2, int(target_h * 2 / 3) // 2 * 2)
    start = max(0.0, info.duration / 2 - 2)
    graph = (f"[0:v]scale={target_w}:{target_h}:flags=lanczos,split[a][b];"
             f"[b]scale={small_w}:{small_h}:flags=lanczos,scale={target_w}:{target_h}:flags=lanczos[c];"
             f"[a][c]ssim")
    proc = run([tool("ffmpeg"), "-hide_banner", "-nostats", "-ss", f"{start:.2f}", "-t", "3",
                "-i", info.path, "-an", "-filter_complex", graph, "-f", "null", "-"], timeout=300)
    m = re.search(r"SSIM Y:([0-9.]+)", proc.stderr)
    return float(m.group(1)) if m else None


def thumbnail(info: MediaInfo, out_path: str, width: int = 640) -> str | None:
    at = max(0.0, min(info.duration * 0.4, info.duration - 0.5))
    proc = run([tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{at:.2f}",
                "-i", info.path, "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", out_path],
               timeout=120)
    return out_path if proc.returncode == 0 and os.path.isfile(out_path) else None

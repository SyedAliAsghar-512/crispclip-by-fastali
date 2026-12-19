"""Check the finished file against the plan and against the unpatched encode."""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass

from .media import MediaInfo, frame_timing, probe
from .presets import OutputPlan
from .tools import run, tool


@dataclass
class Check:
    ok: bool
    title: str
    detail: str


def _video_md5(path: str) -> str | None:
    proc = run([tool("ffmpeg"), "-v", "error", "-i", path, "-map", "0:v:0", "-c", "copy", "-f", "md5", "-"],
               timeout=1800)
    m = re.search(r"MD5=([0-9a-f]+)", proc.stdout)
    return m.group(1) if m else None


def _packet_count(path: str) -> int:
    proc = run([tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-count_packets",
                "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", path], timeout=1800)
    try:
        return int(proc.stdout.strip().split(",")[0])
    except ValueError:
        return -1


def top_level_boxes(path: str) -> list[tuple[str, int, int]]:
    boxes = []
    with open(path, "rb") as f:
        f.seek(0, 2)
        end = f.tell()
        pos = 0
        while pos + 8 <= end:
            f.seek(pos)
            head = f.read(16)
            size, kind = struct.unpack(">I4s", head[:8])
            if size == 1:
                size = struct.unpack(">Q", head[8:16])[0]
            elif size == 0:
                size = end - pos
            if size < 8:
                break
            boxes.append((kind.decode("latin-1"), pos, size))
            pos += size
    return boxes


def file_has_patch_tag(path: str, tag: str) -> bool:
    boxes = top_level_boxes(path)
    moov = [b for b in boxes if b[0] == "moov"]
    if not moov:
        return False
    _, pos, size = moov[-1]
    with open(path, "rb") as f:
        f.seek(pos)
        return tag.encode("utf-8") in f.read(size)


def verify(master: str, patched: str, plan: OutputPlan, tag: str) -> tuple[list[Check], MediaInfo | None]:
    checks: list[Check] = []
    try:
        info = probe(patched)
    except Exception as exc:  # noqa: BLE001 - report any probe failure as a failed check
        return [Check(False, "File opens", f"The finished file could not be read: {exc}")], None
    checks.append(Check(True, "File opens", f"{info.vcodec.upper()} video, {info.acodec.upper()} audio"))

    size_ok = (info.width, info.height) == (plan.width, plan.height)
    checks.append(Check(size_ok, "Resolution", f"{info.width}×{info.height} (planned {plan.width}×{plan.height})"))

    timing = frame_timing(info)
    fps_ok = abs(info.avg_fps - plan.fps) < 0.01 and timing.uneven_gaps == 0
    checks.append(Check(fps_ok, "Steady frame rate",
                        f"{info.avg_fps:g} fps, {timing.frames:,} frames, "
                        + ("every frame evenly spaced" if timing.uneven_gaps == 0 else f"{timing.uneven_gaps} uneven gaps")))

    m_frames, p_frames = _packet_count(master), _packet_count(patched)
    checks.append(Check(m_frames == p_frames and p_frames > 0, "No frames lost in the HD patch",
                        f"{p_frames:,} frames before and after" if m_frames == p_frames
                        else f"{m_frames:,} before, {p_frames:,} after"))

    same = _video_md5(master) == _video_md5(patched)
    checks.append(Check(same, "Picture untouched by the patch",
                        "The video data is identical, bit for bit" if same else "The video data changed"))

    audio_ok = info.acodec == "aac" and info.channels == 2 and info.sample_rate == 48000
    checks.append(Check(audio_ok, "Sound", f"{info.acodec.upper()} {info.channels} ch, {info.sample_rate // 1000} kHz"))

    boxes = [b[0] for b in top_level_boxes(patched)]
    patched_ok = bool(boxes) and boxes[-1] == "moov" and "free" in boxes and file_has_patch_tag(patched, tag)
    checks.append(Check(patched_ok, "HD upload patch applied",
                        "File layout rebuilt for full-quality upload" if patched_ok else "Patch markers not found"))
    return checks, info

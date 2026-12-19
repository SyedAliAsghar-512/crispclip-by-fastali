"""Build and run the two-pass FFmpeg encode with live progress."""

from __future__ import annotations

import os
import threading
from typing import Callable

from .media import MediaInfo
from .presets import OutputPlan
from .tools import popen, tool

TONEMAP_CHAIN = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                 "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv")


class Cancelled(Exception):
    pass


class EncodeError(RuntimeError):
    pass


def video_filter(plan: OutputPlan) -> str:
    chain = []
    if plan.deinterlace:
        chain.append("yadif=mode=0")
    chain.append(f"fps={plan.fps}")
    if plan.tonemap:
        chain.append(TONEMAP_CHAIN)
    chain.append(f"scale={plan.width}:{plan.height}:flags=lanczos")
    chain.append("format=yuv420p")
    return ",".join(chain)


def _video_args(info: MediaInfo, plan: OutputPlan) -> list[str]:
    return [
        "-map", f"0:{info.video_index}",
        "-vf", video_filter(plan),
        "-fps_mode", "cfr",
        "-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-b:v", f"{plan.video_kbps}k", "-maxrate", f"{plan.maxrate_kbps}k", "-bufsize", f"{plan.bufsize_kbps}k",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
    ]


def build_commands(info: MediaInfo, plan: OutputPlan, dst: str, passlog: str) -> list[list[str]]:
    # Two-pass options are limited to the video stream (":v"). FFmpeg 9 otherwise applies them to the
    # AAC encoder too and fails looking for a pass log for the audio stream.
    ffmpeg = tool("ffmpeg")
    base = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats"]
    video = _video_args(info, plan)

    pass1 = base + ["-i", info.path] + video + ["-pass:v", "1", "-passlogfile:v", passlog, "-an", "-f", "null", os.devnull]

    inputs = ["-i", info.path]
    if plan.silent_audio:
        inputs += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        audio_map = ["-map", "1:a:0", "-shortest"]
    else:
        audio_map = ["-map", f"0:{info.audio_index}"]
    audio = ["-c:a", "aac", "-b:a", f"{plan.audio_kbps}k", "-ac", "2", "-ar", "48000"]
    pass2 = (base + inputs + video + audio_map + audio
             + ["-pass:v", "2", "-passlogfile:v", passlog, "-map_metadata", "-1",
                "-metadata:s:v", "handler_name=VideoHandler", "-metadata:s:a", "handler_name=SoundHandler",
                "-movflags", "+faststart", dst])
    return [pass1, pass2]


def run_ffmpeg(cmd: list[str], duration: float, on_progress: Callable[[float], None],
               cancel: threading.Event) -> None:
    proc = popen(cmd)
    errors: list[str] = []
    reader = threading.Thread(target=lambda: errors.extend(proc.stderr), daemon=True)
    reader.start()
    try:
        for line in proc.stdout:
            if cancel.is_set():
                proc.terminate()
                raise Cancelled()
            key, _, value = line.strip().partition("=")
            if key in ("out_time_us", "out_time_ms") and value.isdigit() and duration > 0:
                on_progress(min(1.0, int(value) / 1_000_000 / duration))
            elif key == "progress" and value == "end":
                on_progress(1.0)
        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    reader.join(timeout=5)
    if cancel.is_set():
        raise Cancelled()
    if proc.returncode != 0:
        tail = "".join(errors).strip()[-600:] or f"FFmpeg exited with code {proc.returncode}."
        raise EncodeError(tail)

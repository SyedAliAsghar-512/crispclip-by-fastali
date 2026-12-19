"""Analyze a clip, then encode, patch and verify it. Used by the app and by the tests."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from . import checks as checks_mod
from .encoder import Cancelled, build_commands, run_ffmpeg
from .hdpatch import WATERMARK, patch_file
from .media import FrameTiming, MediaInfo, detail_score, frame_timing, probe, thumbnail
from .presets import MAX_QUALITY, OutputPlan, Preset, plan_output
from .tools import has_filter
from .verify import Check, verify

STAGES = [
    ("pass1", "Studying motion (pass 1 of 2)", 0.36),
    ("pass2", "Encoding HD video (pass 2 of 2)", 0.54),
    ("patch", "Applying HD upload patch", 0.04),
    ("verify", "Checking the result", 0.06),
]


@dataclass
class Analysis:
    info: MediaInfo
    timing: FrameTiming | None
    detail: float | None
    thumb_path: str | None
    can_tonemap: bool

    def plan(self, preset: Preset) -> OutputPlan:
        return plan_output(self.info, preset)

    def findings(self, preset: Preset) -> list[checks_mod.Finding]:
        return checks_mod.review(self.info, self.timing, self.detail, self.plan(preset), preset, self.can_tonemap)


@dataclass
class Result:
    output_path: str
    normal_copy_path: str | None
    plan: OutputPlan
    out_info: MediaInfo | None
    checks: list[Check] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def all_ok(self) -> bool:
        return all(c.ok for c in self.checks)


def analyze(path: str, workdir: str | None = None) -> Analysis:
    info = probe(path)
    timing = frame_timing(info)
    plan = plan_output(info, MAX_QUALITY)
    detail = detail_score(info, plan.width, plan.height)
    thumb_dir = workdir or tempfile.mkdtemp(prefix="crispclip_thumb_")
    thumb = thumbnail(info, os.path.join(thumb_dir, "thumb.jpg"))
    return Analysis(info, timing, detail, thumb, has_filter("zscale"))


def output_name(src: str, preset: Preset, out_dir: str, suffix: str = "CrispClip HD") -> str:
    stem = os.path.splitext(os.path.basename(src))[0]
    label = "" if preset.key == "max" else f" {preset.name}"
    candidate = os.path.join(out_dir, f"{stem} - {suffix}{label}.mp4")
    n = 2
    while os.path.exists(candidate):
        candidate = os.path.join(out_dir, f"{stem} - {suffix}{label} ({n}).mp4")
        n += 1
    return candidate


def process(analysis: Analysis, preset: Preset, out_dir: str, keep_normal_copy: bool = False,
            on_stage: Callable[[str, str], None] = lambda key, label: None,
            on_progress: Callable[[float, float | None], None] = lambda frac, eta: None,
            cancel: threading.Event | None = None) -> Result:
    cancel = cancel or threading.Event()
    info = analysis.info
    plan = analysis.plan(preset)
    os.makedirs(out_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix=".crispclip_", dir=out_dir)
    started = time.monotonic()
    done_weight = 0.0

    def report(stage_weight: float, frac: float) -> None:
        overall = min(1.0, done_weight + stage_weight * frac)
        elapsed = time.monotonic() - started
        eta = elapsed / overall - elapsed if overall > 0.02 else None
        on_progress(overall, eta)

    try:
        master = os.path.join(work, "master.mp4")
        passlog = os.path.join(work, "x264")
        cmds = build_commands(info, plan, master, passlog)
        for (key, label, weight), cmd in zip(STAGES[:2], cmds):
            on_stage(key, label)
            run_ffmpeg(cmd, info.duration, lambda f, w=weight: report(w, f), cancel)
            done_weight += weight

        key, label, weight = STAGES[2]
        on_stage(key, label)
        if cancel.is_set():
            raise Cancelled()
        final = output_name(info.path, preset, out_dir)
        patch_file(master, final)
        done_weight += weight
        report(0, 0)

        key, label, weight = STAGES[3]
        on_stage(key, label)
        results, out_info = verify(master, final, plan, WATERMARK)
        done_weight += weight
        report(0, 0)

        normal_copy = None
        if keep_normal_copy:
            normal_copy = output_name(info.path, preset, out_dir, suffix="CrispClip normal")
            shutil.move(master, normal_copy)
        return Result(final, normal_copy, plan, out_info, results, time.monotonic() - started)
    finally:
        shutil.rmtree(work, ignore_errors=True)

"""End-to-end orchestration: script -> plan -> motion -> Blender job -> frames -> video."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

from . import blender_job, motion, planner
from .encode import encode
from .schema import Plan, validate_plan


def build_job(plan: Plan, clips: list, cfg: dict, out_dir: Path) -> dict:
    timeline, cursor = [], 1
    for shot, clip in zip(plan.shots, clips):
        n = max(1, int(round(shot.duration_s * plan.fps)))
        timeline.append({
            "id": shot.id, "bvh": clip.path, "src_fps": clip.src_fps, "src_frames": clip.frames,
            "start_frame": cursor, "frames": n, "duration_s": shot.duration_s,
            "camera": plan.shots[len(timeline)].camera.__dict__.copy(),
            "motion": shot.motion, "motion_source": clip.source,
        })
        cursor += n
    r = cfg["render"]
    return {
        "style": plan.style.__dict__.copy(),
        "character": cfg["character"],
        "render": {"engine": r["engine"], "width": int(r["width"]), "height": int(r["height"]),
                   "samples": int(r["samples"]), "fps": plan.fps,
                   "start_frame": r.get("start_frame"), "end_frame": r.get("end_frame")},
        "fit": cfg["motion"].get("fit", "loop"),
        "camera": cfg.get("camera", {}),
        "light_dir": cfg.get("light_dir", [0.4, -0.6, 0.7]),
        "frames_dir": str((out_dir / "frames").resolve()),
        "timeline": timeline,
    }


def run(script: str, cfg: dict, out_dir, root, plan_only: bool = False,
        log: Callable[[str], None] = print, plan_data=None) -> dict:
    t0 = time.time()
    root, out_dir = Path(root), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "frames").mkdir(exist_ok=True)

    lim = cfg["limits"]
    if plan_data is not None:       # hand-written / externally generated shot list: skip the planner
        plan = validate_plan(plan_data, max_total_s=lim["max_total_s"], max_shots=lim["max_shots"],
                             default_fps=cfg["render"]["fps"])
    else:
        backend = planner.build_backend(cfg)
        plan = planner.make_plan(script, backend, fps=cfg["render"]["fps"],
                                 retries=cfg["planner"].get("retries", 2),
                                 max_total_s=lim["max_total_s"], max_shots=lim["max_shots"], log=log)
    (out_dir / "plan.json").write_text(json.dumps(plan.to_dict(), indent=2), encoding="utf-8")
    for w in plan.warnings:
        log(f"plan warning: {w}")
    log(f"plan: {len(plan.shots)} shot(s), {plan.total_s:.1f}s @ {plan.fps}fps")
    if plan_only:
        return {"plan": str(out_dir / "plan.json"), "seconds": round(time.time() - t0, 1)}

    clips = [motion.resolve(s.motion, cfg, s.duration_s, root, log) for s in plan.shots]
    job = build_job(plan, clips, cfg, out_dir)
    job_path = out_dir / "job.json"
    job_path.write_text(json.dumps(job, indent=2), encoding="utf-8")

    frames_dir = out_dir / "frames"
    blender_job.run_render(job_path, job, root, frames_dir, attempts=cfg.get("attempts", 3), log=log)

    video = out_dir / "video.mp4"
    encoded = False
    lo, hi = job["render"].get("start_frame"), job["render"].get("end_frame")
    if lo is None and hi is None:
        encoded = encode(frames_dir, video, plan.fps)
        if not encoded:
            log("ffmpeg unavailable or failed: frames are in frames/, encode them manually")
    else:
        log("partial frame range rendered: skipping video encode")
    report = {"frames": len(blender_job.expected_frames(job)), "video": str(video) if encoded else None,
              "frames_dir": str(frames_dir), "seconds": round(time.time() - t0, 1),
              "motion_sources": [c.source for c in clips]}
    (out_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report

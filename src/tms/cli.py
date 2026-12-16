from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from pathlib import Path

from . import __version__, blender_job, synth_bvh
from .config import load_config
from .pipeline import run
from .schema import PlanError

ROOT = Path(__file__).resolve().parents[2]


def _log(msg: str) -> None:
    print(f"[tms] {msg}", flush=True)


def _script_text(args) -> str:
    if args.plan:
        return ""
    if args.text:
        return args.text
    if args.script:
        return Path(args.script).read_text(encoding="utf-8")
    raise SystemExit("give --script FILE or --text '...'")


def cmd_run(args) -> int:
    cfg = load_config(args.config)
    if args.width:
        cfg["render"]["width"] = args.width
    if args.height:
        cfg["render"]["height"] = args.height
    if args.start_frame is not None:
        cfg["render"]["start_frame"] = args.start_frame
    if args.end_frame is not None:
        cfg["render"]["end_frame"] = args.end_frame
    if args.character:
        cfg["character"].update({"source": "file", "path": args.character})
    try:
        plan_data = json.loads(Path(args.plan).read_text(encoding="utf-8")) if args.plan else None
        report = run(_script_text(args), cfg, args.out, ROOT, plan_only=args.plan_only, log=_log,
                     plan_data=plan_data)
    except (PlanError, blender_job.RenderError, FileNotFoundError, ValueError, json.JSONDecodeError) as e:
        print(f"\nERROR: {e}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


def cmd_doctor(_args) -> int:
    def row(name, ok, detail=""):
        print(f"  [{'ok' if ok else '--'}] {name} {detail}")
    print(f"toon-motion-studio {__version__}")
    row("python >= 3.10", sys.version_info >= (3, 10), sys.version.split()[0])
    runner = blender_job.find_runner(ROOT)
    row("blender runner", runner is not None, runner[0] if runner else "run scripts/setup_blender.sh")
    row("ffmpeg", shutil.which("ffmpeg") is not None)
    row("llama-cpp-python (optional LLM planner)", importlib.util.find_spec("llama_cpp") is not None)
    row("MoMask checkout (optional text-to-motion)", (ROOT / "third_party/momask-codes/gen_t2m.py").is_file(),
        "run scripts/setup_momask.sh")
    return 0 if runner else 1


def cmd_bvh(args) -> int:
    print(synth_bvh.generate(args.kind, args.out, seconds=args.seconds))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tms", description="Script -> toon 3D animation")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="plan, resolve motion, render, encode")
    r.add_argument("--script"); r.add_argument("--text"); r.add_argument("--config")
    r.add_argument("--plan", help="skip the planner and use this shot-list JSON")
    r.add_argument("--out", default="output/run")
    r.add_argument("--plan-only", action="store_true")
    r.add_argument("--character", help="rigged .fbx/.glb/.gltf (default: built-in toon mannequin)")
    r.add_argument("--width", type=int); r.add_argument("--height", type=int)
    r.add_argument("--start-frame", type=int); r.add_argument("--end-frame", type=int)
    r.set_defaults(fn=cmd_run)
    d = sub.add_parser("doctor", help="check the environment"); d.set_defaults(fn=cmd_doctor)
    b = sub.add_parser("bvh", help="write a procedural test BVH")
    b.add_argument("kind", choices=synth_bvh.KINDS); b.add_argument("out")
    b.add_argument("--seconds", type=float, default=4.0); b.set_defaults(fn=cmd_bvh)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())

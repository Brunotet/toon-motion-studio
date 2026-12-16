"""Procedural BVH generator: guaranteed fallback motion and CI test input.

Skeleton is a T-pose humanoid, Y-up, facing +Z, metres. Motion kinds:
idle, wave, dance, walk. All are periodic over `seconds` (except walk's travel).
"""
from __future__ import annotations

import math
from pathlib import Path

# name, parent, offset
JOINTS = [
    ("Hips", None, (0, 0.95, 0)),
    ("Spine", "Hips", (0, 0.12, 0)),
    ("Chest", "Spine", (0, 0.18, 0)),
    ("Neck", "Chest", (0, 0.22, 0)),
    ("Head", "Neck", (0, 0.10, 0)),
    ("LeftArm", "Chest", (0.18, 0.16, 0)),
    ("LeftForeArm", "LeftArm", (0.28, 0, 0)),
    ("LeftHand", "LeftForeArm", (0.25, 0, 0)),
    ("RightArm", "Chest", (-0.18, 0.16, 0)),
    ("RightForeArm", "RightArm", (-0.28, 0, 0)),
    ("RightHand", "RightForeArm", (-0.25, 0, 0)),
    ("LeftUpLeg", "Hips", (0.09, -0.05, 0)),
    ("LeftLeg", "LeftUpLeg", (0, -0.42, 0)),
    ("LeftFoot", "LeftLeg", (0, -0.42, 0)),
    ("RightUpLeg", "Hips", (-0.09, -0.05, 0)),
    ("RightLeg", "RightUpLeg", (0, -0.42, 0)),
    ("RightFoot", "RightLeg", (0, -0.42, 0)),
]
END_SITES = {
    "Head": (0, 0.2, 0), "LeftHand": (0.1, 0, 0), "RightHand": (-0.1, 0, 0),
    "LeftFoot": (0, -0.06, 0.15), "RightFoot": (0, -0.06, 0.15),
}
KINDS = ("idle", "wave", "dance", "walk")


def _children(name):
    return [j for j in JOINTS if j[1] == name]


def _order():
    out = []

    def walk(n):
        out.append(n)
        for c in _children(n):
            walk(c[0])
    walk("Hips")
    return out


def _pose(kind, joint, t, seconds):
    """Return (rx, ry, rz) degrees for a joint at time t (excluding root translation)."""
    w = 2 * math.pi / seconds          # one cycle per clip
    s1, s2 = math.sin(w * t), math.sin(2 * w * t)
    c1 = math.cos(w * t)
    rx = ry = rz = 0.0
    arm_down = 70.0
    if joint == "LeftArm":
        rz = -arm_down
    elif joint == "RightArm":
        rz = arm_down
    if kind == "idle":
        if joint == "Chest":
            rx = 2.0 * s1
        elif joint == "Head":
            ry = 4.0 * c1
    elif kind == "wave":
        if joint == "RightArm":
            rz = -70.0
        elif joint == "RightForeArm":
            rz = 28.0 * math.sin(2 * w * t * 2)
        elif joint == "Head":
            ry = 8.0 * s1
        elif joint == "Chest":
            ry = -4.0 * s1
    elif kind == "dance":
        if joint == "Hips":
            ry = 18.0 * s1
            rz = 6.0 * s2
        elif joint == "Chest":
            ry = -22.0 * s1
            rx = 4.0 * s2
        elif joint == "Head":
            rz = 8.0 * s2
        elif joint == "LeftArm":
            rz = -70.0 + 55.0 * s2
        elif joint == "RightArm":
            rz = 70.0 - 55.0 * s2
        elif joint == "LeftForeArm":
            rz = -20.0 * c1
        elif joint == "RightForeArm":
            rz = 20.0 * c1
        elif joint in ("LeftUpLeg", "RightUpLeg"):
            rx = -12.0 * abs(s2) - 6.0
        elif joint in ("LeftLeg", "RightLeg"):
            rx = 22.0 * abs(s2) + 8.0
    elif kind == "walk":
        sw = 2 * w * t
        if joint == "LeftUpLeg":
            rx = 28.0 * math.sin(sw)
        elif joint == "RightUpLeg":
            rx = -28.0 * math.sin(sw)
        elif joint == "LeftLeg":
            rx = 30.0 * max(0.0, -math.sin(sw + 0.6)) + 4.0
        elif joint == "RightLeg":
            rx = 30.0 * max(0.0, math.sin(sw - 0.6)) + 4.0
        elif joint == "LeftArm":
            rx = -22.0 * math.sin(sw)
        elif joint == "RightArm":
            rx = 22.0 * math.sin(sw)
        elif joint == "Hips":
            ry = 5.0 * math.sin(sw)
        elif joint == "Chest":
            ry = -6.0 * math.sin(sw)
    return rx, ry, rz


def generate(kind: str, path, seconds: float = 4.0, fps: int = 30) -> str:
    if kind not in KINDS:
        raise ValueError(f"unknown motion kind {kind!r}; choose from {KINDS}")
    seconds = max(1.0, float(seconds))
    frames = max(2, int(round(seconds * fps)))
    order = _order()
    lines = ["HIERARCHY"]

    def emit(name, depth):
        pad = "\t" * depth
        parent = next(j[1] for j in JOINTS if j[0] == name)
        off = next(j[2] for j in JOINTS if j[0] == name)
        kw = "ROOT" if parent is None else "JOINT"
        lines.append(f"{pad}{kw} {name}")
        lines.append(f"{pad}{{")
        lines.append(f"{pad}\tOFFSET {off[0]:.4f} {off[1]:.4f} {off[2]:.4f}")
        if parent is None:
            lines.append(f"{pad}\tCHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation")
        else:
            lines.append(f"{pad}\tCHANNELS 3 Zrotation Xrotation Yrotation")
        kids = _children(name)
        for k in kids:
            emit(k[0], depth + 1)
        if name in END_SITES:
            e = END_SITES[name]
            lines.append(f"{pad}\tEnd Site")
            lines.append(f"{pad}\t{{")
            lines.append(f"{pad}\t\tOFFSET {e[0]:.4f} {e[1]:.4f} {e[2]:.4f}")
            lines.append(f"{pad}\t}}")
        lines.append(f"{pad}}}")

    emit("Hips", 0)
    lines.append("MOTION")
    lines.append(f"Frames: {frames}")
    lines.append(f"Frame Time: {1.0 / fps:.6f}")
    root_y = JOINTS[0][2][1]
    for f in range(frames):
        t = f / fps
        vals = []
        for name in order:
            rx, ry, rz = _pose(kind, name, t, seconds)
            if name == "Hips":
                bob = 0.03 * abs(math.sin(2 * math.pi / seconds * 2 * t)) if kind in ("dance", "walk") else 0.0
                tz = 0.9 * t if kind == "walk" else 0.0
                vals += [0.0, root_y + bob, tz]
            vals += [rz, rx, ry]
        lines.append(" ".join(f"{v:.4f}" for v in vals))
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(p)
    return str(p)

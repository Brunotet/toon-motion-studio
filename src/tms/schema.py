"""Shot-plan schema with tolerant validation (pure Python, no heavy deps).

LLM output is messy, so validation clamps and coerces instead of rejecting
wherever that is safe. It only raises PlanError when there is nothing usable.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Any

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

# alias -> (mode, forced start angle or None). Angle 0 = camera in front of the
# character, 90 = character's left side, 180 = back, 270 = right side.
_ALIASES = {
    "orbit": ("orbit", None), "rotate": ("orbit", None), "turntable": ("orbit", None),
    "spin": ("orbit", None), "revolve": ("orbit", None), "circle": ("orbit", None),
    "static": ("static", None), "fixed": ("static", None), "still": ("static", None),
    "front": ("static", 0.0), "side": ("static", 90.0), "left": ("static", 90.0),
    "right": ("static", 270.0), "back": ("static", 180.0), "rear": ("static", 180.0),
    "dolly_in": ("dolly_in", None), "zoom_in": ("dolly_in", None), "push_in": ("dolly_in", None),
    "dolly_out": ("dolly_out", None), "zoom_out": ("dolly_out", None), "pull_out": ("dolly_out", None),
}
CAMERA_MODES = ("orbit", "static", "dolly_in", "dolly_out")


class PlanError(ValueError):
    def __init__(self, issues):
        self.issues = list(issues)
        super().__init__("; ".join(self.issues))


@dataclass
class Camera:
    mode: str = "orbit"
    start_angle_deg: float = 0.0
    sweep_deg: float = 60.0
    distance: float = 4.5
    height: float = 1.4
    target_height: float = 1.0


@dataclass
class Shot:
    id: str
    motion: str
    duration_s: float
    camera: Camera = field(default_factory=Camera)


@dataclass
class Style:
    outline: bool = True
    outline_px: float = 2.0
    shade_steps: int = 3
    body_color: str = "#e8607a"
    accent_color: str = "#3d4f8f"
    skin_color: str = "#f2c6a0"
    outline_color: str = "#101018"
    background: str = "#fbe9d0"
    ground: bool = True
    ground_color: str = "#d9c3a5"
    transparent: bool = False


@dataclass
class Plan:
    title: str
    fps: int
    shots: list
    style: Style
    warnings: list = field(default_factory=list)

    @property
    def total_s(self) -> float:
        return sum(s.duration_s for s in self.shots)

    def to_dict(self) -> dict:
        return asdict(self)


def _num(value, default, lo, hi, name, warnings):
    try:
        v = float(value)
        if v != v or v in (float("inf"), float("-inf")):
            raise ValueError
    except (TypeError, ValueError):
        if value is not None:
            warnings.append(f"{name}: bad value {value!r}, using {default}")
        return float(default)
    if v < lo or v > hi:
        warnings.append(f"{name}: {v} clamped to [{lo}, {hi}]")
        v = min(max(v, lo), hi)
    return v


def _color(value, default, name, warnings):
    if isinstance(value, str) and HEX.match(value.strip()):
        return value.strip().lower()
    if value is not None:
        warnings.append(f"{name}: bad colour {value!r}, using {default}")
    return default


def _text(value, limit=200):
    s = re.sub(r"\s+", " ", str(value)).strip()
    return s[:limit]


def _norm_key(s: str) -> str:
    return re.sub(r"[\s\-]+", "_", str(s).strip().lower())


def _camera(raw: Any, idx: int, warnings: list) -> Camera:
    cam = Camera()
    if raw is None:
        return cam
    forced = None
    if isinstance(raw, str):
        raw = {"mode": raw}
    if not isinstance(raw, dict):
        warnings.append(f"shot {idx}: camera ignored (not an object)")
        return cam
    mode_raw = raw.get("mode", raw.get("type", "orbit"))
    mode, forced = _ALIASES.get(_norm_key(mode_raw), (None, None))
    if mode is None:
        warnings.append(f"shot {idx}: unknown camera mode {mode_raw!r}, using orbit")
        mode = "orbit"
    cam.mode = mode
    ang = raw.get("start_angle_deg", raw.get("angle", raw.get("angle_deg")))
    cam.start_angle_deg = forced if (forced is not None and ang is None) else _num(
        ang, 0.0, -720, 720, f"shot {idx} camera angle", warnings)
    default_sweep = 60.0 if mode == "orbit" else 0.0
    cam.sweep_deg = _num(raw.get("sweep_deg", raw.get("sweep")), default_sweep, -1080, 1080,
                         f"shot {idx} camera sweep", warnings) if mode == "orbit" else 0.0
    cam.distance = _num(raw.get("distance"), 4.5, 1.5, 15.0, f"shot {idx} camera distance", warnings)
    cam.height = _num(raw.get("height"), 1.4, -1.0, 6.0, f"shot {idx} camera height", warnings)
    cam.target_height = _num(raw.get("target_height"), 1.0, 0.0, 3.0, f"shot {idx} target height", warnings)
    return cam


def _style(raw: Any, warnings: list) -> Style:
    st = Style()
    if not isinstance(raw, dict):
        return st
    st.outline = bool(raw.get("outline", st.outline))
    st.outline_px = _num(raw.get("outline_px"), st.outline_px, 0.5, 8.0, "style.outline_px", warnings)
    st.shade_steps = int(_num(raw.get("shade_steps"), st.shade_steps, 1, 4, "style.shade_steps", warnings))
    for key in ("body_color", "accent_color", "skin_color", "outline_color", "background", "ground_color"):
        setattr(st, key, _color(raw.get(key), getattr(st, key), f"style.{key}", warnings))
    st.ground = bool(raw.get("ground", st.ground))
    st.transparent = bool(raw.get("transparent", st.transparent))
    return st


def validate_plan(data: Any, *, max_total_s: float = 120.0, max_shots: int = 40,
                  default_fps: int = 24) -> Plan:
    warnings: list = []
    if isinstance(data, list):
        data = {"shots": data}
    if not isinstance(data, dict):
        raise PlanError(["plan must be a JSON object or list of shots"])
    raw_shots = data.get("shots")
    if not isinstance(raw_shots, list) or not raw_shots:
        raise PlanError(["plan has no 'shots' list"])
    fps = int(_num(data.get("fps"), default_fps, 12, 60, "fps", warnings))
    if len(raw_shots) > max_shots:
        warnings.append(f"{len(raw_shots)} shots, keeping first {max_shots}")
        raw_shots = raw_shots[:max_shots]

    shots, total, issues = [], 0.0, []
    for i, raw in enumerate(raw_shots, start=1):
        if isinstance(raw, str):
            raw = {"motion": raw}
        if not isinstance(raw, dict):
            issues.append(f"shot {i}: not an object")
            continue
        motion = _text(raw.get("motion", raw.get("action", raw.get("prompt", ""))))
        if not motion:
            issues.append(f"shot {i}: missing 'motion'")
            continue
        dur = _num(raw.get("duration_s", raw.get("duration")), 4.0, 0.5, 20.0, f"shot {i} duration", warnings)
        if total + dur > max_total_s:
            remaining = max_total_s - total
            if remaining < 0.5:
                warnings.append(f"total length capped at {max_total_s}s; dropped shots from {i}")
                break
            warnings.append(f"shot {i} shortened to {remaining:.1f}s to respect max_total_s")
            dur = remaining
        sid = _text(raw.get("id", f"s{i}"), 40)
        sid = re.sub(r"[^A-Za-z0-9_\-]", "_", sid) or f"s{i}"
        if any(s.id == sid for s in shots):
            sid = f"{sid}_{i}"
        shots.append(Shot(id=sid, motion=motion, duration_s=round(dur, 3),
                          camera=_camera(raw.get("camera"), i, warnings)))
        total += dur
    if not shots:
        raise PlanError(issues or ["no valid shots"])
    warnings.extend(issues)
    return Plan(title=_text(data.get("title", "Untitled"), 80) or "Untitled", fps=fps,
                shots=shots, style=_style(data.get("style"), warnings), warnings=warnings)

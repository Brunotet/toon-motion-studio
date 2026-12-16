"""Pure-Python camera and timing math shared by the Blender script and the tests."""
from __future__ import annotations

import math


def source_frame(i: int, fps: float, shot: dict, fit: str = "loop") -> float:
    """Output frame i -> source BVH frame number (float, 1-based)."""
    t = i / fps
    src_fps, n = shot["src_fps"], shot["src_frames"]
    last = (n - 1) / src_fps
    if fit == "stretch":
        span = max(shot["duration_s"] - 1.0 / fps, 1e-6)
        ts = min(t * last / span, last)
    elif fit == "clamp":
        ts = min(t, last)
    else:
        ts = min(t % (n / src_fps), last)
    return 1.0 + ts * src_fps


def camera_position(cam: dict, u: float, cx: float, cy: float, facing_yaw_deg: float = 0.0):
    """Return ((x, y, z) camera, (x, y, z) look-at). Azimuth 0 = in front of a character facing -Y."""
    ue = u * u * (3 - 2 * u)
    az, dist = cam["start_angle_deg"], cam["distance"]
    if cam["mode"] == "orbit":
        az += cam["sweep_deg"] * ue
    elif cam["mode"] == "dolly_in":
        dist *= 1 - 0.45 * ue
    elif cam["mode"] == "dolly_out":
        dist *= 1 + 0.6 * ue
    a = math.radians(az + facing_yaw_deg)
    pos = (cx + math.sin(a) * dist, cy - math.cos(a) * dist, cam["height"])
    return pos, (cx, cy, cam["target_height"])


def moving_average(values: list, window: int) -> list:
    if window <= 1 or len(values) < 3:
        return list(values)
    half, out = window // 2, []
    for i in range(len(values)):
        seg = values[max(0, i - half): i + half + 1]
        out.append(sum(seg) / len(seg))
    return out

"""Bone-name heuristics (pure Python so they can be unit-tested outside Blender).

Two jobs:
  * segment_style(): decide how a mannequin segment should look from joint names.
  * map_bones(): map a source (BVH) skeleton onto a target character rig.
"""
from __future__ import annotations

import re

STYLE_RADIUS = {
    "pelvis": 0.13, "torso": 0.12, "neck": 0.05, "clavicle": 0.05, "upper_arm": 0.052,
    "forearm": 0.046, "hand": 0.058, "thigh": 0.085, "shin": 0.065, "foot": 0.062,
    "finger": 0.014, "default": 0.055,
}
STYLE_MATERIAL = {
    "pelvis": "accent", "thigh": "accent", "shin": "accent", "foot": "accent",
    "hand": "skin", "forearm": "body", "neck": "skin", "finger": "skin",
}
FINGER_WORDS = ("index", "middle", "ring", "pinky", "thumb", "finger")


def tokens(name: str) -> list:
    """'mixamorig:LeftUpLeg' -> ['mixamorig','left','up','leg']; 'Spine1' -> ['spine','1']."""
    parts = re.split(r"[_.:\-\s]+", name)
    out = []
    for p in parts:
        out += [t.lower() for t in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", p)]
    return out


def _joined(name: str) -> str:
    return "".join(tokens(name))


def segment_style(name: str, is_end: bool = False) -> str:
    """Style of the segment ENDING at joint `name` (or the end-site segment of bone `name`)."""
    n = _joined(name)
    if any(w in n for w in FINGER_WORDS):
        return "finger"
    if is_end:
        if "head" in n:
            return "skip"          # head is drawn as a dedicated ellipsoid
        if "hand" in n or "wrist" in n:
            return "hand"
        if "foot" in n or "ankle" in n or "toe" in n:
            return "foot"
        return "default"
    if "head" in n:
        return "neck"
    if any(w in n for w in ("neck", "spine", "chest", "torso", "abdomen")):
        return "torso"
    if any(w in n for w in ("hips", "pelvis", "root")):
        return "pelvis"
    if any(w in n for w in ("upleg", "upperleg", "thigh", "hip")):
        return "pelvis"
    if any(w in n for w in ("collar", "clavicle", "shoulder")):
        return "clavicle"
    if any(w in n for w in ("forearm", "lowerarm", "elbow")):
        return "upper_arm"
    if any(w in n for w in ("wrist", "hand")):
        return "forearm"
    if "arm" in n:
        return "clavicle"
    if "toe" in n:
        return "foot"
    if any(w in n for w in ("knee", "leg", "calf", "shin", "lowerleg")):
        return "thigh"
    if any(w in n for w in ("ankle", "foot")):
        return "shin"
    return "default"


def bone_radius(style: str) -> float:
    return STYLE_RADIUS.get(style, STYLE_RADIUS["default"])


def style_material(style: str) -> str:
    return STYLE_MATERIAL.get(style, "body")


def side_of(name: str) -> str:
    toks = tokens(name)
    for t in toks:
        if t in ("left", "l"):
            return "L"
        if t in ("right", "r"):
            return "R"
    return ""


def _depth(name: str, parents: dict) -> int:
    d, seen = 0, set()
    while parents.get(name) and name not in seen:
        seen.add(name)
        name = parents[name]
        d += 1
    return d


def _ancestors(name: str, parents: dict) -> list:
    out, p = [], parents.get(name)
    while p and p not in out:
        out.append(p)
        p = parents.get(p)
    return out


def _main_chain(members: list, parents: dict) -> list:
    """Drop strays (IK targets, control bones): keep the largest ancestor-connected set."""
    inside, sets = set(members), {}
    for m in members:
        top = ([m] + [a for a in _ancestors(m, parents) if a in inside])[-1]
        sets.setdefault(top, []).append(m)
    return max(sets.values(), key=len)


_ARM_WORDS = ("collar", "clavicle", "shoulder", "arm", "forearm", "elbow", "wrist", "hand", "lowerarm", "upperarm")
_LEG_WORDS = ("hip", "upleg", "upperleg", "thigh", "leg", "knee", "calf", "shin", "ankle", "foot", "toe", "toebase")
_TORSO_WORDS = ("spine", "chest", "torso", "abdomen", "lowerback")


def _role_group(name: str):
    n = _joined(name)
    toks = tokens(name)
    if "end" in toks or "hipjoint" in n or any(w in n for w in FINGER_WORDS):   # CMU 'LHipJoint' is a stub
        return None
    if any(w in n for w in ("hips", "pelvis")) or n in ("root", "hips"):
        return "hips"
    if "head" in n:
        return "head"
    if "neck" in n:
        return "neck"
    if any(w in n for w in _TORSO_WORDS):
        return "torso"
    side = side_of(name)
    if not side:
        return None
    if any(w in n for w in _LEG_WORDS):
        return side + ".leg"
    if any(w in n for w in _ARM_WORDS):
        return side + ".arm"
    return None


def _chains(parents: dict) -> dict:
    groups: dict = {}
    for name in parents:
        g = _role_group(name)
        if g:
            groups.setdefault(g, []).append(name)
    for g in groups:
        groups[g].sort(key=lambda nm: _depth(nm, parents))
        if g.startswith(("L.", "R.")):
            groups[g] = _main_chain(groups[g], parents)
    return groups


def _is_hand(name: str) -> bool:
    n = _joined(name)
    return "hand" in n or "wrist" in n


def _align(src: list, tgt: list, from_end: bool) -> dict:
    out = {}
    n = min(len(src), len(tgt))
    if n == 0:
        return out
    if from_end:
        for k in range(1, n + 1):
            out[src[-k]] = tgt[-k]
    else:
        for k in range(n):
            out[src[k]] = tgt[k]
    return out


def map_bones(src_parents: dict, tgt_parents: dict):
    """Return (mapping src->tgt, roles src->role). Parents dicts: bone -> parent or None."""
    s, t = _chains(src_parents), _chains(tgt_parents)
    mapping, roles = {}, {}

    def add(pairs: dict, role_prefix: str):
        for k, (a, b) in enumerate(pairs.items()):
            mapping[a] = b
            roles[a] = f"{role_prefix}{k}"

    for single in ("hips", "neck", "head"):
        if s.get(single) and t.get(single):
            mapping[s[single][0]] = t[single][0]
            roles[s[single][0]] = single
    if "hips" not in roles.values():  # fall back to skeleton roots
        sr = [b for b, p in src_parents.items() if not p]
        tr = [b for b, p in tgt_parents.items() if not p]
        if sr and tr:
            mapping[sr[0]] = tr[0]
            roles[sr[0]] = "hips"
    if s.get("torso") and t.get("torso"):
        used = set(mapping.values())          # e.g. a root bone already taken by the hips fallback
        ss = s["torso"]
        tt = [x for x in t["torso"] if x not in used] or t["torso"]
        n = len(ss)
        for i, name in enumerate(ss):
            j = round(i * (len(tt) - 1) / (n - 1)) if n > 1 else 0
            mapping[name] = tt[j]
            roles[name] = f"torso{i}"
    for side in ("L", "R"):
        if s.get(side + ".arm") and t.get(side + ".arm"):
            sa, ta = s[side + ".arm"], t[side + ".arm"]
            forearm = any(w in _joined(x) for x in ta for w in ("forearm", "lowerarm"))
            if forearm and not any(_is_hand(x) for x in ta):   # rig ends at the forearm
                sa = [x for x in sa if not _is_hand(x)]
            add(_align(sa, ta, from_end=True), f"{side}.arm")
        if s.get(side + ".leg") and t.get(side + ".leg"):
            add(_align(s[side + ".leg"], t[side + ".leg"], from_end=False), f"{side}.leg")
    return mapping, roles


def followers(tgt_parents: dict, mapping: dict) -> dict:
    """Foot control bones outside their leg chain: {stray foot: mapped leg bone it should ride on}."""
    used, out = set(mapping.values()), {}
    for name in tgt_parents:
        side = side_of(name)
        if name in used or not side or "foot" not in _joined(name) or "end" in tokens(name):
            continue
        legs = [b for b in used if _role_group(b) == side + ".leg"]
        if not legs:
            continue
        anchor = max(legs, key=lambda b: _depth(b, tgt_parents))
        if anchor not in _ancestors(name, tgt_parents):
            out[name] = anchor
    return out

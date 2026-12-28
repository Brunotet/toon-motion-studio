"""Read the humanoid bone table of a VRM character (pure Python, no Blender)."""
from __future__ import annotations

import json
import struct

# standard VRM humanoid names -> parent (body only, which is all retargeting needs)
CANONICAL = {"hips": None, "spine": "hips", "chest": "spine", "upperChest": "chest", "neck": "upperChest", "head": "neck"}
for _side in ("left", "right"):
    CANONICAL.update({
        _side + "Shoulder": "upperChest", _side + "UpperArm": _side + "Shoulder",
        _side + "LowerArm": _side + "UpperArm", _side + "Hand": _side + "LowerArm",
        _side + "UpperLeg": "hips", _side + "LowerLeg": _side + "UpperLeg",
        _side + "Foot": _side + "LowerLeg", _side + "Toes": _side + "Foot",
    })


def read_gltf_json(path) -> dict:
    with open(path, "rb") as f:
        head = f.read(20)
        if len(head) < 20 or head[:4] != b"glTF":
            raise ValueError("not a binary glTF file")
        length, kind = struct.unpack("<II", head[12:20])
        if kind != 0x4E4F534A:
            raise ValueError("first glTF chunk is not JSON")
        return json.loads(f.read(length))


def humanoid_bones(doc: dict) -> dict:
    """{standard name: node name} from VRM 1.0 (VRMC_vrm) or VRM 0.x (VRM) metadata."""
    ext, nodes = doc.get("extensions", {}), doc.get("nodes", [])
    if "VRMC_vrm" in ext:
        table = ext["VRMC_vrm"].get("humanoid", {}).get("humanBones", {})
        pairs = [(k, v.get("node")) for k, v in table.items()]
    elif "VRM" in ext:
        pairs = [(b.get("bone"), b.get("node")) for b in ext["VRM"].get("humanoid", {}).get("humanBones", [])]
    else:
        return {}
    return {k: nodes[i]["name"] for k, i in pairs
            if k in CANONICAL and isinstance(i, int) and 0 <= i < len(nodes) and nodes[i].get("name")}


def canonical_parents(bones: dict) -> dict:
    """Parent table over the standard names present, skipping absent optional bones."""
    out = {}
    for name in bones:
        parent = CANONICAL[name]
        while parent and parent not in bones:
            parent = CANONICAL[parent]
        out[name] = parent
    return out

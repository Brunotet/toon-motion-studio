"""Render an episode: a VRM presenter talks, gestures and emotes, driven by job.json.

    python blender/actor.py --job job.json

Existing frames are skipped, so an interrupted render resumes where it stopped.
"""
import json
import math
import sys
from pathlib import Path

import bpy  # must come before mathutils with the pip module
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import perform as pf  # noqa: E402  (the look and the posing rig)

rs, vrm, smooth, UP = pf.rs, pf.vrm, pf.smooth, pf.UP
MOODS = {"neutral": ("#ffd9c7", "#a9c6f2"), "happy": ("#ffe2b8", "#ffb4c8"), "sad": ("#c9d4e8", "#7e8fb8"),
         "angry": ("#f5c0a8", "#a4688a"), "surprised": ("#fff0b8", "#a8e0e8")}
FACE = {"happy": ("ALL_Fun", "fun", 0.55), "sad": ("ALL_Sorrow", "sorrow", 0.7),
        "angry": ("ALL_Angry", "angry", 0.6), "surprised": ("ALL_Surprised", "surprised", 0.6)}


def lookup(objs, doc, name, preset):
    """[(shape key, weight)] by VRoid key name, else by the VRM 0.x preset table."""
    meshes = [o for o in objs if o.type == "MESH" and o.data.shape_keys]
    hits = [(k, 1.0) for o in meshes for k in o.data.shape_keys.key_blocks if k.name.endswith(name)]
    if hits:
        return hits
    groups = doc.get("extensions", {}).get("VRM", {}).get("blendShapeMaster", {}).get("blendShapeGroups", [])
    for g in groups:
        if str(g.get("presetName", "")).lower() != preset:
            continue
        for bind in g.get("binds", []):
            wanted = doc["meshes"][bind["mesh"]].get("name", "")
            named = [o for o in meshes if o.name.startswith(wanted) or o.data.name.startswith(wanted)]
            for o in named or meshes:
                keys = o.data.shape_keys.key_blocks
                index = bind.get("index", -1) + 1
                if 0 < index < len(keys):
                    hits.append((keys[index], bind.get("weight", 100) / 100))
    return hits


def arm_pose(gesture, side, out, front, t):
    """(upper arm, forearm, palm) directions, or Nones for a resting arm.

    A vertical video is narrow, so hands stay in front of the body: little or no `out`.
    """
    if gesture == "explain":
        fore = front * 0.8 - out * 0.12 + UP * (0.38 + 0.08 * math.sin(6 * t))
        return out * 0.12 - UP * 0.96 + front * 0.22, fore, UP
    if gesture == "shrug":
        return out * 0.15 - UP * 0.97 + front * 0.12, out * 0.3 + front * 0.75 + UP * 0.5, UP
    if side == "right":
        if gesture == "wave":
            swing = -0.14 + 0.18 * math.sin(10.7 * t)
            return out * 0.14 - UP * 0.93 + front * 0.34, UP * 0.9 + out * swing + front * 0.4, front
        if gesture == "point":
            return out * 0.1 - UP * 0.88 + front * 0.46, UP * 0.8 + front * 0.55 - out * 0.15, front
        if gesture == "think":   # hand under the chin, never across the face
            return front * 0.45 - UP * 0.89 + out * 0.08, UP * 0.55 - out * 0.78 + front * 0.28, UP
        if gesture == "present":
            return out * 0.12 - UP * 0.92 + front * 0.36, out * 0.05 + front * 0.7 + UP * 0.6, UP
    return None, None, None


def pose_arm(rig, side, out, front, gesture, weight, t):
    rest_upper = (out * 0.24 - UP * 0.97).normalized()
    rest_fore = (out * 0.08 + front * 0.2 - UP * 0.98).normalized()
    upper, fore, palm = arm_pose(gesture, side, out, front, t)
    if upper is None:
        weight, upper, fore = 0.0, rest_upper, rest_fore
    rig.aim(side + "UpperArm", side + "LowerArm", rest_upper.slerp(upper.normalized(), weight))
    fore = fore.normalized()
    if fore.z > 0.3:      # raise through the front so the hand never swings out of frame
        mid = (out * 0.05 + front * 0.99).normalized()
        now = rest_fore.slerp(mid, weight * 2) if weight < 0.5 else mid.slerp(fore, weight * 2 - 1)
    else:
        now = rest_fore.slerp(fore, weight)
    rig.aim(side + "LowerArm", side + "Hand", now)
    if palm is not None and weight > 0.01:
        rig.palm_to(side + "LowerArm", side + "LowerArm", side + "Hand", palm, 0.65 * weight)
        rig.palm_to(side + "Hand", side + "LowerArm", side + "Hand", palm, weight)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    job = json.loads(Path(argv[argv.index("--job") + 1]).read_text(encoding="utf-8"))
    fps, width, height, lines = job["fps"], job["width"], job["height"], job["lines"]
    out = Path(job["frames_dir"])
    scene, chars = rs.setup_scene({
        "render": {"engine": "CYCLES", "width": width, "height": height, "samples": 12, "fps": fps},
        "style": {"background": "#cfe0ff", "transparent": False}})
    scene.cycles.transparent_max_bounces = 128
    rs.enable_addons()
    pf.gradient_sky(scene)
    ramp = next(n for n in scene.world.node_tree.nodes if n.type == "VALTORGB").color_ramp
    doc = vrm.read_gltf_json(job["character"])
    bones = vrm.humanoid_bones(doc)
    arm, objs = rs.import_character(job["character"], chars, 1.6)
    arm.animation_data_clear()
    bpy.context.view_layer.update()
    rig = pf.Rig(arm, bones)
    left = rig.at("leftUpperLeg") - rig.at("rightUpperLeg")
    left.z = 0
    left.normalize()
    front = left.cross(UP).normalized()
    pf.restyle(objs, doc, (front * 0.62 + left * 0.38 + UP * 0.68).normalized())

    blink = lookup(objs, doc, "EYE_Close", "blink")
    smile = lookup(objs, doc, "MTH_Fun", "fun")
    feel = {name: lookup(objs, doc, key, preset) for name, (key, preset, _) in FACE.items()}
    shapes = {v: lookup(objs, doc, "MTH_" + v.upper(), v) for v in "aiueo"}
    every = [hits for hits in [blink, smile, *feel.values(), *shapes.values()]]
    used = {key for hits in every for key, _ in hits}
    rs.log("face shapes: " + ", ".join(f"{v}={len(h)}" for v, h in shapes.items()) + f" blink={len(blink)}")

    head_z, hips = rig.at("head").z, rig.at("hips")
    top = head_z + 0.27
    bottoms = {"medium": hips.z - 0.22, "close": head_z - 0.36}
    sensor = 36.0 if height >= width else 36.0 * height / width
    cam, target = rs.make_camera(scene)
    cam.data.lens = 85

    for i in range(job["frames"]):
        final = out / f"frame_{i:05d}.png"
        if final.is_file():
            continue
        t = i / fps
        line = next((x for x in reversed(lines) if x["start"] <= t), lines[0])
        start, end = line["start"], line["end"]
        weight = smooth(t, start, start + 0.4) * (1 - smooth(t, end - 0.3, end))
        gesture, emotion, shot = line["gesture"], line["emotion"], line["shot"]
        mouth = job["mouth"][i]

        rig.reset()
        pf.sway_hair(arm, front, t)
        sway = math.sin(2 * math.pi * t / 3.4)
        yaw = {"left": 0.22, "right": -0.22}.get(shot, 0.08) + 0.03 * sway
        rig.move("hips", left * (0.012 * sway))
        rig.turn("spine", Quaternion(front, 0.025 * sway))
        if "chest" in bones:
            rig.turn("chest", Quaternion(UP, 0.04 * sway))
        rig.turn("head", Quaternion(UP, yaw * 0.7))
        tilt = 0.03 * math.sin(1.9 * t) + {"think": 0.13, "wave": -0.08}.get(gesture, 0.0) * weight
        rig.turn("head", Quaternion(front, tilt))
        nod = 0.035 * mouth + (0.1 * weight * math.sin(9 * (t - start)) if gesture == "nod" else 0.0)
        rig.turn("head", Quaternion(left, nod))
        if gesture == "shake":
            rig.turn("head", Quaternion(UP, 0.16 * weight * math.sin(9 * (t - start))))
        pose_arm(rig, "left", left, front, gesture, weight, t)
        pose_arm(rig, "right", -left, front, gesture, weight, t)

        values = {}

        def use(hits, amount):
            for key, base in hits:
                values[key] = max(values.get(key, 0.0), min(1.0, base * amount))

        if emotion in FACE:
            use(feel[emotion], FACE[emotion][2] * smooth(t, start, start + 0.25))
        else:
            use(smile, 0.4)
        use(blink, 1.0 if t > 1 and (t % 3.1) < 0.14 else 0.0)
        if mouth > 0.08:
            use(shapes[job["vowel"][i]], mouth * (0.75 if emotion in FACE else 1.0))
        for key in used:
            key.value = values.get(key, 0.0)

        for element, colour in zip(ramp.elements, MOODS[emotion]):
            element.color = rs.hex_rgba(colour)
        bottom = bottoms["close" if shot == "close" else "medium"]
        distance = (top - bottom) * 1.15 / (sensor / 85) * (1.0 - 0.06 * smooth(t, start, end))
        target.location = Vector((hips.x, hips.y, (top + bottom) / 2))
        cam.location = target.location + (Quaternion(UP, yaw) @ front) * distance + Vector((0, 0, 0.04))
        scene.render.filepath = str(final)
        bpy.ops.render.render(write_still=True)
    rs.log(f"done: {job['frames']} frames")


if __name__ == "__main__":
    main()

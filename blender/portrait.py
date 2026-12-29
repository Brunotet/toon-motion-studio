"""Still character card from a VRM: relaxed pose, warm toon shading, thin outline.

    python blender/portrait.py --character X.vrm --out card.png
"""
import math
import sys
from pathlib import Path

import bpy  # must come before mathutils with the pip module
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_scene as rs  # noqa: E402  (also puts src/ on sys.path)
from tms import vrm  # noqa: E402

UP = Vector((0, 0, 1))


def joint(arm, name):
    return arm.matrix_world @ arm.pose.bones[name].head


def aim(arm, bone, child, direction):
    """Turn `bone` about its head until its child joint lies along `direction` (world space)."""
    bpy.context.view_layer.update()
    current = (joint(arm, child) - joint(arm, bone)).normalized()
    turn = current.rotation_difference(direction.normalized())
    q = arm.matrix_world.to_quaternion()
    local = (q.inverted() @ turn @ q).to_matrix().to_4x4()
    pb = arm.pose.bones[bone]
    pivot = Matrix.Translation(pb.head)
    pb.matrix = pivot @ local @ pivot.inverted() @ pb.matrix
    bpy.context.view_layer.update()


def warm_shadows():
    """Anime shading: a soft rosy shadow instead of a grey one."""
    for mat in bpy.data.materials:
        if not mat.use_nodes:
            continue
        for node in mat.node_tree.nodes:
            if node.type == "VALTORGB" and len(node.color_ramp.elements) > 1:
                node.color_ramp.elements[0].color = (0.72, 0.58, 0.63, 1)
                node.color_ramp.elements[1].position = 0.42


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    path = argv[argv.index("--character") + 1]
    out = str(Path(argv[argv.index("--out") + 1]).resolve())
    job = {"render": {"engine": "CYCLES", "width": 720, "height": 1080, "samples": 24, "fps": 12},
           "style": {"background": "#f7e3d2", "transparent": False, "outline": True, "outline_px": 2.6,
                     "outline_color": "#3a2430"}}
    scene, chars = rs.setup_scene(job)
    rs.enable_addons()
    rs.setup_outline(scene, job["style"], chars, outer_only=True)
    doc = vrm.read_gltf_json(path)
    bones = vrm.humanoid_bones(doc)
    alpha = {m.get("name"): m.get("alphaMode", "OPAQUE") for m in doc.get("materials", [])}
    arm, objs = rs.import_character(path, chars, 1.6)
    bpy.context.view_layer.update()

    left = joint(arm, bones["leftUpperLeg"]) - joint(arm, bones["rightUpperLeg"])
    left.z = 0
    left.normalize()
    front = left.cross(UP).normalized()      # the file says which side is left, so this is the face side
    rs.convert_existing_materials(objs, 2, front * 0.65 + left * 0.35 + UP * 0.67, alpha)
    warm_shadows()

    for side, s in (("left", 1.0), ("right", -1.0)):
        aim(arm, bones[side + "UpperArm"], bones[side + "LowerArm"], left * (0.30 * s) - UP * 0.95)
        aim(arm, bones[side + "LowerArm"], bones[side + "Hand"], left * (0.14 * s) + front * 0.2 - UP * 0.97)

    names = []
    for o in objs:
        keys = o.data.shape_keys if o.type == "MESH" else None
        if keys:
            for k in keys.key_blocks:
                names.append(k.name)
                if "MTH_Fun" in k.name:
                    k.value = 0.8
    rs.log(f"shape keys: {len(names)} e.g. {names[1:5]}")

    top = joint(arm, bones["head"]).z + 0.24
    knee = joint(arm, bones["leftLowerLeg"]).z
    hips = joint(arm, bones["hips"])
    cam, target = rs.make_camera(scene)
    cam.data.lens = 85
    distance = (top - knee) * 1.08 / (36 / 85)
    target.location = Vector((hips.x, hips.y, (top + knee) / 2))
    cam.location = target.location + (Quaternion(UP, math.radians(16)) @ front) * distance
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    rs.log(f"saved {out}")


if __name__ == "__main__":
    main()

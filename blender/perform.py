"""A short anime greeting by a VRM character: wave, eye contact, blink, happy eyes, moving hair.

    python blender/perform.py --character X.vrm --out frames_dir [--frames 36]

Look: the artist's own MToon shade colours, a cool rim light, and coloured inner and outer
lines (inverted hull that respects texture transparency).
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
DOWN = -UP
FPS = 12
FEATURES = ("EYE", "BROW", "MOUTH", "HIGHLIGHT", "IRIS")   # drawn flat, no extra lines
WARM = (0.62, 0.48, 0.56)


def smooth(t, a, b):
    x = max(0.0, min(1.0, (t - a) / (b - a)))
    return x * x * (3 - 2 * x)


# ------------------------------------------------------------------ look
def shade_tints(doc):
    """VRM 0.x MToon: shadow multiplier per material, taken from the artist's lit and shade colours."""
    out = {}
    for p in doc.get("extensions", {}).get("VRM", {}).get("materialProperties", []):
        v = p.get("vectorProperties", {})
        lit, shade = v.get("_Color"), v.get("_ShadeColor")
        if lit and shade:
            t = tuple(max(0.45, min(1.0, rs.srgb_to_linear(min(1.0, s)) / max(rs.srgb_to_linear(min(1.0, c)), 0.02)))
                      for s, c in zip(shade[:3], lit[:3]))
            if min(t) < 0.9:
                out[p.get("name")] = t
    return out


def base_image(mat):
    if mat is None or not mat.use_nodes:
        return None
    nodes = mat.node_tree.nodes
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is not None and bsdf.inputs["Base Color"].is_linked:
        stack = [bsdf.inputs["Base Color"].links[0].from_node]
        while stack:
            n = stack.pop()
            if n.type == "TEX_IMAGE" and n.image:
                return n.image
            stack += [link.from_node for i in n.inputs for link in i.links]
    return next((n.image for n in nodes if n.type == "TEX_IMAGE" and n.image), None)


def anime_material(name, image, color, tint, mode, light, rim=False, line=False, hidden=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    node, link = nt.nodes.new, nt.links.new

    def vec(operation, a, b=None):
        n = node("ShaderNodeVectorMath")
        n.operation = operation
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, tuple):
                n.inputs[i].default_value = v
            else:
                link(v, n.inputs[i])
        return n

    def calc(operation, a, b):
        n = node("ShaderNodeMath")
        n.operation = operation
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                link(v, n.inputs[i])
        return n.outputs[0]

    def scaled(v, factor):
        n = vec("SCALE", v)
        link(factor, n.inputs["Scale"])
        return n.outputs[0]

    def step(value, lo, hi):
        n = node("ShaderNodeMapRange")
        link(value, n.inputs[0])
        n.inputs[1].default_value, n.inputs[2].default_value = lo, hi
        return n.outputs[0]

    alpha = None
    if image is not None:
        tex = node("ShaderNodeTexImage")
        tex.image = image
        base, alpha = tex.outputs["Color"], tex.outputs["Alpha"]
    else:
        rgb = node("ShaderNodeRGB")
        rgb.outputs[0].default_value = color
        base = rgb.outputs[0]
    geo = node("ShaderNodeNewGeometry")
    if line:
        shade = vec("MULTIPLY", base, (0.14, 0.08, 0.13)).outputs[0]
    elif tint is None:
        shade = base
    else:
        dot = vec("DOT_PRODUCT", geo.outputs["Normal"], tuple(light))
        lit = step(dot.outputs["Value"], -0.05, 0.03)
        factor = vec("ADD", tint, scaled(tuple(1.0 - c for c in tint), lit)).outputs[0]
        shade = vec("MULTIPLY", base, factor).outputs[0]
        if rim:
            weight = node("ShaderNodeLayerWeight")
            edge = step(weight.outputs["Facing"], 0.66, 0.74)
            shade = vec("ADD", shade, scaled((0.055, 0.085, 0.16), edge)).outputs[0]
    fac = None
    if alpha is not None and mode != "OPAQUE":
        fac = alpha if mode == "BLEND" else calc("GREATER_THAN", alpha, 0.5)
    if line:
        near = calc("SUBTRACT", 1.0, geo.outputs["Backfacing"])     # flipped hull: show only the far side
        fac = near if fac is None else calc("MULTIPLY", calc("GREATER_THAN", alpha, 0.5), near)
    emission = node("ShaderNodeEmission")
    link(shade, emission.inputs["Color"])
    surface = emission.outputs[0]
    if hidden or fac is not None:
        clear = node("ShaderNodeBsdfTransparent")
        mix = node("ShaderNodeMixShader")
        if hidden:
            mix.inputs[0].default_value = 0.0
        else:
            link(fac, mix.inputs[0])
        link(clear.outputs[0], mix.inputs[1])
        link(surface, mix.inputs[2])
        surface = mix.outputs[0]
    out = node("ShaderNodeOutputMaterial")
    link(surface, out.inputs["Surface"])
    return mat


def restyle(objs, doc, light):
    tints = shade_tints(doc)
    modes = {m.get("name"): m.get("alphaMode", "OPAQUE") for m in doc.get("materials", [])}
    made = {}
    for o in objs:
        if o.type != "MESH" or o.hide_render or not o.material_slots:
            continue
        originals = [s.material for s in o.material_slots]
        lines = []
        for i, old in enumerate(originals):
            key = old.name if old else "none"
            if key not in made:
                name = key if key in modes else key.rsplit(".", 1)[0]
                feature = any(w in name.upper() for w in FEATURES)
                image = base_image(old)
                color = tuple(old.diffuse_color) if old else (0.8, 0.8, 0.8, 1)
                mode = modes.get(name, "OPAQUE")
                made[key] = (
                    anime_material("a_" + key, image, color, None if feature else tints.get(name, WARM), mode,
                                   light, rim="SKIN" not in name.upper()),
                    anime_material("o_" + key, image, color, None, mode, light, line=True, hidden=feature))
            o.material_slots[i].material = made[key][0]
            lines.append(made[key][1])
        for m in lines:
            o.data.materials.append(m)
        hull = o.modifiers.new("Outline", "SOLIDIFY")
        hull.thickness, hull.offset = 0.0021, 1.0
        hull.use_flip_normals, hull.use_rim = True, False
        hull.material_offset = len(originals)
    rs.log(f"look: {len(made)} materials, {len(tints)} artist shade colours")


def gradient_sky(scene):
    nt = scene.world.node_tree
    background = nt.nodes.get("Background")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    split = nt.nodes.new("ShaderNodeSeparateXYZ")
    span = nt.nodes.new("ShaderNodeMapRange")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    nt.links.new(coord.outputs["Generated"], split.inputs[0])
    nt.links.new(split.outputs["Z"], span.inputs[0])
    span.inputs[1].default_value, span.inputs[2].default_value = -0.22, 0.2
    nt.links.new(span.outputs[0], ramp.inputs["Fac"])
    ramp.color_ramp.elements[0].color = rs.hex_rgba("#ffd9c7")
    ramp.color_ramp.elements[1].color = rs.hex_rgba("#a9c6f2")
    nt.links.new(ramp.outputs["Color"], background.inputs[0])


def expressions(objs, doc):
    """{role: [(shape key, weight)]} by VRoid key name, else by the VRM 0.x preset table."""
    meshes = [o for o in objs if o.type == "MESH" and o.data.shape_keys]
    groups = doc.get("extensions", {}).get("VRM", {}).get("blendShapeMaster", {}).get("blendShapeGroups", [])
    out = {}
    for role, name, preset in (("smile", "MTH_Fun", "fun"), ("blink", "EYE_Close", "blink"), ("joy", "EYE_Joy", "joy")):
        hits = [(k, 1.0) for o in meshes for k in o.data.shape_keys.key_blocks if name in k.name]
        if not hits:
            for g in groups:
                if str(g.get("presetName", "")).lower() != preset:
                    continue
                for bind in g.get("binds", []):
                    wanted = doc["meshes"][bind["mesh"]].get("name", "")
                    named = [o for o in meshes if o.name.startswith(wanted) or o.data.name.startswith(wanted)]
                    for o in named or meshes:
                        keys = o.data.shape_keys.key_blocks
                        index = bind.get("index", -1) + 1      # key 0 is Basis
                        if 0 < index < len(keys):
                            hits.append((keys[index], bind.get("weight", 100) / 100))
        out[role] = hits
    return out


# ------------------------------------------------------------------ posing
class Rig:
    def __init__(self, arm, bones):
        self.arm, self.names = arm, bones
        self.q = arm.matrix_world.to_quaternion()

    def bone(self, key):
        return self.arm.pose.bones[self.names[key]]

    def at(self, key):
        return self.arm.matrix_world @ self.bone(key).head

    def reset(self):
        for pb in self.arm.pose.bones:
            pb.matrix_basis = Matrix.Identity(4)

    def turn(self, key, world_q):
        bpy.context.view_layer.update()
        pb = self.bone(key)
        local = (self.q.inverted() @ world_q @ self.q).to_matrix().to_4x4()
        pivot = Matrix.Translation(pb.head)
        pb.matrix = pivot @ local @ pivot.inverted() @ pb.matrix
        bpy.context.view_layer.update()

    def aim(self, key, child, direction):
        bpy.context.view_layer.update()
        current = (self.at(child) - self.at(key)).normalized()
        self.turn(key, current.rotation_difference(direction.normalized()))

    def move(self, key, offset):
        bpy.context.view_layer.update()
        pb = self.bone(key)
        pb.matrix = Matrix.Translation(self.arm.matrix_world.to_3x3().inverted() @ offset) @ pb.matrix

    def palm_to(self, key, start, end, want, share):
        """Roll a bone about the start->end axis so the palm (down in T-pose) faces `want`."""
        bpy.context.view_layer.update()
        pb = self.bone(key)
        now = self.q @ pb.matrix.to_quaternion()
        rest = self.q @ pb.bone.matrix_local.to_quaternion()
        palm = (now @ rest.inverted()) @ DOWN
        axis = (self.at(end) - self.at(start)).normalized()
        a, b = palm - axis * palm.dot(axis), want - axis * want.dot(axis)
        if a.length > 1e-4 and b.length > 1e-4:
            angle = a.angle(b) * (1 if a.cross(b).dot(axis) >= 0 else -1)
            self.turn(key, Quaternion(axis, angle * share))


def sway_hair(arm, front, t):
    q = arm.matrix_world.to_quaternion()
    for n, pb in enumerate(arm.pose.bones):
        if "hair" not in pb.name.lower():
            continue
        depth, parent = 0, pb.parent
        while parent is not None and "hair" in parent.name.lower():
            depth, parent = depth + 1, parent.parent
        axis = pb.bone.matrix_local.to_quaternion().inverted() @ (q.inverted() @ front)
        angle = math.radians(1.8) * math.sin(2 * math.pi * 0.9 * t - 0.8 * depth + (n % 5) * 0.5)
        pb.matrix_basis = Quaternion(axis, angle).to_matrix().to_4x4()


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]

    def arg(flag, default=None):
        return argv[argv.index(flag) + 1] if flag in argv else default

    path = arg("--character")
    out = Path(arg("--out")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    frames = int(arg("--frames", 36))
    job = {"render": {"engine": "CYCLES", "width": 720, "height": 900, "samples": 16, "fps": FPS},
           "style": {"background": "#cfe0ff", "transparent": False}}
    scene, chars = rs.setup_scene(job)
    scene.cycles.transparent_max_bounces = 128
    rs.enable_addons()
    gradient_sky(scene)
    doc = vrm.read_gltf_json(path)
    bones = vrm.humanoid_bones(doc)
    arm, objs = rs.import_character(path, chars, 1.6)
    arm.animation_data_clear()
    bpy.context.view_layer.update()
    rig = Rig(arm, bones)

    left = rig.at("leftUpperLeg") - rig.at("rightUpperLeg")
    left.z = 0
    left.normalize()
    front, right = left.cross(UP).normalized(), -left
    restyle(objs, doc, (front * 0.62 + left * 0.38 + UP * 0.68).normalized())
    faces = expressions(objs, doc)
    rs.log("expr " + ", ".join(f"{k}={len(v)}" for k, v in faces.items()))

    hips = rig.at("hips")
    top, bottom = rig.at("head").z + 0.27, hips.z - 0.18
    span = (top - bottom) * 1.12
    cam, target = rs.make_camera(scene)
    cam.data.lens = 85
    centre = Vector((hips.x, hips.y, (top + bottom) / 2))

    for i in range(frames):
        t = i / FPS
        rig.reset()
        sway_hair(arm, front, t)
        sway = math.sin(2 * math.pi * t / 3)
        yaw = math.radians(18 - 14 * smooth(t, 0, 3))
        lift = smooth(t, 0.15, 0.85) * (1 - smooth(t, 2.45, 2.95))
        joy = smooth(t, 1.35, 1.6) * (1 - smooth(t, 2.05, 2.3))

        rig.move("hips", left * (0.016 * sway))
        rig.turn("spine", Quaternion(front, 0.03 * sway))
        if "chest" in bones:
            rig.turn("chest", Quaternion(UP, 0.06 * sway))
        rig.turn("head", Quaternion(UP, yaw * 0.7))              # eye contact
        rig.turn("head", Quaternion(front, -0.15 * lift))
        rig.turn("head", Quaternion(left, 0.06 * joy))

        rig.aim("leftUpperArm", "leftLowerArm", left * 0.24 - UP * 0.97)
        rig.aim("leftLowerArm", "leftHand", left * 0.08 + front * 0.2 - UP * 0.98)

        wave = math.sin(2 * math.pi * 1.7 * (t - 0.75)) * smooth(t, 0.75, 1.0) * (1 - smooth(t, 2.25, 2.5))
        idle_upper = (right * 0.24 - UP * 0.97).normalized()
        high_upper = (right * 0.52 - UP * 0.66 + front * 0.5).normalized()
        idle_fore = (right * 0.08 + front * 0.2 - UP * 0.98).normalized()
        mid_fore = (right * 0.55 + front * 0.83).normalized()
        high_fore = (UP * 0.92 + right * (0.18 + 0.28 * wave) + front * 0.28).normalized()
        fore = (idle_fore.slerp(mid_fore, lift * 2) if lift < 0.5 else mid_fore.slerp(high_fore, lift * 2 - 1))
        rig.aim("rightUpperArm", "rightLowerArm", idle_upper.slerp(high_upper, lift))
        rig.aim("rightLowerArm", "rightHand", fore)
        if lift > 0.01:
            rig.palm_to("rightLowerArm", "rightLowerArm", "rightHand", front, 0.65 * lift)
            rig.palm_to("rightHand", "rightLowerArm", "rightHand", front, lift)

        blink = 1.0 if (0.42 <= t < 0.55 or 2.62 <= t < 2.75) else 0.0
        for key, w in faces["smile"]:
            key.value = w * 0.6
        for key, w in faces["blink"]:
            key.value = w * blink
        for key, w in faces["joy"]:
            key.value = w * joy

        distance = span / (36 / 85) * (1.03 - 0.07 * smooth(t, 0, 3))
        target.location = centre + right * (0.03 * lift)
        cam.location = target.location + (Quaternion(UP, yaw) @ front) * distance + Vector((0, 0, 0.05))
        scene.render.filepath = str(out / f"frame_{i:04d}.png")
        bpy.ops.render.render(write_still=True)
    rs.log(f"done: {frames} frames")


if __name__ == "__main__":
    main()

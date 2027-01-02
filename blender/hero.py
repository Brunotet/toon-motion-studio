"""Proof shot: a realistic adult (Microsoft Rocketbox, MIT) in a generated robe and turban walks
and then gestures (motion capture) while the camera circles him. He never stops for the camera.

    python blender/hero.py --avatar DIR --walk walk.bvh --gesture clip.fbx --sky sky.hdr --out frames
"""
import math
import random
import sys
from pathlib import Path

import bpy  # must come before bmesh/mathutils with the pip module
import bmesh
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_scene as rs  # noqa: E402  (importers, retargeter; adds src/ to the path)
from tms import bonemap  # noqa: E402

FPS, WALK, TOTAL = 24, 3.0, 6.0
UP = Vector((0, 0, 1))
# (start, end, from, to) with each view as (azimuth deg, distance, camera height, lens); 0 = front, 180 = behind
SHOTS = (
    (0.0, 1.5, (180, 3.8, 0.7, 40), (95, 3.4, 1.3, 40)),
    (1.5, 3.0, (95, 3.4, 1.3, 40), (8, 3.0, 1.55, 55)),
    (3.0, 4.5, (-115, 3.6, 3.5, 35), (-55, 3.1, 2.5, 35)),
    (4.5, 6.0, (48, 2.7, 0.25, 28), (-40, 2.4, 0.55, 28)),
)


def material(name, colour, rough=0.85):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = rs.hex_rgba(colour)
    shader.inputs["Roughness"].default_value = rough
    return m


def add(name, mesh_maker, colour, loc, scale, rot=(0, 0, 0), rough=0.9):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    mesh_maker(bm)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material(name, colour, rough))
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location, obj.scale, obj.rotation_euler = loc, scale, rot
    return obj


def cube(bm):
    bmesh.ops.create_cube(bm, size=1.0)


def ball(bm):
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=18, radius=0.5)
    for f in bm.faces:
        f.smooth = True


def rock(bm):
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.5)
    rng = random.Random(len(bm.verts))
    for v in bm.verts:
        v.co *= rng.uniform(0.75, 1.2)


def landscape(sky_path):
    scene = bpy.context.scene
    world = bpy.data.worlds.new("sky")
    world.use_nodes = True
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    background = nodes.get("Background")
    if sky_path and Path(sky_path).is_file():
        env = nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(str(Path(sky_path).resolve()))
        links.new(env.outputs["Color"], background.inputs["Color"])
        background.inputs["Strength"].default_value = 0.8
    else:
        background.inputs["Color"].default_value = rs.hex_rgba("#a9c8ee")
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    scene.collection.objects.link(sun)
    sun.data.energy, sun.data.angle = 3.2, math.radians(1.5)
    sun.data.color = (1.0, 0.86, 0.68)
    sun.rotation_euler = (math.radians(58), 0, math.radians(40))

    ground = add("ground", cube, "#b99566", (0, 0, -0.5), (140, 140, 1), rough=1.0)
    nt = ground.data.materials[0].node_tree
    shader = nt.nodes.get("Principled BSDF")
    coord = nt.nodes.new("ShaderNodeNewGeometry")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.7
    noise.inputs["Detail"].default_value = 12
    noise.inputs["Roughness"].default_value = 0.65
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.35, 0.7
    ramp.color_ramp.elements[0].color = rs.hex_rgba("#9a774e")
    ramp.color_ramp.elements[1].color = rs.hex_rgba("#c9a878")
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.5
    bump.inputs["Distance"].default_value = 0.08
    nt.links.new(coord.outputs["Position"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], shader.inputs["Normal"])

    rng = random.Random(4)
    for i in range(220):
        r, a = rng.uniform(1.5, 16), rng.uniform(0, math.tau)
        s = rng.uniform(0.03, 0.14) if i % 9 else rng.uniform(0.25, 0.7)
        if s > 0.2 and r < 5:
            r += 5
        add("rock", rock, rng.choice(("#8d7a62", "#a08c70", "#756550")), (r * math.cos(a), r * math.sin(a), s * 0.2),
            (s, s * 0.8, s * 0.6), (0, 0, a))
    for i in range(11):                # mud-brick houses all round, so the orbit has depth
        a = i * math.tau / 11 + 0.3
        r = rng.uniform(11, 17)
        w, h = rng.uniform(2.5, 4.5), rng.uniform(2.4, 4.2)
        x, y = r * math.cos(a), r * math.sin(a)
        face = a + math.pi / 2
        add("house", cube, rng.choice(("#c7a274", "#b78d61", "#d4b386")), (x, y, h / 2), (w, 2.4, h), (0, 0, face))
        add("roof", cube, "#8a6844", (x, y, h + 0.08), (w + 0.25, 2.65, 0.16), (0, 0, face))
        inward = Vector((-math.cos(a), -math.sin(a), 0)) * 1.22
        add("door", cube, "#3c2618", (x + inward.x, y + inward.y, 0.95), (0.9, 0.08, 1.9), (0, 0, face))


def dress_materials(objects, textures):
    """Rebuild each avatar material from the texture files that share its name."""
    files = {p.name.lower(): p for p in textures.glob("*")}
    done = set()
    for obj in objects:
        if obj.type != "MESH":
            continue
        for slot in obj.material_slots:
            m = slot.material
            if m is None or m.name in done:
                continue
            done.add(m.name)
            key = m.name.split(".")[0].lower()
            colour = files.get(key + "_color.tga")
            if colour is None:
                print(f"[hero] no texture for material {m.name}", flush=True)
                continue
            m.use_nodes = True
            nt = m.node_tree
            nt.nodes.clear()
            shader = nt.nodes.new("ShaderNodeBsdfPrincipled")
            out = nt.nodes.new("ShaderNodeOutputMaterial")
            nt.links.new(shader.outputs[0], out.inputs["Surface"])
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(str(colour))
            nt.links.new(tex.outputs["Color"], shader.inputs["Base Color"])
            shader.inputs["Roughness"].default_value = 0.62
            shader.inputs["Specular IOR Level"].default_value = 0.3
            if "opacity" in key:
                nt.links.new(tex.outputs["Alpha"], shader.inputs["Alpha"])
            normal = files.get(key + "_normal.tga")
            if normal is not None:
                ntex = nt.nodes.new("ShaderNodeTexImage")
                ntex.image = bpy.data.images.load(str(normal))
                ntex.image.colorspace_settings.name = "Non-Color"
                nmap = nt.nodes.new("ShaderNodeNormalMap")
                nmap.inputs["Strength"].default_value = 0.8
                nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
                nt.links.new(nmap.outputs["Normal"], shader.inputs["Normal"])


def garment(source, words, push, colour):
    """Costume on demand: copy the body faces that follow the named bones, puff them out, recolour.

    The copy keeps the skin weights, so it bends exactly like the body under it.
    """
    names = {g.index: g.name.lower() for g in source.vertex_groups}
    keep = set()
    for v in source.data.vertices:
        if v.groups:
            top = max(v.groups, key=lambda g: g.weight)
            if any(word in names[top.group] for word in words):
                keep.add(v.index)
    cloth = source.copy()
    cloth.data = source.data.copy()
    for collection in source.users_collection:
        collection.objects.link(cloth)
    bm = bmesh.new()
    bm.from_mesh(cloth.data)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index not in keep], context="VERTS")
    bm.normal_update()
    step = push / max(1e-6, source.matrix_world.to_scale().x)
    for v in bm.verts:
        v.co += v.normal * step
    bm.to_mesh(cloth.data)
    bm.free()
    weave = material("cloth", colour, 0.92)
    nt = weave.node_tree
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 90
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.01
    position = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(position.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], nt.nodes.get("Principled BSDF").inputs["Normal"])
    cloth.data.materials.clear()
    cloth.data.materials.append(weave)
    for polygon in cloth.data.polygons:
        polygon.material_index = 0
    return cloth


def find_bone(arm, *endings):
    for ending in endings:
        for pb in arm.pose.bones:
            if pb.name.lower().endswith(ending):
                return pb.name
    raise RuntimeError(f"no bone ending {endings}")


def yaw_to_front(arm):
    """Rotation about Z that turns the skeleton to face -Y, read from where its thighs are."""
    left = (arm.matrix_world @ arm.pose.bones[find_bone(arm, "l thigh")].head
            - arm.matrix_world @ arm.pose.bones[find_bone(arm, "r thigh")].head)
    front = left.cross(UP)
    return -math.pi / 2 - math.atan2(front.y, front.x)


def copy_pose(src, arm, order, hips, yaw, origin, start, ratio):
    """Same skeleton family: give every bone the source bone's world rotation."""
    turn = Quaternion(UP, yaw)
    inverse = arm.matrix_world.to_quaternion().inverted()
    posed = {}
    for bone in order:
        rest = bone.matrix_local
        default = (posed[bone.parent.name] @ (bone.parent.matrix_local.inverted() @ rest)) if bone.parent else rest.copy()
        other = src.pose.bones.get(bone.name)
        matrix = default
        if other is not None and bone.parent is not None:
            rotation = inverse @ (turn @ (src.matrix_world @ other.matrix).to_quaternion())
            head = default.translation
            if bone.name == hips:
                here = src.matrix_world @ other.head
                moved = turn @ Vector((here.x - start.x, here.y - start.y, 0))
                world = Vector((origin.x + moved.x * ratio, origin.y + moved.y * ratio, here.z * ratio))
                head = arm.matrix_world.inverted() @ world
            matrix = Matrix.Translation(head) @ rotation.to_matrix().to_4x4()
        posed[bone.name] = matrix
        arm.pose.bones[bone.name].matrix_basis = default.inverted() @ matrix


def camera_for(cam, t, subject):
    start, end, a, b = next((s for s in SHOTS if s[0] <= t < s[1]), SHOTS[-1])
    u = min(1.0, max(0.0, (t - start) / (end - start)))
    u = u * u * (3 - 2 * u)
    azimuth, distance, height, lens = [a[i] + (b[i] - a[i]) * u for i in range(4)]
    angle = math.radians(azimuth)
    target = Vector((subject.x, subject.y, 1.12))
    cam.location = Vector((subject.x + math.sin(angle) * distance, subject.y - math.cos(angle) * distance, height))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    cam.data.dof.focus_distance = (target - cam.location).length


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]

    def arg(flag, default=None):
        return argv[argv.index(flag) + 1] if flag in argv else default

    avatar = Path(arg("--avatar")).resolve()
    out = Path(arg("--out")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    shard, shards = int(arg("--shard", 0)), int(arg("--shards", 1))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rs.enable_addons()
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 28
    scene.cycles.max_bounces = 4
    scene.cycles.transparent_max_bounces = 32
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 960, 540
    scene.render.fps = FPS
    scene.view_settings.view_transform = "AgX"
    chars = bpy.data.collections.new("Chars")
    scene.collection.children.link(chars)
    landscape(arg("--sky"))

    model = sorted(p for p in (avatar / "Export").glob("*.fbx") if "facial" not in p.name.lower())[0]
    arm, objects = rs.import_character(model, chars, 1.76)
    arm.animation_data_clear()
    bpy.context.view_layer.update()
    meshes = [o for o in objects if o.type == "MESH" and not o.hide_render]
    if any("hipoly" in o.name.lower() for o in meshes):
        for o in meshes:
            o.hide_render = "hipoly" not in o.name.lower()
        meshes = [o for o in meshes if not o.hide_render]
    dress_materials(meshes, avatar / "Textures")
    turn = Matrix.Rotation(yaw_to_front(arm), 4, "Z")
    arm.matrix_world = turn @ arm.matrix_world
    bpy.context.view_layer.update()

    body = max(meshes, key=lambda o: len(o.data.vertices))
    print(f"[hero] body {body.name}, {len(body.data.vertices)} verts, groups {len(body.vertex_groups)}", flush=True)
    garment(body, ("spine", "clavicle", "upperarm", "forearm", "pelvis", "thigh"), 0.018, "#243a6b")
    garment(body, ("pelvis",), 0.032, "#8e2a2f")
    turban = add("turban", ball, "#e9e2d2", (0, 0, 0), (0.25, 0.28, 0.16))
    jewel = add("jewel", ball, "#b8182c", (0, 0, 0), (0.04, 0.03, 0.055), rough=0.1)

    head_name, hips_name = find_bone(arm, " head"), find_bone(arm, "pelvis")
    head_rest = (arm.matrix_world @ arm.data.bones[head_name].matrix_local).to_quaternion()
    order = sorted(arm.data.bones, key=lambda b: len(b.parent_recursive))
    hips_height = (arm.matrix_world @ arm.data.bones[hips_name].head_local).z

    # part 1: walking, from CMU motion capture
    src = rs.import_bvh(arg("--walk"))
    rs.normalize_scale(src, scene)
    src_parents = {b.name: (b.parent.name if b.parent else None) for b in src.data.bones}
    skip = ("twist", "nub")
    kept = {}
    for bone in arm.data.bones:
        if not any(s in bone.name.lower() for s in skip):
            parent = bone.parent
            while parent is not None and any(s in parent.name.lower() for s in skip):
                parent = parent.parent
            kept[bone.name] = parent.name if parent else None
    mapping, roles = bonemap.map_bones(src_parents, kept)
    print("[hero] walk mapping: " + ", ".join(f"{s}->{t}" for s, t in mapping.items())[:900], flush=True)
    walker = rs.Retargeter(src, arm, mapping, roles, scene)
    source_frames = [1 + min(i / FPS, WALK) * 120 for i in range(int(WALK * FPS))]
    centres = walker.prepare(source_frames)

    # part 2: a Rocketbox gesture clip, same skeleton family
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(Path(arg("--gesture")).resolve()))
    clip_objects = [o for o in bpy.data.objects if o not in before]
    for o in clip_objects:
        o.hide_render = True
    clip = next(o for o in clip_objects if o.type == "ARMATURE")
    action = clip.animation_data.action
    first, last = action.frame_range
    scene.frame_set(int(first))
    bpy.context.view_layer.update()
    clip_yaw = yaw_to_front(clip)
    clip_hips = clip.matrix_world @ clip.pose.bones[find_bone(clip, "pelvis")].head
    ratio = hips_height / max(0.1, clip_hips.z)
    print(f"[hero] gesture frames {first:.0f}-{last:.0f}, ratio {ratio:.2f}", flush=True)

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = 2.2

    for i in range(int(TOTAL * FPS)):
        final = out / f"frame_{i:05d}.png"
        if i % shards != shard or final.is_file():
            continue
        t = i / FPS
        if t < WALK:
            walker.pose(source_frames[i])
            subject = centres[i]
        else:
            f = first + ((t - WALK) * FPS) % max(1.0, last - first)
            scene.frame_set(int(f), subframe=f - int(f))
            bpy.context.view_layer.update()
            copy_pose(clip, arm, order, hips_name, clip_yaw, centres[-1], clip_hips, ratio)
            subject = centres[-1]
        bpy.context.view_layer.update()
        head = arm.matrix_world @ arm.pose.bones[head_name].head
        delta = (arm.matrix_world @ arm.pose.bones[head_name].matrix).to_quaternion() @ head_rest.inverted()
        turban.location = head + delta @ Vector((0, 0.012, 0.165))
        jewel.location = head + delta @ Vector((0, -0.128, 0.165))
        turban.rotation_euler = jewel.rotation_euler = delta.to_euler()
        camera_for(cam, t, subject)
        scene.render.filepath = str(final)
        bpy.ops.render.render(write_still=True)
    print(f"[hero] shard {shard}/{shards} done", flush=True)


if __name__ == "__main__":
    main()

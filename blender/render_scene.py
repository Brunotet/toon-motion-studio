"""Runs INSIDE Blender. Renders a job.json produced by tms.pipeline.

    python blender/render_scene.py --job job.json                      (pip `bpy`)
    blender -b --python blender/render_scene.py -- --job job.json      (portable Blender)

Design rules: resumable (existing frames are skipped), atomic frame writes, every
optional feature wrapped so one failure degrades the look instead of killing the run.
Look: emission-only toon shading (works in Cycles CPU and Eevee) + Freestyle outlines.
"""
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

import bpy  # must come first: the pip `bpy` module only makes bmesh/mathutils importable after this
import bmesh
from mathutils import Matrix, Quaternion, Vector

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
from tms import bonemap, timing, vrm  # noqa: E402

HEAD_R = 0.15   # big head reads as a cartoon character, not a mannequin
CHUNK = 1.15    # limb thickness multiplier

# (name, material, outlined, (toward left, toward front, up), radii), all in head radii
FACE_PARTS = [
    ("hair", "hair", True, (0.0, -0.16, 0.22), (1.08, 1.08, 1.0)),
    ("tail", "hair", True, (0.0, -1.25, -0.15), (0.32, 0.34, 0.70)),
    ("eye_l", "eye", False, (0.34, 0.89, -0.04), (0.13, 0.09, 0.21)),
    ("eye_r", "eye", False, (-0.34, 0.89, -0.04), (0.13, 0.09, 0.21)),
    ("glint_l", "glint", False, (0.38, 0.97, 0.05), (0.045, 0.03, 0.06)),
    ("glint_r", "glint", False, (-0.30, 0.97, 0.05), (0.045, 0.03, 0.06)),
    ("cheek_l", "cheek", False, (0.58, 0.71, -0.28), (0.13, 0.07, 0.07)),
    ("cheek_r", "cheek", False, (-0.58, 0.71, -0.28), (0.13, 0.07, 0.07)),
    ("mouth", "eye", False, (0.0, 0.87, -0.42), (0.17, 0.07, 0.05)),
]


def log(msg):
    print(f"[tms-blender] {msg}", flush=True)


def fmt(v):
    return tuple(round(float(x), 3) for x in v)


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgba(h, alpha=1.0):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), alpha)


# --------------------------------------------------------------------------- scene setup
def setup_scene(job):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    r, st = job["render"], job["style"]
    scene.render.resolution_x, scene.render.resolution_y = r["width"], r["height"]
    scene.render.resolution_percentage = 100
    scene.render.fps = r["fps"]

    engine = r["engine"].upper()
    if engine == "CYCLES":
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = r["samples"]
        for attr, val in (("use_denoising", False), ("max_bounces", 0), ("transparent_max_bounces", 32),
                          ("filter_width", 1.0)):
            try:
                setattr(scene.cycles, attr, val)
            except Exception:
                pass
    else:
        for cand in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
            try:
                scene.render.engine = cand
                break
            except TypeError:
                continue
        try:
            scene.eevee.taa_render_samples = r["samples"]
        except Exception:
            pass

    try:
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.look = "None"
    except Exception as e:
        log(f"colour management: {e}")

    world = bpy.data.worlds.new("TMS_World")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_rgba(st["background"])
        bg.inputs[1].default_value = 1.0
    scene.world = world

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if st["transparent"] else "RGB"
    scene.render.film_transparent = bool(st["transparent"])

    chars = bpy.data.collections.new("Chars")
    scene.collection.children.link(chars)
    return scene, chars


def enable_addons():
    """Importers are bundled add-ons; make sure they are on (factory-empty settings may disable them)."""
    try:
        import addon_utils
    except ImportError:
        return
    for mod in ("io_anim_bvh", "io_scene_fbx", "io_scene_gltf2"):
        try:
            addon_utils.enable(mod, default_set=False, persistent=False)
        except Exception as e:
            log(f"add-on {mod} not enabled: {e}")


def setup_outline(scene, st, chars, outer_only=False):
    """outer_only: one clean line round the whole figure (textured anime characters draw their own detail)."""
    if not st["outline"]:
        scene.render.use_freestyle = False
        return
    try:
        scene.render.use_freestyle = True
        scene.render.line_thickness_mode = "ABSOLUTE"
        scene.render.line_thickness = st["outline_px"]
        vl = scene.view_layers[0]
        vl.use_freestyle = True
        fs = vl.freestyle_settings
        ls = fs.linesets[0] if len(fs.linesets) else fs.linesets.new("outline")
        ls.select_silhouette = not outer_only
        ls.select_border = not outer_only
        ls.select_crease = not outer_only
        ls.select_external_contour = outer_only
        ls.select_by_collection = True
        ls.collection = chars
        if ls.linestyle is None:
            ls.linestyle = bpy.data.linestyles.new("outline")
        ls.linestyle.color = hex_rgba(st["outline_color"])[:3]
        ls.linestyle.thickness = st["outline_px"]
    except Exception as e:
        log(f"outline setup failed, rendering without outlines: {e}")


def make_camera(scene):
    cam_data = bpy.data.cameras.new("TMS_Cam")
    cam_data.lens = 35          # wide enough to keep a 1.7 m character fully in frame at 4-6 m
    cam_data.clip_start, cam_data.clip_end = 0.05, 200
    cam = bpy.data.objects.new("TMS_Cam", cam_data)
    target = bpy.data.objects.new("TMS_Target", None)
    scene.collection.objects.link(cam)
    scene.collection.objects.link(target)
    con = cam.constraints.new("TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    scene.camera = cam
    return cam, target


def flat_material(name, rgba):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = rgba
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return mat


def make_ground(scene, st):
    """Ground plane plus a soft-looking contact shadow disc (returned so it can follow the character)."""
    if not st["ground"]:
        return None
    mesh = bpy.data.meshes.new("TMS_Ground")
    s = 200.0
    mesh.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    mesh.update()
    obj = bpy.data.objects.new("TMS_Ground", mesh)
    scene.collection.objects.link(obj)
    r, g, b, _ = hex_rgba(st["ground_color"])
    obj.data.materials.append(flat_material("TMS_Ground", (r, g, b, 1)))

    n = 40
    disc = bpy.data.meshes.new("TMS_Shadow")
    verts = [(0.38 * math.cos(2 * math.pi * i / n), 0.38 * math.sin(2 * math.pi * i / n), 0.004) for i in range(n)]
    disc.from_pydata(verts, [], [tuple(range(n))])
    disc.update()
    shadow = bpy.data.objects.new("TMS_Shadow", disc)
    scene.collection.objects.link(shadow)
    shadow.data.materials.append(flat_material("TMS_Shadow", (r * 0.7, g * 0.68, b * 0.7, 1)))
    return shadow


# --------------------------------------------------------------------------- toon materials
RAMPS = {1: [(0.0, 1.0)], 2: [(0.0, 0.62), (0.45, 1.0)], 3: [(0.0, 0.45), (0.3, 0.72), (0.6, 1.0)],
         4: [(0.0, 0.38), (0.25, 0.60), (0.5, 0.80), (0.7, 1.0)]}


def _toon_nodes(mat, steps, light_dir, base_rgba=None, base_socket=None, alpha_socket=None):
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    geo = nodes.new("ShaderNodeNewGeometry")
    comb = nodes.new("ShaderNodeCombineXYZ")
    ld = Vector(light_dir).normalized()
    comb.inputs[0].default_value, comb.inputs[1].default_value, comb.inputs[2].default_value = ld.x, ld.y, ld.z
    dot = nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    links.new(geo.outputs["Normal"], dot.inputs[0])
    links.new(comb.outputs[0], dot.inputs[1])
    ma = nodes.new("ShaderNodeMath")
    ma.operation = "MULTIPLY_ADD"
    links.new(dot.outputs["Value"], ma.inputs[0])
    ma.inputs[1].default_value = 0.5
    ma.inputs[2].default_value = 0.5
    ramp = nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "CONSTANT"
    stops = RAMPS.get(max(1, min(4, steps)), RAMPS[3])
    while len(cr.elements) > 1:
        cr.elements.remove(cr.elements[-1])
    for i, (pos, v) in enumerate(stops):
        el = cr.elements[0] if i == 0 else cr.elements.new(pos)
        el.position = pos
        el.color = (1, 1, 1, 1) if v >= 1 else (v * 0.96, v * 0.97, v, 1)
    links.new(ma.outputs[0], ramp.inputs["Fac"])
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    links.new(ramp.outputs["Color"], mix.inputs[6])
    if base_socket is not None:
        links.new(base_socket, mix.inputs[7])
    else:
        mix.inputs[7].default_value = base_rgba or (0.8, 0.8, 0.8, 1)
    em = nodes.new("ShaderNodeEmission")
    links.new(mix.outputs[2], em.inputs["Color"])
    surface = em.outputs[0]
    if alpha_socket is not None:       # cut-out hair, lashes, eyes
        cut = nodes.new("ShaderNodeMath")
        cut.operation = "GREATER_THAN"
        links.new(alpha_socket, cut.inputs[0])
        cut.inputs[1].default_value = 0.5
        clear = nodes.new("ShaderNodeBsdfTransparent")
        blend = nodes.new("ShaderNodeMixShader")
        links.new(cut.outputs[0], blend.inputs[0])
        links.new(clear.outputs[0], blend.inputs[1])
        links.new(surface, blend.inputs[2])
        surface = blend.outputs[0]
    out = nodes.new("ShaderNodeOutputMaterial")
    links.new(surface, out.inputs["Surface"])
    for n in nodes:
        if n.type == "OUTPUT_MATERIAL" and n is not out:
            n.is_active_output = False
    out.is_active_output = True


def toon_material(name, hex_color, steps, light_dir):
    mat = bpy.data.materials.new(name)
    _toon_nodes(mat, steps, light_dir, base_rgba=hex_rgba(hex_color))
    return mat


def convert_existing_materials(objs, steps, light_dir, alpha_modes=None):
    done = set()
    for o in objs:
        if o.type != "MESH":
            continue
        for slot in o.material_slots:
            mat = slot.material
            if mat is None or mat.name in done:
                continue
            done.add(mat.name)
            try:
                mat.use_nodes = True
                socket, alpha, color = None, None, (0.8, 0.8, 0.8, 1)
                nodes = mat.node_tree.nodes
                bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
                tex = next((n for n in nodes if n.type == "TEX_IMAGE" and n.image), None)
                if bsdf is not None:
                    inp = bsdf.inputs["Base Color"]
                    if inp.is_linked:
                        socket = inp.links[0].from_socket
                    else:
                        color = tuple(inp.default_value)
                    a = bsdf.inputs.get("Alpha")
                    if a is not None and a.is_linked:
                        alpha = a.links[0].from_socket
                elif tex is not None:          # unlit materials (common in VRM) have no Principled node
                    socket = tex.outputs["Color"]
                    if (alpha_modes or {}).get(mat.name, "OPAQUE") != "OPAQUE":
                        alpha = tex.outputs["Alpha"]
                _toon_nodes(mat, steps, light_dir, base_rgba=color, base_socket=socket, alpha_socket=alpha)
            except Exception as e:
                log(f"could not toonify material {mat.name}: {e}")


# --------------------------------------------------------------------------- BVH helpers
def parse_bvh_header(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.strip().lower().startswith("frame time:"):
                return 1.0 / float(line.split(":", 1)[1])
    return 30.0


def import_bvh(path):
    before = set(bpy.data.objects)
    bpy.ops.import_anim.bvh(filepath=str(path), axis_forward="-Z", axis_up="Y", rotate_mode="NATIVE",
                            global_scale=1.0, frame_start=1, use_fps_scale=False,
                            update_scene_fps=False, update_scene_duration=False)
    new = [o for o in bpy.data.objects if o not in before and o.type == "ARMATURE"]
    if not new:
        raise RuntimeError(f"BVH import produced no armature: {path}")
    arm = new[0]
    bpy.context.view_layer.update()
    return arm


def joint_heads(arm):
    mw = arm.matrix_world
    return {pb.name: mw @ pb.head for pb in arm.pose.bones}


def normalize_scale(arm, scene):
    """Handle cm/m/odd units: scale the armature so joint height is ~1.45 m."""
    scene.frame_set(1)
    zs = [v.z for v in joint_heads(arm).values()]
    h = max(zs) - min(zs)
    if h > 1e-6 and not (1.0 <= h <= 2.2):
        s = 1.45 / h
        arm.scale = (s, s, s)
        bpy.context.view_layer.update()
        log(f"rescaled BVH armature by {s:.4f} (joint height was {h:.3f})")


def set_source_frame(scene, f):
    base = int(math.floor(f))
    scene.frame_set(base, subframe=f - base)


# --------------------------------------------------------------------------- mannequin
class Mannequin:
    def __init__(self, arm, scene, chars, mats):
        self.arm, self.scene, self.chars = arm, scene, chars
        self.segments, self.objs, self.face_parts, self.lateral = [], [], [], None
        mesh = bpy.data.meshes.new("TMS_Sphere")
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=14, radius=1.0)
        bm.to_mesh(mesh)
        bm.free()
        for p in mesh.polygons:
            p.use_smooth = True
        self.mesh = mesh

        def add(kind, a, b, style):
            if style == "skip":
                return
            self._new(kind, a, b, bonemap.bone_radius(style) * CHUNK, mats[bonemap.style_material(style)])

        bones = arm.data.bones
        root_name = next((b.name for b in bones if b.parent is None), None)
        for b in bones:
            if b.parent is not None:
                add("link", b.parent.name, b.name, bonemap.segment_style(b.name))
            if not b.children:
                add("end", b.name, b.name, bonemap.segment_style(b.name, is_end=True))
        if root_name:
            add("point", root_name, root_name, "pelvis")
        head = next((b for b in bones if "head" in bonemap._joined(b.name)
                     and "end" not in bonemap.tokens(b.name)), None)
        if head is not None and head.parent is not None:
            self._new("head", head.parent.name, head.name, HEAD_R, mats["skin"])
            self._add_face({b.name: (b.parent.name if b.parent else None) for b in bones}, mats)

    def _part(self, name, mat, collection):
        data = self.mesh.copy()          # own mesh copy so each part can hold its own material
        data.materials.append(mat)
        obj = bpy.data.objects.new(name, data)
        obj.rotation_mode = "QUATERNION"
        collection.objects.link(obj)
        self.objs.append(obj)
        return obj

    def _new(self, kind, a, b, radius, mat):
        obj = self._part(f"seg_{a}_{b}", mat, self.chars)
        self.segments.append({"kind": kind, "a": a, "b": b, "obj": obj, "r": radius})

    def _add_face(self, parents, mats):
        groups = bonemap._chains(parents)
        for g in (".arm", ".leg"):
            left, right = groups.get("L" + g), groups.get("R" + g)
            if left and right:
                i = min(1, len(left) - 1, len(right) - 1)
                self.lateral = (left[i], right[i])
                break
        if self.lateral is None:
            return
        face = bpy.data.collections.get("Face")
        if face is None:
            face = bpy.data.collections.new("Face")   # outside Chars: no outline around tiny features
            self.scene.collection.children.link(face)
        for name, mat, outlined, offset, radii in FACE_PARTS:
            obj = self._part(f"face_{name}", mats[mat], self.chars if outlined else face)
            self.face_parts.append((obj, offset, radii))

    def _head_rotation(self, up):
        """Head frame from the body's left-right axis: local X = left, -Y = front, Z = up."""
        pb, mw = self.arm.pose.bones, self.arm.matrix_world
        left = (mw @ pb[self.lateral[0]].head) - (mw @ pb[self.lateral[1]].head)
        left -= up * left.dot(up)
        if left.length < 1e-6:
            left = up.orthogonal()
        left.normalize()
        back = up.cross(left)
        return Matrix((left, back, up)).transposed().to_quaternion()

    def endpoints(self, seg):
        pb = self.arm.pose.bones
        mw = self.arm.matrix_world
        if seg["kind"] == "link":
            return mw @ pb[seg["a"]].head, mw @ pb[seg["b"]].head
        if seg["kind"] == "end":
            p = pb[seg["a"]]
            return mw @ p.head, mw @ p.tail
        if seg["kind"] == "point":
            v = mw @ pb[seg["a"]].head
            return v, v
        # head: ellipsoid beyond the head joint, along neck->head
        a, b = mw @ pb[seg["a"]].head, mw @ pb[seg["b"]].head
        d = (b - a)
        d = d.normalized() if d.length > 1e-6 else Vector((0, 0, 1))
        return b - d * (HEAD_R * 0.1), b + d * (HEAD_R * 1.9)

    def all_points(self):
        mw = self.arm.matrix_world
        pts = []
        for pb in self.arm.pose.bones:
            pts.append(mw @ pb.head)
            pts.append(mw @ pb.tail)
        return pts

    def pose(self, ground_shift):
        shift = Vector((0, 0, ground_shift))
        head_frame = None
        for seg in self.segments:
            p0, p1 = self.endpoints(seg)
            d = p1 - p0
            length = d.length
            obj, r = seg["obj"], seg["r"]
            obj.location = (p0 + p1) / 2 + shift
            if seg["kind"] == "head" and self.lateral:
                q = self._head_rotation(d.normalized())
                obj.rotation_quaternion = q
                obj.scale = (r * 0.95, r * 0.95, r)
                head_frame = (obj.location.copy(), q, r)
                continue
            if length > 1e-5:
                up = "X" if abs(d.normalized().y) > 0.9 else "Y"
                obj.rotation_quaternion = d.to_track_quat("Z", up)
            else:
                obj.rotation_quaternion = Quaternion((1, 0, 0, 0))
            obj.scale = (r, r, max(r, length / 2 + r * 0.35))
        if head_frame:
            center, q, r = head_frame
            for obj, (left, front, up), radii in self.face_parts:
                obj.rotation_quaternion = q
                obj.location = center + q @ (Vector((left, -front, up)) * r)
                obj.scale = Vector(radii) * r

    def hips_world(self):
        root = next(b for b in self.arm.pose.bones if b.parent is None)
        return self.arm.matrix_world @ root.head

    def cleanup(self):
        for obj in self.objs:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data and data.users == 0:
                bpy.data.meshes.remove(data)
        if self.mesh.users == 0:
            bpy.data.meshes.remove(self.mesh)


# --------------------------------------------------------------------------- retarget
class Retargeter:
    """Rest-pose-delta retarget of a BVH armature onto a rigged character armature."""

    def __init__(self, src, tgt, mapping, roles, scene):
        self.src, self.tgt, self.map, self.roles, self.scene = src, tgt, mapping, roles, scene
        self.rev = {t: s for s, t in mapping.items()}
        sb, tb = src.data.bones, tgt.data.bones
        self.hips_s = next((s for s, r in roles.items() if r == "hips"), None)
        self.hips_t = mapping.get(self.hips_s)
        if not self.hips_s or not self.hips_t:
            raise RuntimeError("retarget: could not identify hips in both skeletons")
        # align facing: compare lateral axis (left leg root -> right leg root)
        self.yaw = Matrix.Identity(4)
        ls = next((s for s, r in roles.items() if r == "L.leg0"), None)
        rs = next((s for s, r in roles.items() if r == "R.leg0"), None)
        if ls and rs:
            sl = (src.matrix_world @ sb[ls].head_local) - (src.matrix_world @ sb[rs].head_local)
            tl = (tgt.matrix_world @ tb[mapping[ls]].head_local) - (tgt.matrix_world @ tb[mapping[rs]].head_local)
            ang = math.atan2(tl.y, tl.x) - math.atan2(sl.y, sl.x)
            self.yaw = Matrix.Rotation(ang, 4, "Z")
            log(f"retarget yaw alignment {math.degrees(ang):.1f} deg")
        self.sw = self.yaw @ src.matrix_world
        self.tw = tgt.matrix_world
        self.tq = self.tw.to_quaternion()
        self.s_rest_rot = {s: (self.sw @ sb[s].matrix_local).to_quaternion() for s in mapping}
        self.t_rest_rot = {t: (self.tw @ tb[t].matrix_local).to_quaternion() for t in mapping.values()}
        self.t_head_rest = self.tw @ tb[self.hips_t].head_local
        zs = [(self.tw @ tb[t].head_local).z for t in mapping.values()]
        self.t_ground, self.t_h = min(zs), max(zs) - min(zs)
        self.order = sorted(tb, key=lambda b: len(b.parent_recursive))
        self.fix = self._rest_alignment()
        self.heading = Quaternion((1, 0, 0, 0))
        self.follow = bonemap.followers({b.name: (b.parent.name if b.parent else None) for b in tb}, mapping)
        if self.follow:
            log(f"retarget: control bones riding on legs: {self.follow}")
        tgt.animation_data_clear()
        self.k = 1.0
        self.s_ground = 0.0
        self.s_hips0 = Vector((0, 0, 0))
        self.last_max_angle = 0.0
        log(f"retarget: target hips bone {self.hips_t}, rest head {fmt(self.t_head_rest)}, "
            f"ground {self.t_ground:.3f}, height {self.t_h:.3f}, bones in order {len(self.order)}")

    def _rest_alignment(self):
        """Per limb bone: the rotation that points the target's rest bone the way the source's rest bone points.

        Without it, a T-pose source on an A-pose character leaves every arm angle wrong by the difference.
        """
        sb, tb, fix = self.src.data.bones, self.tgt.data.bones, {}
        for side in "LR":
            for kind in ("arm", "leg"):
                chain = sorted((s for s, r in self.roles.items() if r.startswith(f"{side}.{kind}")),
                               key=lambda s: len(sb[s].parent_recursive))
                chain = chain[-3:] if kind == "arm" else chain[:3]
                last = None
                for a, b in zip(chain, chain[1:]):
                    ds = (self.sw @ sb[b].head_local) - (self.sw @ sb[a].head_local)
                    dt = (self.tw @ tb[self.map[b]].head_local) - (self.tw @ tb[self.map[a]].head_local)
                    if ds.length > 1e-6 and dt.length > 1e-6:
                        last = dt.normalized().rotation_difference(ds.normalized())
                        fix[a] = last
                if last is not None and (kind == "arm" or len(chain) < 3):
                    fix[chain[-1]] = last      # hands keep the forearm's correction
        log("retarget rest correction (deg): "
            + ", ".join(f"{s}={math.degrees(q.angle):.0f}" for s, q in fix.items()))
        return fix

    def prepare(self, frames):
        """frames: list of source float frames. Computes heading, scale, ground and root reference."""
        zmin, hips = 1e9, []
        for idx, f in enumerate(frames):
            set_source_frame(self.scene, f)
            heads = [(self.sw @ self.src.pose.bones[s].head) for s in self.map]
            zmin = min(zmin, min(v.z for v in heads))
            hips.append(self.sw @ self.src.pose.bones[self.hips_s].head)
            if idx == 0:      # turn the whole clip so the performer starts facing the camera
                pb = self.src.pose.bones[self.hips_s]
                turn = (self.sw @ pb.matrix).to_quaternion() @ self.s_rest_rot[self.hips_s].inverted()
                fwd = turn @ Vector((0, -1, 0))
                self.heading = Quaternion((0, 0, 1), -math.atan2(fwd.x, -fwd.y))
        rest = [(self.sw @ self.src.data.bones[s].head_local).z for s in self.map]
        s_h = max(rest) - min(rest)
        self.s_ground = zmin
        self.s_hips0 = hips[0].copy()
        self.k = (self.t_h / s_h) if s_h > 1e-6 else 1.0
        log(f"retarget: source height {s_h:.3f}, scale k={self.k:.3f}, source ground {zmin:.3f}")
        return [self._hips_target(h) for h in hips]

    def _hips_target(self, h):
        d = self.heading @ Vector((h.x - self.s_hips0.x, h.y - self.s_hips0.y, 0.0))
        x = self.t_head_rest.x + d.x * self.k
        y = self.t_head_rest.y + d.y * self.k
        z = self.t_ground + (h.z - self.s_ground) * self.k
        return Vector((x, y, z))

    def pose(self, f):
        set_source_frame(self.scene, f)
        tb, mp = self.tgt.data.bones, {}
        twi = self.tw.inverted()
        biggest = 0.0
        for bone in self.order:
            rest = bone.matrix_local
            if bone.parent is not None:
                default = mp[bone.parent.name] @ (bone.parent.matrix_local.inverted() @ rest)
            else:
                default = rest.copy()
            s_name = self.rev.get(bone.name)
            if s_name is not None:
                spb = self.src.pose.bones[s_name]
                s_rot = (self.sw @ spb.matrix).to_quaternion()
                delta = self.heading @ (s_rot @ self.s_rest_rot[s_name].inverted())
                biggest = max(biggest, math.degrees(delta.angle))
                aligned = self.fix.get(s_name, Quaternion()) @ self.t_rest_rot[bone.name]
                arm_rot = self.tq.inverted() @ (delta @ aligned)
                if bone.name == self.hips_t:
                    head = twi @ self._hips_target(self.sw @ spb.head)
                else:
                    head = default.translation
                pose_m = Matrix.Translation(head) @ arm_rot.to_matrix().to_4x4()
            else:
                pose_m = default
            mp[bone.name] = pose_m
            self.tgt.pose.bones[bone.name].matrix_basis = default.inverted() @ pose_m
        for name, anchor in self.follow.items():   # second pass: the anchor is now posed
            bone, parent = tb[name], tb[name].parent
            pose_m = mp[anchor] @ (tb[anchor].matrix_local.inverted() @ bone.matrix_local)
            if parent is not None:
                default = mp[parent.name] @ (parent.matrix_local.inverted() @ bone.matrix_local)
            else:
                default = bone.matrix_local.copy()
            self.tgt.pose.bones[name].matrix_basis = default.inverted() @ pose_m
        self.last_max_angle = biggest

    def hips_world(self):
        return None


def import_character(path, chars, height_m):
    path = str(path)
    before = set(bpy.data.objects)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".vrm":                      # VRM is glTF-binary with extra metadata
        import shutil
        import tempfile
        tmp = os.path.join(tempfile.mkdtemp(), "character.glb")
        shutil.copyfile(path, tmp)
        bpy.ops.import_scene.gltf(filepath=tmp)
    else:
        raise RuntimeError(f"unsupported character format {ext} (use .fbx, .glb, .gltf or .vrm)")
    new = [o for o in bpy.data.objects if o not in before]
    arms = [o for o in new if o.type == "ARMATURE"]
    if not arms:
        raise RuntimeError("character file has no armature (needs a rigged character)")
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        chars.objects.link(o)
    bpy.context.view_layer.update()
    log("character objects: " + ", ".join(f"{o.name}[{o.type}]" for o in new[:12]))
    for a in arms:
        log(f"armature {a.name}: loc={fmt(a.location)} rot={fmt(a.rotation_euler)} scale={fmt(a.scale)} "
            f"bones={len(a.data.bones)} parent={a.parent.name if a.parent else None}")
        log("bones: " + ", ".join(f"{b.name}<{b.parent.name if b.parent else '-'}" for b in a.data.bones)[:1500])
    # The glTF importer adds helper meshes (e.g. a 2 m 'Icosphere' bone-shape): keep only skinned character meshes.
    all_meshes = [o for o in new if o.type == "MESH"]
    skinned = [o for o in all_meshes if o.parent in arms or any(
        m.type == "ARMATURE" and m.object in arms for m in o.modifiers)]
    meshes = skinned or all_meshes
    for o in all_meshes:
        if o not in meshes:
            o.hide_render = True
            log(f"hiding helper mesh {o.name} (not skinned to the character)")
    for m in meshes[:4]:
        log(f"mesh {m.name}: dims={fmt(m.dimensions)} scale={fmt(m.scale)} "
            f"parent={m.parent.name if m.parent else None} verts={len(m.data.vertices)}")
    if height_m and meshes:
        zs = [(o.matrix_world @ Vector(c)).z for o in meshes for c in o.bound_box]
        ext_z = max(zs) - min(zs)
        log(f"character mesh height before scaling: {ext_z:.4f} (target {height_m})")
        if ext_z > 1e-6:
            s = height_m / ext_z
            if abs(s - 1.0) > 0.02:
                for a in arms:
                    a.scale = tuple(v * s for v in a.scale)
                bpy.context.view_layer.update()
                log(f"character scaled by {s:.4f} to {height_m} m")
    return arms[0], new


# --------------------------------------------------------------------------- camera
def smooth_centers(points, window):
    xs = timing.moving_average([p.x for p in points], window)
    ys = timing.moving_average([p.y for p in points], window)
    return [Vector((x, y, 0)) for x, y in zip(xs, ys)]


# --------------------------------------------------------------------------- main render loop
def render_job(job):
    scene, chars = setup_scene(job)
    enable_addons()
    st, rcfg = job["style"], job["render"]
    char_cfg = job["character"]
    use_file = char_cfg.get("source") == "file" and char_cfg.get("path")
    is_vrm = bool(use_file) and str(char_cfg["path"]).lower().endswith(".vrm")
    vrm_bones, alpha_modes = {}, {}
    if is_vrm:
        try:
            doc = vrm.read_gltf_json(char_cfg["path"])
            vrm_bones = vrm.humanoid_bones(doc)
            alpha_modes = {m.get("name"): m.get("alphaMode", "OPAQUE") for m in doc.get("materials", [])}
            log(f"vrm humanoid table: {len(vrm_bones)} bones")
        except Exception as e:
            log(f"vrm metadata unreadable, using bone names: {e}")
    setup_outline(scene, st, chars, outer_only=is_vrm)
    cam, target = make_camera(scene)
    shadow = make_ground(scene, st)
    light = job.get("light_dir", [0.4, -0.6, 0.7])
    steps = st["shade_steps"]
    frames_dir = Path(job["frames_dir"])
    frames_dir.mkdir(parents=True, exist_ok=True)
    facing = float(char_cfg.get("facing_yaw_deg", 0.0))
    follow = job.get("camera", {}).get("follow", True)
    lo, hi = rcfg.get("start_frame"), rcfg.get("end_frame")
    fps = rcfg["fps"]

    mats = None
    tgt_arm = None
    if use_file:
        tgt_arm, new_objs = import_character(char_cfg["path"], chars, char_cfg.get("height_m"))
        convert_existing_materials(new_objs, steps, light, alpha_modes)
        tgt_arm_parents = {b.name: (b.parent.name if b.parent else None) for b in tgt_arm.data.bones}
    else:
        mats = {"body": toon_material("tms_body", st["body_color"], steps, light),
                "accent": toon_material("tms_accent", st["accent_color"], steps, light),
                "skin": toon_material("tms_skin", st["skin_color"], steps, light),
                "hair": toon_material("tms_hair", st.get("hair_color", "#6b3423"), steps, light),
                "eye": toon_material("tms_eye", "#1c1620", 1, light),
                "glint": toon_material("tms_glint", "#ffffff", 1, light),
                "cheek": toon_material("tms_cheek", "#f08a86", 1, light)}

    done = skipped = failed = 0
    for shot in job["timeline"]:
        n = shot["frames"]
        wanted = [i for i in range(n) if not ((lo is not None and shot["start_frame"] + i < lo) or
                                              (hi is not None and shot["start_frame"] + i > hi))]
        todo = [i for i in wanted if not (frames_dir / f"frame_{shot['start_frame'] + i:06d}.png").is_file()]
        skipped += len(wanted) - len(todo)
        if not todo:
            continue
        driver, src = None, None
        try:
            log(f"shot {shot['id']}: {len(todo)}/{n} frames ({shot['motion'][:50]})")
            src = import_bvh(shot["bvh"])
            normalize_scale(src, scene)
            fsrc = [timing.source_frame(i, fps, shot, job.get("fit", "loop")) for i in range(n)]
            if use_file:
                src_parents = {b.name: (b.parent.name if b.parent else None) for b in src.data.bones}
                if vrm_bones:      # the file says which bone is which: no name guessing
                    mapping, roles = bonemap.map_bones(src_parents, vrm.canonical_parents(vrm_bones))
                    mapping = {s: vrm_bones[t] for s, t in mapping.items() if vrm_bones[t] in tgt_arm_parents}
                    roles = {s: roles[s] for s in mapping}
                else:
                    mapping, roles = bonemap.map_bones(src_parents, tgt_arm_parents)
                mf = char_cfg.get("mapping_file")
                if mf and os.path.isfile(mf):
                    mapping = json.load(open(mf, "r", encoding="utf-8"))
                    roles = {s: roles.get(s, "") for s in mapping}
                log(f"retarget: mapped {len(mapping)} bones: "
                    + ", ".join(f"{s}->{t}" for s, t in list(mapping.items())[:30]))
                if len(mapping) < 8 or "hips" not in roles.values():
                    raise RuntimeError(f"too few bones mapped ({len(mapping)}); provide character.mapping_file")
                driver = Retargeter(src, tgt_arm, mapping, roles, scene)
                centers = driver.prepare(fsrc)
                ground = 0.0
            else:
                driver = Mannequin(src, scene, chars, mats)
                centers, zmin = [], 1e9
                for f in fsrc:
                    set_source_frame(scene, f)
                    pts = driver.all_points()
                    zmin = min(zmin, min(p.z for p in pts))
                    centers.append(driver.hips_world())
                ground = -zmin + 0.03
            centers = smooth_centers(centers, int(fps * 0.5)) if follow else [Vector((0, 0, 0))] * n
            for i in todo:
                g = shot["start_frame"] + i
                final = frames_dir / f"frame_{g:06d}.png"
                if use_file:
                    driver.pose(fsrc[i])
                    if i in (todo[0], todo[len(todo) // 2], todo[-1]):
                        log(f"retarget frame {i}: largest bone rotation delta {driver.last_max_angle:.1f} deg, "
                            f"hips target {fmt(centers[i])}")
                else:
                    set_source_frame(scene, fsrc[i])
                    driver.pose(ground)
                u = i / (n - 1) if n > 1 else 0.0
                pos, tpos = timing.camera_position(shot["camera"], u, centers[i].x, centers[i].y, facing)
                cam.location, target.location = Vector(pos), Vector(tpos)
                if shadow is not None:
                    shadow.location = (centers[i].x, centers[i].y, 0.0)
                tmp = frames_dir / f".partial_{g:06d}"
                scene.render.filepath = str(tmp)
                bpy.ops.render.render(write_still=True)
                produced = Path(str(tmp) + ".png")
                if produced.is_file() and produced.stat().st_size > 0:
                    os.replace(produced, final)
                    done += 1
                else:
                    raise RuntimeError(f"render produced no file for frame {g}")
        except Exception:
            failed += 1
            log(f"shot {shot['id']} failed:\n{traceback.format_exc()}")
        finally:
            try:
                if driver is not None and hasattr(driver, "cleanup"):
                    driver.cleanup()
                if src is not None:
                    data, act = src.data, (src.animation_data.action if src.animation_data else None)
                    bpy.data.objects.remove(src, do_unlink=True)
                    bpy.data.armatures.remove(data)
                    if act is not None:
                        bpy.data.actions.remove(act)
            except Exception as e:
                log(f"cleanup warning: {e}")
    log(f"done: rendered={done} skipped={skipped} failed_shots={failed}")
    return failed


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if "--job" not in argv:
        raise SystemExit("usage: render_scene.py --job job.json")
    job_path = argv[argv.index("--job") + 1]
    with open(job_path, "r", encoding="utf-8") as f:
        job = json.load(f)
    t0 = time.time()
    failed = render_job(job)
    log(f"finished in {time.time() - t0:.1f}s")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

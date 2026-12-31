"""Stage a story in Blender: build sets and props, cast rigged actors, move them and the camera.

    python blender/stage.py --job DIR/job.json [--shard 0 --shards 6]

Characters and furniture are KayKit packs by Kay Lousberg (CC0). Every frame depends only on
job.json, so shards can render on different machines and existing frames are skipped.
"""
import json
import math
import random
import re
import sys
from pathlib import Path

import bpy  # must come before bmesh/mathutils with the pip module
import bmesh
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_scene as rs  # noqa: E402  (add-on setup and colour helpers)

ROOT = Path(__file__).resolve().parent.parent
CHARACTERS = ROOT / "assets/adventurers/addons/kaykit_character_pack_adventures/Characters/gltf"
PROPS = ROOT / "assets/dungeon/addons/kaykit_dungeon_remastered/Assets/gltf"
MODELS = {"rogue": "Rogue", "rogue_hooded": "Rogue_Hooded", "barbarian": "Barbarian", "knight": "Knight", "mage": "Mage"}
HIDE = ("sword", "shield", "crossbow", "knife", "axe", "staff", "wand", "spellbook", "mug", "throwable",
        "quiver", "offhand", "arrow", "icosphere")
CLIPS = {"idle": ("Idle",), "walk": ("Walking_A", "Walking"), "run": ("Running_A", "Running"),
         "sneak": ("Walking_C", "Walking_B"), "climb": ("Walking_A",), "grab": ("PickUp", "Interact"),
         "give": ("Interact",), "wave": ("Cheer",), "cheer": ("Cheer",), "talk": ("Interact",), "think": ("Idle",),
         "fall": ("Death_A", "Death"), "lie": ("Lie_Idle", "Death_A_Pose"), "kick": ("Unarmed_Melee_Attack_Kick", "Kick"),
         "bow": ("PickUp", "Interact")}
LOOPING = ("idle", "walk", "run", "sneak", "climb", "wave", "cheer", "talk", "think", "lie", "kick")
SPEED = {"walk": 1.7, "run": 3.6, "sneak": 1.0, "climb": 1.4}
MOODS = {"day": ("#bfe0ff", 0.85, "#fff2dc", 3.0), "evening": ("#ffc08a", 0.75, "#ffb070", 2.6),
         "night": ("#27325c", 0.6, "#9db4ff", 1.3)}
FLOOR = {"far_left": (-6, -0.2, 0), "left": (-2.6, -0.3, 0), "center": (0, -0.4, 0), "right": (2.6, -0.3, 0),
         "far_right": (6, -0.2, 0), "front": (0, -1.8, 0), "back": (0, 1.2, 0)}
MARKS = {
    "road": dict(FLOOR, door=(4.5, 0.5, 0), stairs_bottom=(3, 0.5, 0), stairs_top=(3, 0.5, 0), roof=(3, 0.5, 0)),
    "house_outside": dict(FLOOR, door=(2.2, 0.7, 0), stairs_bottom=(-4.9, 2.0, 0), stairs_top=(-1.75, 2.0, 2.6),
                          roof=(0.4, 1.85, 2.68)),
    "house_inside": dict(FLOOR, far_left=(-3.7, -0.2, 0), far_right=(3.7, -0.2, 0), door=(-2.45, 2.4, 0),
                         stairs_bottom=(0.1, 2.35, 0), stairs_top=(3.1, 2.35, 2.4), roof=(3.75, 2.3, 2.4)),
    "palace": dict(FLOOR, back=(0, 2.4, 0.3), door=(-4, 1, 0), stairs_bottom=(0, 1.5, 0), stairs_top=(0, 2.4, 0.3),
                   roof=(0, 2.4, 0.3)),
}
STAIRS = {"house_outside": (-4.45, 0.3, 2.0, 0.26), "house_inside": (0.45, 0.28, 2.45, 0.24)}


# ------------------------------------------------------------------ building blocks
_materials = {}


def link(obj):
    bpy.context.scene.collection.objects.link(obj)
    return obj


def mat(colour, rough=0.9):
    if (colour, rough) not in _materials:
        m = bpy.data.materials.new(colour)
        m.use_nodes = True
        shader = m.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = rs.hex_rgba(colour)
        shader.inputs["Roughness"].default_value = rough
        _materials[(colour, rough)] = m
    return _materials[(colour, rough)]


def empty(name, loc=(0, 0, 0)):
    obj = link(bpy.data.objects.new(name, None))
    obj.location = loc
    return obj


def shape(kind, loc, size, colour, rot=(0, 0, 0), parent=None, rough=0.9):
    mesh = bpy.data.meshes.new(kind)
    bm = bmesh.new()
    if kind == "box":
        bmesh.ops.create_cube(bm, size=1.0)
    elif kind == "ball":
        bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=0.5)
    else:
        top = {"cone": 0.0, "tube": 0.5, "skirt": 0.24}[kind]
        bmesh.ops.create_cone(bm, cap_ends=kind != "skirt", segments=20, radius1=0.5, radius2=top, depth=1.0)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat(colour, rough))
    obj = link(bpy.data.objects.new(kind, mesh))
    obj.location, obj.scale, obj.rotation_euler = loc, size, rot
    if parent is not None:
        obj.parent = parent
    return obj


def bounds(objects):
    bpy.context.view_layer.update()
    points = [o.matrix_world @ Vector(c) for o in objects if o.type == "MESH" for c in o.bound_box]
    if not points:
        return Vector((0, 0, 0)), Vector((1, 1, 1))
    return (Vector([min(p[i] for p in points) for i in range(3)]),
            Vector([max(p[i] for p in points) for i in range(3)]))


def import_model(path):
    before, actions = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    holder = empty("holder")
    for o in new:
        if o.parent is None:
            o.parent = holder
    return holder, new, [a for a in bpy.data.actions if a not in actions]


def find_model(item):
    words = [w for w in re.split(r"[\s_\-]+", item.lower()) if len(w) > 2]
    best = None
    for path in sorted(PROPS.glob("*.gl*")):
        stem = path.name.lower().split(".")[0]
        score = sum(w in stem for w in words)
        if score and (best is None or (score, -len(stem)) > best[0]):
            best = ((score, -len(stem)), path)
    return best[1] if best else None


def furniture(item, loc, size, made):
    path = find_model(item)
    if path is None:
        return None
    holder, new, _ = import_model(path)
    low, high = bounds(new)
    factor = size / max(0.01, max(high - low))
    holder.scale = (factor, factor, factor)
    holder.location = loc
    made += [holder, *new]
    return holder


# ------------------------------------------------------------------ sets
def tree(x, y, s):
    shape("tube", (x, y, 0.6 * s), (0.35 * s, 0.35 * s, 1.2 * s), "#8a5a3b")
    shape("cone", (x, y, 1.9 * s), (1.7 * s, 1.7 * s, 1.9 * s), "#5f9a52")
    shape("cone", (x, y, 2.6 * s), (1.3 * s, 1.3 * s, 1.5 * s), "#6fae5c")


def nature(near, rng):
    for _ in range(22):
        tree(rng.uniform(-18, 18), rng.uniform(near, 17), rng.uniform(0.8, 1.5))
    for _ in range(20):
        x, y, s = rng.uniform(-10, 10), rng.uniform(near - 1.5, 9), rng.uniform(0.15, 0.55)
        shape("ball", (x, y, s * 0.2), (s, s * 0.8, s * 0.6), "#a89f92")
    for x in (-20, -7, 9, 22):
        shape("ball", (x, 32, -2), (18, 9, rng.uniform(8, 13)), "#a9bd6e")


def door(x, y):
    hinge = empty("hinge", (x, y, 0))
    shape("box", (0.55, 0, 0.93), (1.1, 0.08, 1.86), "#7a4a2a", parent=hinge)
    for z in (0.4, 1.45):
        shape("box", (0.55, -0.05, z), (1.05, 0.03, 0.09), "#4a2c18", parent=hinge)
    shape("ball", (0.92, -0.07, 0.95), (0.11, 0.09, 0.11), "#e8c15a", parent=hinge, rough=0.3)
    return hinge


def stairs(name, colour):
    x0, step, y, rise = STAIRS[name]
    for i in range(10):
        h = (i + 1) * rise
        shape("box", (x0 + i * step, y, h / 2), (step, 1.0, h), colour if i % 2 else "#c29a68")


def build(name, made):
    """Create the set; returns the door hinge if it has one."""
    rng = random.Random(7)
    if name == "road":
        shape("box", (0, 10, -0.1), (90, 60, 0.2), "#d8b878")
        shape("box", (0, -0.3, 0.001), (90, 2.6, 0.02), "#c49a62")
        nature(3.0, rng)
        return None
    if name == "house_outside":
        shape("box", (0, 10, -0.1), (90, 60, 0.2), "#d8b878")
        shape("box", (1.5, 2.9, 1.3), (5.8, 3.0, 2.6), "#ead3a8")
        shape("box", (1.5, 2.9, 2.61), (6.1, 3.3, 0.1), "#c9a877")
        shape("box", (1.5, 4.45, 2.85), (6.1, 0.2, 0.45), "#ead3a8")
        shape("box", (4.45, 2.9, 2.85), (0.2, 3.1, 0.45), "#ead3a8")
        shape("box", (2.2, 1.39, 0.95), (1.2, 0.06, 1.9), "#2b1d14")
        for x in (0.1, 3.7):
            shape("box", (x, 1.39, 1.55), (0.8, 0.05, 0.7), "#4b3a5e")
            shape("box", (x, 1.36, 1.15), (0.95, 0.1, 0.1), "#8a5a3b")
        stairs(name, "#d4b485")
        nature(6.5, rng)
        furniture("barrel", (4.9, 1.2, 0), 1.0, made)
        furniture("crate", (-0.6, 1.0, 0), 0.7, made)
        return door(1.65, 1.33)
    if name == "house_inside":
        shape("box", (0, 0.2, -0.1), (30, 20, 0.2), "#b98a5a")
        shape("box", (0, 3.2, 2.0), (9.4, 0.2, 4.0), "#e3c79c")
        for x in (-4.6, 4.6):
            shape("box", (x, 1.0, 2.0), (0.2, 4.4, 4.0), "#d6b88c")
        shape("box", (-2.45, 3.08, 0.95), (1.3, 0.06, 1.95), "#2b1d14")
        shape("box", (-0.6, 3.08, 2.4), (1.1, 0.06, 0.9), "#bfe0ff")
        shape("box", (-0.8, 0.0, 0.01), (3.2, 2.0, 0.02), "#a8433c")
        stairs(name, "#9a6b42")
        shape("box", (3.9, 2.45, 2.34), (1.3, 1.0, 0.12), "#9a6b42")
        furniture("table_medium", (-1.0, 2.5, 0), 1.3, made)
        furniture("chest_gold", (-3.8, 1.2, 0), 1.0, made)
        furniture("barrel_large", (4.0, 0.8, 0), 1.0, made)
        furniture("chair", (-3.8, -0.1, 0), 0.9, made)
        furniture("banner_red", (1.2, 3.02, 2.4), 1.2, made)
        return door(-3.0, 3.02)
    shape("box", (0, 2, -0.1), (30, 20, 0.2), "#d9d2c3")
    shape("box", (0, 0.5, 0.01), (2.0, 8.0, 0.02), "#9e2f36")
    shape("box", (0, 5.5, 3.0), (18, 0.3, 6.0), "#c9a45c")
    for x in (-5.5, -3.0, 3.0, 5.5):
        shape("tube", (x, 3.6, 2.0), (0.7, 0.7, 4.0), "#efe7d5")
        shape("box", (x, 3.6, 4.1), (1.0, 1.0, 0.25), "#c9a45c")
    shape("box", (0, 2.8, 0.15), (2.8, 1.8, 0.3), "#b08a4a")
    shape("box", (0, 3.3, 0.65), (1.1, 0.8, 0.7), "#8a2f3b")
    shape("box", (0, 3.65, 1.6), (1.1, 0.2, 1.8), "#8a2f3b")
    return None


# ------------------------------------------------------------------ props
def chicken(made):
    root = empty("chicken")
    white = "#fbf6ea"
    shape("ball", (0, 0, 0), (0.36, 0.46, 0.34), white, parent=root)
    shape("ball", (0, -0.23, 0.2), (0.2, 0.2, 0.22), white, parent=root)
    shape("box", (0, -0.23, 0.34), (0.04, 0.11, 0.09), "#d33b2f", parent=root)
    shape("cone", (0, -0.37, 0.2), (0.08, 0.08, 0.13), "#f0a020", rot=(math.pi / 2, 0, 0), parent=root)
    shape("cone", (0, 0.27, 0.09), (0.22, 0.12, 0.28), "#e3d8bd", rot=(-math.pi / 3, 0, 0), parent=root)
    for x in (-0.08, 0.08):
        shape("tube", (x, 0, -0.21), (0.035, 0.035, 0.15), "#f0a020", parent=root)
        shape("ball", (x, -0.31, 0.24), (0.035, 0.035, 0.035), "#141014", parent=root)
    made += [root, *root.children]
    return root


def loot(made):
    root = empty("loot")
    shape("ball", (0, 0, 0), (0.55, 0.55, 0.5), "#9c6b3f", parent=root)
    shape("cone", (0, 0, 0.3), (0.26, 0.26, 0.2), "#9c6b3f", rot=(math.pi, 0, 0), parent=root)
    for i in range(7):
        a = i * 0.9
        shape("tube", (0.14 * math.cos(a), 0.14 * math.sin(a), 0.37 + 0.02 * (i % 3)), (0.16, 0.16, 0.035),
              "#f2c53d", parent=root, rough=0.25)
    shape("ball", (0.1, -0.1, 0.45), (0.12, 0.12, 0.12), "#3aa7e0", parent=root, rough=0.15)
    made += [root, *root.children]
    return root


def soap(set_name, made):
    if set_name not in STAIRS:
        return
    x0, step, y, rise = STAIRS[set_name]
    rng = random.Random(11)
    for i in range(10):
        top = (i + 1) * rise
        made.append(shape("ball", (x0 + i * step, y - 0.25, top), (step * 0.9, 0.5, 0.05), "#cdf3fb", rough=0.05))
        for _ in range(3):
            s = rng.uniform(0.05, 0.11)
            made.append(shape("ball", (x0 + i * step + rng.uniform(-0.1, 0.1), y - rng.uniform(0.1, 0.5), top + s / 2),
                              (s, s, s), "#eefcff", rough=0.02))


# ------------------------------------------------------------------ actors
def curves(action):
    found = [fc for layer in getattr(action, "layers", []) for strip in layer.strips
             for bag in strip.channelbags for fc in bag.fcurves]
    return found or list(action.fcurves)


def pick(clips, wanted):
    names = {n: n.split(".")[0].lower() for n in clips}
    for test in (str.__eq__, lambda base, w: w in base):
        for w in wanted:
            for n, base in names.items():
                if test(base, w.lower()):
                    return n
    return next((n for n, base in names.items() if base.startswith("idle")), None)


class Actor:
    def __init__(self, look, fps, height=1.7):
        self.holder, objects, actions = import_model(CHARACTERS / f"{MODELS[look]}.glb")
        self.arm = next(o for o in objects if o.type == "ARMATURE")
        self.arm.animation_data_clear()
        meshes = [o for o in objects if o.type == "MESH"]
        self.visible = [o for o in meshes if not any(word in o.name.lower() for word in HIDE)]
        for o in meshes:
            o.hide_render = o not in self.visible
        low, high = bounds(self.visible)
        factor = height / max(0.1, high.z - low.z)
        self.holder.scale = (factor, factor, factor)
        heads = [o for o in self.visible if "head" in o.name.lower()]
        if heads:
            a, b = bounds(heads)
            self.head = max(0.2, min(0.5, (b.x - a.x) / 2))
        else:
            self.head = 0.33
        self.fps, self.outfits, self.chosen = fps, {}, {}
        self.clips = {}
        for action in actions:
            keys = []
            for fc in curves(action):
                match = re.match(r'pose\.bones\["(.+)"\]\.(\w+)$', fc.data_path)
                if match and match.group(1) in self.arm.pose.bones:
                    keys.append((self.arm.pose.bones[match.group(1)], match.group(2), fc.array_index, fc))
            self.clips[action.name] = (action.frame_range[0], action.frame_range[1], keys)

    def pose(self, do, seconds):
        for pb in self.arm.pose.bones:
            pb.matrix_basis = Matrix.Identity(4)
        if do not in self.chosen:
            self.chosen[do] = pick(self.clips, CLIPS.get(do, ("Idle",)))
        if self.chosen[do] is None:
            return
        start, end, keys = self.clips[self.chosen[do]]
        length = max(0.001, end - start)
        frame = max(0.0, seconds) * self.fps
        frame = start + (frame % length if do in LOOPING else min(frame, length))
        for pb, prop, index, fc in keys:
            getattr(pb, prop)[index] = fc.evaluate(frame)

    def place(self, position, heading):
        self.holder.location = position
        self.holder.rotation_euler = (0, 0, heading)

    def joint(self, *names):
        bpy.context.view_layer.update()
        for name in names:
            for pb in self.arm.pose.bones:
                if name in pb.name.lower():
                    return self.arm.matrix_world @ pb.head
        return self.holder.location.copy()

    def show(self, visible):
        for o in self.visible:
            o.hide_render = not visible
        if not visible:
            for parts in self.outfits.values():
                for obj, _, _ in parts:
                    obj.hide_render = True

    def outfit(self, kind):
        r = self.head
        if kind == "girl":
            return [(shape("skirt", (0, 0, 0), (0.85, 0.75, 0.62), "#c8506a"), "hips", Vector((0, 0, -0.14))),
                    (shape("ball", (0, 0, 0), (2.3 * r, 2.3 * r, 2.0 * r), "#d8607a"), "head",
                     Vector((0, 0.42 * r, 1.12 * r))),
                    (shape("tube", (0, 0, 0), (0.6 * r, 0.6 * r, 1.7 * r), "#3a2418"), "head",
                     Vector((0, 1.25 * r, 0.1 * r)))]
        if kind == "turban":
            return [(shape("ball", (0, 0, 0), (2.2 * r, 2.2 * r, 1.05 * r), "#f4f0e6"), "head", Vector((0, 0, 1.95 * r))),
                    (shape("ball", (0, 0, 0), (0.35 * r, 0.3 * r, 0.45 * r), "#d33b4f", rough=0.15), "head",
                     Vector((0, -1.08 * r, 1.95 * r)))]
        parts = [(shape("tube", (0, 0, 0), (1.5 * r, 1.5 * r, 0.35 * r), "#f2c53d", rough=0.25), "head",
                  Vector((0, 0, 2.1 * r)))]
        for i in range(5):
            a = i * math.tau / 5
            parts.append((shape("cone", (0, 0, 0), (0.3 * r, 0.3 * r, 0.5 * r), "#f2c53d", rough=0.25), "head",
                          Vector((0.6 * r * math.cos(a), 0.6 * r * math.sin(a), 2.45 * r))))
        return parts

    def dress(self, kind):
        if kind != "none" and kind not in self.outfits:
            self.outfits[kind] = self.outfit(kind)
        turn = self.holder.rotation_euler.z
        for name, parts in self.outfits.items():
            for obj, joint, offset in parts:
                obj.hide_render = name != kind
                if name == kind:
                    obj.location = self.joint(joint) + Matrix.Rotation(turn, 3, "Z") @ offset
                    obj.rotation_euler = (0, 0, turn)


# ------------------------------------------------------------------ movement
def heading(direction):
    return math.atan2(direction.x, -direction.y)


def route(marks, a, b):
    start, end = Vector(marks[a]), Vector(marks[b])
    if abs(start.z - end.z) < 0.5:
        return [start, end]
    low, high = Vector(marks["stairs_bottom"]), Vector(marks["stairs_top"])
    return [start, low, high, end] if end.z > start.z else [start, high, low, end]


def along(points, u):
    parts = [(points[i], points[i + 1]) for i in range(len(points) - 1) if (points[i + 1] - points[i]).length > 0.01]
    if not parts:
        return points[-1].copy(), None
    left = u * sum((b - a).length for a, b in parts)
    for a, b in parts:
        length = (b - a).length
        if left <= length:
            return a.lerp(b, left / length), b - a
        left -= length
    return parts[-1][1].copy(), parts[-1][1] - parts[-1][0]


def states(marks, beat, local):
    """{actor id: (position, heading, clip, clip seconds)} at `local` seconds into a beat."""
    duration = beat["end"] - beat["start"]
    result, taken, fallers = {}, {}, 0
    for actor in beat["actors"]:
        n = taken.get(actor["to"], 0)
        taken[actor["to"]] = n + 1
        spread = Vector((((n + 1) // 2) * (0.95 if n % 2 else -0.95), 0, 0))
        points = [p + spread for p in route(marks, actor["at"], actor["to"])]
        do = actor["do"]
        if do == "fall":
            delay = 0.35 * fallers
            end = points[-1] - spread
            if actor["at"].startswith("stairs"):      # slip halfway up and land in a heap at the bottom
                low, high = Vector(marks["stairs_bottom"]), Vector(marks["stairs_top"])
                begin, end, face = low.lerp(high, 0.6), low.copy(), heading(high - low)
            else:
                begin, face = points[0], 0.0
            end += Vector((-0.3 * fallers, -0.12 * fallers, 0.3 * fallers))
            fallers += 1
            u = min(1.0, max(0.0, (local - delay - 0.2) / 0.7))
            clip = ("fall", local - delay) if local > delay else ("climb", local)
            result[actor["id"]] = (begin.lerp(end, u), face, *clip)
            continue
        length = sum((points[i + 1] - points[i]).length for i in range(len(points) - 1))
        gait = do if do in SPEED else "walk"
        travel = min(length / SPEED[gait], duration * 0.85)
        if length > 0.05 and local < travel:
            position, direction = along(points, local / travel)
            result[actor["id"]] = (position, heading(direction), gait, local)
            continue
        clip = do if do not in ("walk", "run", "sneak", "climb") else "idle"
        result[actor["id"]] = (points[-1], None, clip, local - (travel if length > 0.05 else 0))
    for actor in beat["actors"]:          # people who stand still look at each other and at us
        position, face, clip, seconds = result[actor["id"]]
        if face is None:
            others = [v[0] for k, v in result.items() if k != actor["id"]]
            look = Vector((0, -0.7, 0))
            if others:
                toward = sum(others, Vector()) / len(others) - position
                toward.z = 0
                if toward.length > 0.4:
                    look += toward.normalized()
            if clip == "kick" and actor["to"] == "door":
                look = Vector((0, 1, 0))
            result[actor["id"]] = (position, heading(look), clip, seconds)
    return result


def holder_of(marks, beat, item, local):
    """Who holds an item now: it changes hands at the moment the two people are closest."""
    old, new = item.get("from", ""), item["with"]
    ids = {a["id"] for a in beat["actors"]}
    if not old or old == new or old not in ids or new not in ids:
        return new
    duration = beat["end"] - beat["start"]

    def gap(k):
        s = states(marks, beat, duration * k / 24)
        return (s[old][0] - s[new][0]).length

    return old if local < duration * min(range(25), key=gap) / 24 else new


def frame_camera(cam, kind, u, focus, everyone):
    centre = sum(everyone, Vector()) / len(everyone) if everyone else Vector()
    u = u * u * (3 - 2 * u)
    if kind == "wide":
        target = Vector((centre.x * 0.7, centre.y * 0.5 + 0.5, centre.z * 0.6 + 1.1))
        position = target + Vector((0.9 - 1.8 * u, -10.5 + 1.4 * u, 3.0))
    elif kind == "close":
        target = focus + Vector((0, 0, 1.3))
        position = target + Vector((0.7 - 0.4 * u, -3.4 + 0.6 * u, 0.2))
    elif kind == "follow":
        target = focus + Vector((0, 0, 1.0))
        position = target + Vector((-1.8 + 3.6 * u, -6.2, 1.5))
    elif kind == "orbit":
        target = focus + Vector((0, 0, 1.0))
        position = target + Matrix.Rotation(math.radians(-35 + 70 * u), 3, "Z") @ Vector((0, -6.0, 1.7))
    elif kind == "low":
        target = focus + Vector((0, 0, 1.3))
        position = Vector((target.x + 1.4 - 1.2 * u, target.y - 5.4 + 0.5 * u, 0.45))
    elif kind == "high":
        target = focus + Vector((0, 0, 0.6))
        position = target + Vector((0.8 - 0.5 * u, -6.4 + u, 4.6))
    else:
        target = focus + Vector((0, 0, 1.0))
        position = target + Vector((0.5 - 0.4 * u, -5.6 + 0.8 * u, 1.1))
    cam.location = position
    cam.rotation_euler = (target - position).to_track_quat("-Z", "Y").to_euler()


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]

    def arg(flag, default=None):
        return argv[argv.index(flag) + 1] if flag in argv else default

    job_path = Path(arg("--job")).resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    shard, shards = int(arg("--shard", 0)), int(arg("--shards", 1))
    frames, fps = job_path.parent / "frames", job["fps"]
    frames.mkdir(exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rs.enable_addons()
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 12
    scene.cycles.max_bounces = 3
    try:
        scene.cycles.use_denoising = True
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception as e:  # noqa: BLE001
        print(f"[stage] no denoiser: {e}")
        scene.cycles.samples = 32
    scene.render.resolution_x, scene.render.resolution_y = job["width"], job["height"]
    scene.render.fps = fps
    scene.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("sky")
    world.use_nodes = True
    scene.world = world
    sky = world.node_tree.nodes.get("Background")
    sun = link(bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")))
    sun.rotation_euler = (math.radians(48), 0, math.radians(28))
    cam = link(bpy.data.objects.new("cam", bpy.data.cameras.new("cam")))
    cam.data.lens = 35
    scene.camera = cam

    actors = {c["id"]: Actor(c["look"], fps) for c in job["cast"]}
    hero = job["cast"][0]
    doll = Actor(hero["look"], fps) if any(p["item"] == "straw_doll" for b in job["beats"] for p in b["props"]) else None
    if doll:
        for o in doll.visible:
            o.data.materials.clear()
            o.data.materials.append(mat("#d9b45a"))
        doll.show(False)
    print("[stage] clips:", ", ".join(sorted(next(iter(actors.values())).clips))[:900], flush=True)

    current, made, props = None, [], {}
    for i in range(job["frames"]):
        final = frames / f"frame_{i:05d}.png"
        if i % shards != shard or final.is_file():
            continue
        t = i / fps
        beat = next((b for b in job["beats"] if b["start"] <= t < b["end"]), job["beats"][-1])
        local, duration = t - beat["start"], beat["end"] - beat["start"]
        place = job["scenes"][beat["scene"]]
        marks = MARKS[place["set"]]
        if beat["scene"] != current:
            for obj in made:
                try:
                    bpy.data.objects.remove(obj, do_unlink=True)
                except ReferenceError:
                    pass
            made, props, current = [], {}, beat["scene"]
            before = set(bpy.data.objects)
            hinge = build(place["set"], made)
            made = [o for o in bpy.data.objects if o not in before]
            sky_colour, strength, sun_colour, energy = MOODS[place["mood"]]
            sky.inputs[0].default_value = rs.hex_rgba(sky_colour)
            sky.inputs[1].default_value = strength
            sun.data.color = rs.hex_rgba(sun_colour)[:3]
            sun.data.energy = energy

        now = states(marks, beat, local)
        for cid, actor in actors.items():
            actor.show(cid in now)
        for info in beat["actors"]:
            actor = actors[info["id"]]
            position, face, clip, seconds = now[info["id"]]
            actor.place(position, face)
            actor.pose(clip, seconds)
            actor.dress(info["costume"])

        wanted = {p["item"]: p for p in beat["props"]}
        for name, objects in props.items():
            if name not in wanted:
                for o in objects:
                    o.hide_render = True
        if doll:
            doll.show("straw_doll" in wanted)
        extra = []
        for name, item in wanted.items():
            if name == "straw_doll" and doll:
                spot = Vector(marks[item["at"] or "roof"])
                doll.place(spot, 0.0)
                doll.pose("idle", 0.0)
                costume = next((a["costume"] for b in job["beats"] if b["start"] <= beat["start"]
                                for a in reversed(b["actors"]) if a["id"] == hero["id"] and a["costume"] != "none"),
                               "none")
                doll.dress(costume)
                extra.append(spot)
                continue
            if name not in props:
                start = set(bpy.data.objects)
                if name == "soap":
                    soap(place["set"], made)
                elif name == "chicken":
                    chicken(made)
                elif name == "loot":
                    loot(made)
                elif furniture(name, (0, 0, 0), 0.6, made) is None:
                    made.append(shape("box", (0, 0, 0.2), (0.4, 0.4, 0.4), "#a4763f"))
                created = [o for o in bpy.data.objects if o not in start]
                made += [o for o in created if o not in made]
                props[name] = created
            who = holder_of(marks, beat, item, local)
            for o in props[name]:
                o.hide_render = bool(who) and who not in now
            roots = [o for o in props[name] if o.parent is None]
            if name == "soap" or not roots:
                continue
            if who in now:
                hand = actors[who].joint("handslot.r", "handslot_r", "hand.r", "hand_r")
                roots[0].location = hand + Vector((0, -0.14, 0.05))
            else:
                roots[0].location = Vector(marks[item["at"] or "center"]) + Vector((0.8, -0.3, 0.2))

        if hinge is not None:
            old, new = beat["door"]
            kicked = any(a["do"] == "kick" for a in beat["actors"])
            swing = min(1.0, max(0.0, (local - (duration * 0.45 if kicked else 0.2)) / 0.3))

            def pose_of(state):
                if state == "broken" and place["set"] == "house_inside":
                    return Vector((math.radians(88), 0, 0))
                return Vector((0, 0, math.radians({"closed": 0, "open": 100, "broken": 125}[state])))

            hinge.rotation_euler = tuple(pose_of(old).lerp(pose_of(new), swing))

        everyone = [v[0] for v in now.values()] + extra
        if beat["focus"] in now:
            focus = now[beat["focus"]][0]
        elif beat["focus"] == "straw_doll" and extra:
            focus = extra[0]
        else:
            focus = everyone[0] if everyone else Vector()
        frame_camera(cam, beat["shot"], local / duration, focus, everyone)
        scene.render.filepath = str(final)
        bpy.ops.render.render(write_still=True)
    print(f"[stage] shard {shard}/{shards} done", flush=True)


if __name__ == "__main__":
    main()

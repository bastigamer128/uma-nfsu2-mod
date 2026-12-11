"""Blender: "cute" cut-in portrait of an Uma for the FINAL SPURT ultimate (2026-12-08).

Run: blender -b -P portrait_pose.py  with UMA_BAKE_CONFIG = config json, UMA_PORTRAIT_OUT = png path.
Optional UMA_PORTRAIT_WIDE=1: also <out>_wide.png (whole upper body, to check the pose).

Pose (Cygames rig, rest axes +X her left, -Y forward, +Z up, T-pose palms down, as bake_cygames.py):
head tilted toward her right shoulder and turned a little, body leaning the other way, right hand
making a V sign next to her right eye (palm to the camera), left eye winked (eyelid bones), smile
(mouth bones, when the rig has them). Flat-lit texture colour (Workbench) like portrait.py.
Config keys: model, bake_params {drop_materials, apply_pose, world_axes}, cutin {zoom, up, side, yaw,
tilt, wink}.
"""
import json
import math
import os
import re

import bpy
from mathutils import Matrix, Vector

CFG = json.load(open(os.environ["UMA_BAKE_CONFIG"], encoding="utf-8"))
NFS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ["UMA_PORTRAIT_OUT"]
BP = CFG.get("bake_params", {})
C = dict({"zoom": 0.78, "up": 0.0, "side": -0.035, "yaw": -12.0, "tilt": 13.0, "wink": 1.0},
         **CFG.get("cutin", {}), **json.loads(os.environ.get("UMA_CUTIN", "{}")))

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.join(NFS, CFG["model"]))
for o in bpy.data.objects:
    if o.animation_data:
        o.animation_data_clear()
arm = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]
for o in list(bpy.data.objects):
    if o.type == 'MESH' and ('icosphere' in o.name.lower() or len(o.data.vertices) < 10
                             or len(o.data.materials) == 0):
        bpy.data.objects.remove(o, do_unlink=True)

if BP.get("apply_pose"):          # same as bake_cygames.py: the imported pose becomes the rest pose
    for o in [o for o in bpy.data.objects if o.type == 'MESH']:
        mods = [m for m in o.modifiers if m.type == 'ARMATURE']
        if not mods:
            continue
        bpy.context.view_layer.objects.active = o
        for m in mods:
            bpy.ops.object.modifier_apply(modifier=m.name)
        nm = o.modifiers.new("Armature", 'ARMATURE')
        nm.object = arm
        o.modifiers.move(len(o.modifiers) - 1, 0)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='POSE')
    bpy.ops.pose.select_all(action='SELECT')
    bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode='OBJECT')

drop = [m.lower() for m in BP.get("drop_materials", [])]
for o in list(bpy.data.objects):
    if o.type == 'MESH' and o.data.materials and o.data.materials[0] \
            and o.data.materials[0].name.lower() in drop:
        bpy.data.objects.remove(o, do_unlink=True)

# rest axes of the armature in world, only where the bake uses it (Gold Ship/Teio: Y-up in cm)
ARM_ROT = arm.matrix_world.to_quaternion().to_matrix() if BP.get("world_axes") else None

# Mixamo (Haru) names for the Cygames bones used here
MIXAMO = {"Waist": "Spine", "Spine": "Spine1", "Chest": "Spine2", "Neck": "Neck", "Head": "Head"}
for sd, nm in (("R", "Right"), ("L", "Left")):
    MIXAMO.update({f"Shoulder_{sd}": nm + "Shoulder", f"Arm_{sd}": nm + "Arm", f"Elbow_{sd}": nm + "ForeArm",
                   f"Wrist_{sd}": nm + "Hand"})
    for f in ("Index", "Middle", "Ring", "Pinky", "Thumb"):
        for k in (1, 2, 3):
            MIXAMO[f"{f}_0{k}_{sd}"] = f"{nm}Hand{f}{k}"


def bone(base):
    rx = re.compile(re.escape(base) + r"_\d+$")
    for b in arm.data.bones:
        if rx.match(b.name):
            return b.name
    mx = MIXAMO.get(base)            # Haru: "Head_06", "RightHandIndex1_xx", maybe "mixamorig:" first
    if mx:
        rm = re.compile(r"^(?:mixamorig:)?" + re.escape(mx) + r"(?:_\d+)?$")
        for b in arm.data.bones:
            if rm.match(b.name):
                return b.name
    return None


def RX(d): return Matrix.Rotation(math.radians(d), 3, 'X')
def RY(d): return Matrix.Rotation(math.radians(d), 3, 'Y')
def RZ(d): return Matrix.Rotation(math.radians(d), 3, 'Z')


def set_rest_rot(base, R):
    name = bone(base)
    if not name:
        print("[cutin] no bone", base)
        return
    pb = arm.pose.bones[name]
    Bl = pb.bone.matrix_local.to_3x3()
    if ARM_ROT is not None:
        R = ARM_ROT.inverted() @ R @ ARM_ROT
    pb.rotation_mode = 'QUATERNION'
    pb.rotation_quaternion = (Bl.inverted() @ R @ Bl).to_quaternion()


def move_rest(base, d):
    """Translate a bone by d (armature rest axes, model units)."""
    name = bone(base)
    if not name:
        return
    pb = arm.pose.bones[name]
    Bl = pb.bone.matrix_local.to_3x3()
    v = Vector(d)
    if ARM_ROT is not None:
        v = ARM_ROT.inverted() @ v
    pb.location = Bl.inverted() @ v


bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='POSE')

T = C["tilt"]
# body: lean to her left, head tilted to her right and slightly toward the camera
set_rest_rot("Waist", RY(-3.0))
set_rest_rot("Spine", RY(-3.0) @ RZ(-4.0))
set_rest_rot("Chest", RY(-2.0))
set_rest_rot("Neck", RY(T * 0.45) @ RX(4.0))
set_rest_rot("Head", RY(T * 0.55) @ RX(3.0) @ RZ(-5.0))

# right arm: V sign beside the right eye (wave_arm's twist: palm forward, elbow bends upward);
# "arm": "down" (Agnes: her long lab coat sleeve hides the hand and covers the face) = both arms down
s, sgn = "R", -1.0
A = C.get("arm", [-50.0, 55.0, 135.0, 0.0, -90.0])   # raise, forward, elbow bend, wrist bend, wrist twist
if A == "down":
    set_rest_rot("Arm_R", RZ(-12.0) @ RY(-70.0))
    set_rest_rot("Elbow_R", RZ(-20.0))
else:
  set_rest_rot("Shoulder_R", RY(-sgn * 8.0))
  set_rest_rot("Arm_R", RZ(-sgn * A[1]) @ RY(-sgn * A[0]) @ RX(-90.0))
  set_rest_rot("Elbow_R", RZ(-sgn * A[2]))
  set_rest_rot("Wrist_R", RZ(-sgn * A[3]) @ RX(A[4]))
  CURL = (55.0, 75.0, 55.0)
  for f, spread in (("Index", 9.0), ("Middle", -7.0)):       # straight, spread into a V
      set_rest_rot(f"{f}_01_{s}", RZ(spread))
      for k in (2, 3):
          set_rest_rot(f"{f}_0{k}_{s}", RY(sgn * 4.0))
  for f, sc in (("Ring", 1.1), ("Pinky", 1.2)):
      for k, c in enumerate(CURL):
          set_rest_rot(f"{f}_0{k + 1}_{s}", RY(sgn * c * sc))
  for k, c in enumerate((30.0, 35.0, 30.0)):
      set_rest_rot(f"Thumb_0{k + 1}_{s}", RX(c) @ RZ(sgn * c * 0.9))
# left arm down along the body, hand relaxed
set_rest_rot("Arm_L", RZ(-12.0) @ RY(70.0))
set_rest_rot("Elbow_L", RZ(20.0))

# wink: the rig cannot close an eye (the sclera and iris are face/eye texture the lids do not cover),
# so the wink is painted on the render by cutin_post.py; "wink_bones": 1 tries the lid bones anyway
w = C["wink"]
if w > 0 and C.get("wink_bones"):
    lids = [b.name for b in arm.data.bones
            if re.match(r"(Eye_up_\d+|Eye_double_\d+|Eyelashes)_L_\d+$", b.name)]
    low = [arm.data.bones[b] for b in arm.data.bones.keys() if re.match(r"Eye_bottom_\d+_L_\d+$", b)]
    if lids and low:
        zl = sum(b.head_local.z for b in low) / len(low)
        zu = sum(arm.data.bones[n].head_local.z for n in lids if "Eye_up" in n) / \
            max(1, sum(1 for n in lids if "Eye_up" in n))
        for n in lids:
            b = arm.data.bones[n]
            dz = (zl - b.head_local.z) * w * C.get("wink_k", 0.85)
            pb = arm.pose.bones[n]
            pb.location = b.matrix_local.to_3x3().inverted() @ Vector((0, 0, dz))
        for b in low:                     # lower lid up a little: a happy, squinted wink
            arm.pose.bones[b.name].location = b.matrix_local.to_3x3().inverted() @ \
                Vector((0, 0, (zu - zl) * 0.18 * w))
        print(f"[cutin] wink: {len(lids)} lid bones, upper {zu:.4f} -> lower {zl:.4f}")
    else:
        print("[cutin] wink: no eyelid bones")

# smile: mouth corners up and out
SM = C.get("smile", 1.0)
for side, sx in (("L", 1.0), ("R", -1.0)):
    for nm, up, out in (("Mouth_middle", 0.06, 0.02), ("Mouth_up_02", 0.03, 0.0), ("Mouth_bottom_03", 0.03, 0.0)):
        n = bone(f"{nm}_{side}")
        if n:
            b = arm.data.bones[n]
            arm.pose.bones[n].location = b.matrix_local.to_3x3().inverted() @ Vector((sx * out * SM, 0, up * SM))

bpy.ops.object.mode_set(mode='OBJECT')
bpy.context.view_layer.update()

import bmesh
for o in [o for o in bpy.data.objects if o.type == 'MESH']:
    gi = {g.index: g.name for g in o.vertex_groups}
    inner = set()
    for v in o.data.vertices:
        if v.groups:
            g = max(v.groups, key=lambda g: g.weight)
            if re.match(r"(Tooth|Tongue)", gi.get(g.group, "")) and g.weight > 0.5:
                inner.add(v.index)
    if inner:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        kill = [f for f in bm.faces if all(v.index in inner for v in f.verts)]
        bmesh.ops.delete(bm, geom=kill, context='FACES')
        bm.to_mesh(o.data)
        bm.free()
        print(f"[cutin] {len(kill)} teeth/tongue faces of {o.name} hidden")

dg = bpy.context.evaluated_depsgraph_get()
pts = []
for o in bpy.data.objects:
    if o.type != 'MESH':
        continue
    e = o.evaluated_get(dg)
    m = e.to_mesh()
    pts += [o.matrix_world @ v.co for v in m.vertices]
    e.to_mesh_clear()
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
H = hi.z - lo.z
hb = arm.pose.bones[bone("Head")]
head = arm.matrix_world @ hb.head
H = (head.z - lo.z) * 1.13     # head-based: props sticking up (Opera, Suzuka) must not shrink her
# Opera/Suzuka: faces of the face mesh far above the head (unused parts in a bad rest place) go
ztop = head.z + 0.35 * (head.z - lo.z)
for o in [o for o in bpy.data.objects if o.type == 'MESH']:
    e = o.evaluated_get(dg)
    m = e.to_mesh()
    wz = [(o.matrix_world @ v.co).z for v in m.vertices]
    e.to_mesh_clear()
    if wz and max(wz) > ztop and len(wz) == len(o.data.vertices):
        bm = bmesh.new()
        bm.from_mesh(o.data)
        kill = [f for f in bm.faces if all(wz[v.index] > ztop for v in f.verts)]
        bmesh.ops.delete(bm, geom=kill, context='FACES')
        bm.to_mesh(o.data)
        bm.free()
        print(f"[cutin] {len(kill)} faces of {o.name} far above the head removed")

scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'FLAT'
scene.display.shading.color_type = 'TEXTURE'
scene.display.render_aa = '16'
scene.render.film_transparent = True
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
scene.view_settings.view_transform = 'Standard'

cam_data = bpy.data.cameras.new("cam")
cam_data.type = 'ORTHO'
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam_data.clip_end = H * 10


def shoot(out, w, h, scale, up, side, yaw_deg):
    scene.render.resolution_x, scene.render.resolution_y = w, h
    cam_data.ortho_scale = scale
    yaw = math.radians(yaw_deg)
    d = Vector((math.sin(yaw), -math.cos(yaw), 0))
    sd = Vector((-d.y, d.x, 0))
    target = head + Vector((0, 0, H * up)) + sd * H * side
    cam.location = target + d * H * 2.0
    cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print(f"[cutin] wrote {out}")


shoot(OUT, 1024, 512, H * 0.33 / C["zoom"], C["up"], C["side"], C["yaw"])
# for the painted wink (cutin_post.py): the same shot without hair (what is in front of the eye), and
# the box of her left eye (image right) in pixels, from the eye mesh projected into the camera
from bpy_extras.object_utils import world_to_camera_view
bpy.context.view_layer.update()
info = {"size": [1024, 512]}
eye_px = []
for o in [o for o in bpy.data.objects if o.type == 'MESH']:
    mn = (o.data.materials[0].name.lower() if o.data.materials and o.data.materials[0] else "")
    if "_eye" in mn:
        e = o.evaluated_get(dg)
        m = e.to_mesh()
        for v in m.vertices:
            c = world_to_camera_view(scene, cam, o.matrix_world @ v.co)
            eye_px.append((c.x * 1024, (1 - c.y) * 512))
        e.to_mesh_clear()
hc = world_to_camera_view(scene, cam, head)
mid = hc.x * 1024
right = [p for p in eye_px if p[0] > mid]
if right:
    info["eye"] = [min(p[0] for p in right), min(p[1] for p in right), max(p[0] for p in right), max(p[1] for p in right)]
# the mouth: face vertices led by mouth/teeth/tongue bones (Cygames topology). Several models show
# their mouth's inside parts through the lips in Blender; cutin_post.py paints a small smile there.
mouth_px = []
for o in [o for o in bpy.data.objects if o.type == 'MESH']:
    mn = (o.data.materials[0].name.lower() if o.data.materials and o.data.materials[0] else "")
    if "face" not in mn:
        continue
    gi = {g.index: g.name for g in o.vertex_groups}
    e = o.evaluated_get(dg)
    m = e.to_mesh()
    if len(m.vertices) == len(o.data.vertices):
        for v, v0 in zip(m.vertices, o.data.vertices):
            if not v0.groups:
                continue
            g = max(v0.groups, key=lambda g: g.weight)
            if re.match(r"(Mouth|Tooth|Tongue)", gi.get(g.group, "")) and g.weight > 0.3:
                c = world_to_camera_view(scene, cam, o.matrix_world @ v.co)
                mouth_px.append((c.x * 1024, (1 - c.y) * 512))
    e.to_mesh_clear()
# only points near the face: below the eye box and not far to the side (some face meshes carry
# stray vertices far above the head, see "tall mesh")
if "eye" in info:
    ex0, ey0, ex1, ey1 = info["eye"]
    ew, eh = ex1 - ex0, ey1 - ey0
    mouth_px = [p for p in mouth_px if ey1 < p[1] < ey1 + 5 * eh and ex0 - 6 * ew < p[0] < ex1 + 2 * ew]
if len(mouth_px) > 8:
    xs = sorted(p[0] for p in mouth_px); ys = sorted(p[1] for p in mouth_px)
    q = lambda a, f: a[int(f * (len(a) - 1))]
    info["mouth"] = [q(xs, 0.05), q(ys, 0.05), q(xs, 0.95), q(ys, 0.95)]
    print("[cutin] mouth box", info["mouth"])
hair = [o for o in bpy.data.objects if o.type == 'MESH' and o.data.materials and o.data.materials[0]
        and "hair" in o.data.materials[0].name.lower()]
for o in hair:
    o.hide_render = True
shoot(OUT.replace(".png", "_nohair.png"), 1024, 512, H * 0.33 / C["zoom"], C["up"], C["side"], C["yaw"])
for o in hair:
    o.hide_render = False
json.dump(info, open(OUT.replace(".png", ".json"), "w"))
print("[cutin] eye box", info.get("eye"))
if os.environ.get("UMA_PORTRAIT_WIDE") == "1":
    shoot(OUT.replace(".png", "_wide.png"), 512, 512, H * 0.62, -0.18, 0.0, C["yaw"])
    shoot(OUT.replace(".png", "_face.png"), 512, 512, H * 0.09, 0.0, 0.0, C["yaw"])
    head = arm.matrix_world @ arm.pose.bones[bone("Index_02_R")].head
    shoot(OUT.replace(".png", "_hand.png"), 512, 512, H * 0.09, 0.0, 0.0, C["yaw"])

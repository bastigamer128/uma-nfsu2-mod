"""Bake Agnes Tachyon run/trot/idle vertex frames from the Unity humanoid clip (v2).

v2 (2026-12-06): same muscle mapping as bake_uma_unity_run.py v2 (Haru), plus secondary motion with
the model's own Cygames spring bones:
 * Sp_Hi_CSkirt0_{FLL,FRR,L,R,BL,BR}_00..03 = the long lab coat: front panels follow the thighs (no
   legs through the coat), back panels stream back, everything flutters with the stride.
 * Sp_Hi_Tail0_B_00..04 tail, Sp_He_Hair* hair, Sp_El_Sleeve0_* the long sleeves.
 * 36 frames per stride (nv2a_gl.c plays UMA_RUN_FRAMES for both Umas: both headers must match).
Kept from v1 (other thread): duplicated body shell removed, eyes/brows not decimated + pushed forward.
Outputs: Modelos_Opt/agnes_tachyon_2400.glb (frame 0), agnes_tachyon_run_frames.json
 (frames, trot, idle, ground_z, ref_height), previews agnes_unity_run_*.png
Rig "cygames" of uma_build.py (Agnes Tachyon). Run it through the pipeline:
    python "NFS uma\\uma_build.py" agnes --steps bake       (PREVIEW_ONLY=1 -> only the previews)
"""
import json
import math
import os
import re
import bpy
from mathutils import Matrix, Vector

# Paths and per-model numbers come from the Uma's config (umas/<id>.json), written by
# uma_build.py into the JSON file named by UMA_BAKE_CONFIG (all paths absolute).
_CFG = json.load(open(os.environ["UMA_BAKE_CONFIG"], encoding="utf-8"))
_P = _CFG.get("params", {})
ANIM_PATH = _CFG["anim"]
AGNES_GLB = _CFG["model"]
OUT_GLB   = _CFG["out_glb"]
OUT_RUN   = _CFG["out_frames"]
OUT_PREV  = _CFG["out_preview"]
PREVIEW_ONLY = os.environ.get("PREVIEW_ONLY") == "1"

# ---------------------------------------------------------------- 1. Unity curves (same as Haru v2)
txt = open(ANIM_PATH, "r", encoding="utf-8", errors="replace").read()
curves = {}
for b in txt.split("  - serializedVersion: 2\n    curve:")[1:]:
    m_attr = re.search(r"attribute:\s*(.+)", b)
    if not m_attr:
        continue
    attr = m_attr.group(1).strip()
    if attr in curves:
        continue
    pts = [(float(t), float(v)) for t, v in re.findall(r"time:\s*([0-9eE.+\-]+)\s*\n\s*value:\s*([0-9eE.+\-]+)", b)]
    if pts:
        curves[attr] = pts

def sample(attr, t, default=0.0):
    pts = curves.get(attr)
    if not pts:
        return default
    if t <= pts[0][0]:
        return pts[0][1]
    if t >= pts[-1][0]:
        return pts[-1][1]
    lo, hi = 0, len(pts) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if pts[mid][0] <= t:
            lo = mid
        else:
            hi = mid
    (t0, v0), (t1, v1) = pts[lo], pts[hi]
    return v0 if t1 <= t0 else v0 + (v1 - v0) * (t - t0) / (t1 - t0)

N_FRAMES = 36
T_START = 1.0 / 30.0
sample_times = [T_START + i / 60.0 for i in range(N_FRAMES)]
CYCLE = [T_START + i / 60.0 for i in range(36)]

def mean_of(attr):
    return sum(sample(attr, t) for t in CYCLE) / len(CYCLE)

def root_euler(t):
    qx, qy, qz, qw = (sample("RootQ." + c, t) for c in "xyzw")
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    qx, qy, qz = qx / n, qy / n, qz / n
    return tuple(math.degrees(2 * math.asin(max(-1, min(1, q)))) for q in (qx, qy, qz))

ROOT_MEAN = [sum(root_euler(t)[k] for t in CYCLE) / len(CYCLE) for k in range(3)]
MEANS = {a: mean_of(a) for a in ("Spine Front-Back", "Chest Front-Back", "Spine Twist Left-Right",
                                 "Chest Twist Left-Right", "Spine Left-Right", "Head Nod Down-Up")}
ry_vals = [sample("RootT.y", t) for t in sample_times]
RY_MIN, RY_MAX = min(ry_vals), max(ry_vals)

def corr(a, b):
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b))

YAW_SIGN = 1.0 if corr([root_euler(t)[1] for t in CYCLE], [-sample("Left Upper Leg Front-Back", t) for t in CYCLE]) >= 0 else -1.0
twist_data = [sample("Spine Twist Left-Right", t) + sample("Chest Twist Left-Right", t) for t in CYCLE]
TWIST_SIGN = 1.0 if corr(twist_data, [-YAW_SIGN * root_euler(t)[1] for t in CYCLE]) >= 0 else -1.0
ARM_SIGN = 1.0 if corr([-sample("Left Arm Front-Back", t) for t in CYCLE], [sample("Left Upper Leg Front-Back", t) for t in CYCLE]) >= 0 else -1.0
mean_io = {s: mean_of(f"{s} Upper Leg In-Out") for s in ("Left", "Right")}

# ---------------------------------------------------------------- 2. Load Agnes (v1 clean-up kept)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=AGNES_GLB)
for obj in bpy.data.objects:
    if obj.animation_data:
        obj.animation_data_clear()
arm = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]
for o in list(bpy.data.objects):
    if o.type == 'MESH' and ('icosphere' in o.name.lower() or len(o.data.vertices) < 10):
        bpy.data.objects.remove(o, do_unlink=True)

if _P.get("apply_pose"):
    # Gold Ship/Teio: the GLB's bind pose is not its rest pose (pose bones carry the real placement, an
    # identity pose collapses the mesh). Bake the imported pose into the rest pose: apply the armature
    # modifiers (shape kept), armature_apply, then skin again with the same vertex groups.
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

def mat_name(o):
    return (o.data.materials[0].name if o.data.materials and o.data.materials[0] else "").lower()

# The body comes twice (alpha shade layer over the opaque base): keep the base one.
for o in list(bpy.data.objects):
    if o.type == 'MESH' and mat_name(o) in [m.lower() for m in _P.get("drop_materials", ["mtl_bdy1032_00"])]:
        bpy.data.objects.remove(o, do_unlink=True)
meshes = [o for o in bpy.data.objects if o.type == 'MESH']

for obj in meshes:
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.remove_doubles(threshold=0.0005)
    bpy.ops.object.mode_set(mode='OBJECT')

# Eyes and brows kept whole; the face keeps a larger share; the rest split the 2400 budget.
KEEP = ('eye', 'mayu')
TARGET_TRIS = int(_P.get("target_tris", 2400))
FACE_TRIS = int(_P.get("face_tris", 620))
fixed = sum(len(o.data.polygons) for o in meshes if any(k in mat_name(o) for k in KEEP) or len(o.data.polygons) <= 40)
face_objs = [o for o in meshes if 'face' in mat_name(o) and len(o.data.polygons) > 40]
rest_objs = [o for o in meshes if o not in face_objs and not (any(k in mat_name(o) for k in KEEP) or len(o.data.polygons) <= 40)]
rest_tris = sum(len(o.data.polygons) for o in rest_objs)
ratio = min(1.0, (TARGET_TRIS - fixed - FACE_TRIS) / max(1, rest_tris))
for obj in face_objs + rest_objs:
    r = min(1.0, FACE_TRIS / len(obj.data.polygons)) if obj in face_objs else ratio
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new("Decimate", 'DECIMATE')
    mod.ratio = r
    bpy.ops.object.modifier_apply(modifier=mod.name)
for o in meshes:
    print(f"[agnes mesh] {o.name} {mat_name(o)} tris={len(o.data.polygons)}")

EYE_PUSH = 0.0018   # eyes/brows pushed forward (-Y) so they stay in front of the face skin
def push_of(o):
    n = mat_name(o)
    return EYE_PUSH if 'eye' in n else (EYE_PUSH * 0.8 if 'mayu' in n else 0.0)

# ---------------------------------------------------------------- 3. Rig helpers (armature rest axes: Z up, -Y fwd, +X left)
def bone(base):
    """Cygames bones carry a numeric suffix: 'Arm_L' -> 'Arm_L_0279'."""
    rx = re.compile(re.escape(base) + r"_\d+$")
    for b in arm.data.bones:
        if rx.match(b.name):
            return b.name
    return None

bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='POSE')

# Rotation part of the armature's world matrix, only when the config asks for it (agnes: armature already Z-up)
ARM_ROT = arm.matrix_world.to_quaternion().to_matrix() if _P.get("world_axes") else None

def RX(d): return Matrix.Rotation(math.radians(d), 3, 'X')
def RY(d): return Matrix.Rotation(math.radians(d), 3, 'Y')
def RZ(d): return Matrix.Rotation(math.radians(d), 3, 'Z')

def set_rest_rot(base, R):
    name = bone(base)
    if not name:
        return
    pb = arm.pose.bones[name]
    Bl = pb.bone.matrix_local.to_3x3()
    if ARM_ROT is not None:   # armature space is not Z-up (e.g. Gold Ship/Teio: Y-up, cm): R is in world axes
        R = ARM_ROT.inverted() @ R @ ARM_ROT
    pb.rotation_mode = 'QUATERNION'
    pb.rotation_quaternion = (Bl.inverted() @ R @ Bl).to_quaternion()

def reset_pose():
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.location = Vector((0.0, 0.0, 0.0))

# Spring-bone chains (direction from the rest pose: RX sign that sends the chain's tip backwards)
def chain(prefix, n):
    return [f"{prefix}_{k:02d}" for k in range(n) if bone(f"{prefix}_{k:02d}")]

def chain_dir(names):
    a = arm.data.bones[bone(names[0])].head_local
    b = arm.data.bones[bone(names[-1])].head_local if len(names) > 1 else arm.data.bones[bone(names[0])].tail_local
    return (b - a).normalized()

COAT = {k: chain(f"Sp_Hi_CSkirt0_{k}", 4) for k in ("FLL", "FRR", "L", "R", "BL", "BR")}
TAIL = chain("Sp_Hi_Tail0_B", 5)
HAIR = []
for b in arm.data.bones:
    m = re.match(r"(Sp_He_Hair\d_[CLR])_00_\d+$", b.name)
    if m:
        names = chain(m.group(1), 3)
        d = chain_dir(names) if len(names) > 1 else Vector((0, 0, -1))
        side = 1.0 if m.group(1).endswith("L") else (-1.0 if m.group(1).endswith("R") else 0.0)
        HAIR.append((names, d, side))
SLEEVES = {s: chain(f"Sp_El_Sleeve0_{s}", 3) for s in ("L", "R")}
print(f"[agnes] coat={ {k: len(v) for k, v in COAT.items()} } tail={len(TAIL)} hair={len(HAIR)} sleeves={[len(v) for v in SLEEVES.values()]}")
print(f"[agnes] signs yaw={YAW_SIGN} twist={TWIST_SIGN} arm={ARM_SIGN}")

# Chains whose bind pose points out stiffly (in Unity their spring bones drop them): bake_params
# "hang_chains" = ["Sp_Wa_Ribbon1_L", ...] (Kitasan Black's waist rope stuck out backwards like two
# rods). The root turns so the chain hangs down and a bit back, then trails/sways like the tail.
HANG = []
_MW3 = arm.matrix_world.to_3x3()
for _pfx in _P.get("hang_chains", []):
    _names = chain(_pfx, 6)
    if len(_names) < 2:
        print(f"[agnes] hang chain {_pfx}: not found")
        continue
    _h0 = _MW3 @ arm.data.bones[bone(_names[0])].head_local
    _h1 = _MW3 @ arm.data.bones[bone(_names[-1])].head_local
    _d = (_h1 - _h0).normalized()
    _sx = 1.0 if _h0.x >= 0 else -1.0
    _t = Vector((_sx * 0.12, 0.22, -1.0)).normalized()   # world: +Y back, Z up
    HANG.append((_names, _d.rotation_difference(_t).to_matrix(), _sx))
    print(f"[agnes] hang chain {_pfx}: {len(_names)} bones, dir {tuple(round(c, 2) for c in _d)} -> down")

def hang_pose(ph, amp, lean):
    for names, R0, sx in HANG:
        for k, n in enumerate(names):
            trail = (-14.0 if k == 0 else 5.0) * lean         # the leaning waist already tilts it back: droop
            wave = (4.0 + 4.0 * k) * amp * math.sin(2.0 * ph - 0.9 * k)
            sway = sx * (2.0 + 2.0 * k) * amp * math.sin(ph - 0.9 * k)
            R = RY(sway) @ RX(trail + wave)
            set_rest_rot(n, R @ R0 if k == 0 else R)

# Every other spring-bone chain (capes, ribbons, skirts, frills, collars, sleeves, accessories) used to
# stay as modelled = rigid. Each one now trails back with the lean and carries a travelling wave that
# grows toward its tip (world axes: the tip swings toward +Y = back, and sideways along X).
# bake_params "cloth_gain" scales it (0 = off as before).
CLOTH_GAIN = float(_P.get("cloth_gain", 1.0))
_HANDLED = set(TAIL) | {n for v in COAT.values() for n in v} | {n for v in SLEEVES.values() for n in v}
_HANDLED |= {n for names, _d, _s in HAIR for n in names}
_HANDLED |= {n for names, _R, _s in HANG for n in names}
# kind: (root trail, per-segment trail, wave base, wave per segment, side base, side per segment)
CLOTH_KIND = [
    (r"Mantle|Hood|Jacket|Cape", (10.0, 5.0, 5.0, 4.0, 2.0, 1.5)),
    (r"Ribbon|Tie|Tai|Pareo|Leaf|Frill|Acc", (8.0, 5.0, 6.0, 5.0, 3.0, 2.0)),
    (r"MSkirt|CSkirt", (3.0, 2.0, 2.5, 2.0, 1.0, 1.0)),
    (r"Collar|Collor|Sleeve", (2.0, 1.0, 2.5, 2.0, 1.5, 1.0)),
]
CLOTH = []
if CLOTH_GAIN > 0.0:
    _seen = set()
    for b in arm.data.bones:
        m = re.match(r"(Sp_.+?)_00_\d+$", b.name)
        if not m or m.group(1) in _seen:
            continue
        _seen.add(m.group(1))
        pfx = m.group(1)
        kind = next((k for rx, k in CLOTH_KIND if re.search(rx, pfx)), None)
        if kind is None:        # ears, bust: left alone
            continue
        names = [n for n in chain(pfx, 8) if n not in _HANDLED]
        if not names or len(names) != len(chain(pfx, 8)):
            continue
        h0 = _MW3 @ arm.data.bones[bone(names[0])].head_local
        h1 = (_MW3 @ arm.data.bones[bone(names[-1])].head_local) if len(names) > 1 else \
             (_MW3 @ arm.data.bones[bone(names[0])].tail_local)
        d = (h1 - h0).normalized()
        ax_b = d.cross(Vector((0.0, 1.0, 0.0)))
        ax_s = d.cross(Vector((1.0, 0.0, 0.0)))
        if ax_b.length < 0.2:   # chain already points back/forward: swing it up/down instead
            ax_b = d.cross(Vector((0.0, 0.0, -1.0)))
        if ax_s.length < 0.2:
            ax_s = d.cross(Vector((0.0, 0.0, 1.0)))
        sx = 1.0 if h0.x >= 0 else -1.0
        front = d.y < -0.3 or re.search(r"_F[LR]*$", pfx) is not None
        CLOTH.append((names, ax_b.normalized(), ax_s.normalized(), kind, sx, 0.4 if front else 1.0))
    print(f"[agnes] cloth chains: {len(CLOTH)} ({sum(len(c[0]) for c in CLOTH)} bones)")

def cloth_pose(ph, amp, lean):
    g = CLOTH_GAIN
    for names, ax_b, ax_s, (tr0, tr1, w0, w1, s0, s1), sx, ftrail in CLOTH:
        for k, n in enumerate(names):
            trail = (tr0 if k == 0 else tr1) * lean * ftrail
            wave = (w0 + w1 * k) * amp * math.sin(2.0 * ph - 1.0 * k + 0.5 * sx)
            side = sx * (s0 + s1 * k) * amp * math.sin(ph - 0.9 * k)
            R = Matrix.Rotation(math.radians(g * side), 3, ax_s) @ \
                Matrix.Rotation(math.radians(g * (trail + wave)), 3, ax_b)
            set_rest_rot(n, R)

ARM_SWING = float(_P.get("arm_swing", 135.0))   # degrees per unit of the Unity "Arm Front-Back" curve
ARM_BIAS = float(_P.get("arm_bias", 34.0))       # mean forward swing (sprint lean)
ELBOW = float(_P.get("elbow", 62.0))             # base elbow bend
ELBOW_PUMP = float(_P.get("elbow_pump", 0.0))


# ---- Hand-keyed sprint (bake_params "cycle": "sprint"): uma_pipeline/sprint_cycle.py
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sprint_cycle
SPRINT = _P.get("cycle") == "sprint"
TRUNK_LEAN = float(_P.get("trunk_lean", 55.0))
ARM_DOWN = float(_P.get("arm_down", 76.0))

def FINGER(s, f, k): return f"{f}_0{k}_{s}"
THUMB_IN = float(_P.get("thumb_in", 0.6))
IDLE_CURL = float(_P.get("idle_curl", 0.4))

def sprint_body(phase_i, amp, lean):
    """Overwrites pelvis, spine, head, legs and arms with sprint_cycle.pose(); returns (hips_pitch, flexes)."""
    P = sprint_cycle.pose(phase_i / N_FRAMES, amp)
    L = P.get("lean_fixed", TRUNK_LEAN * lean) + P["lean_bob"]
    hips_pitch = L * 0.45
    set_rest_rot(B["hips"], RZ(P["pelvis_yaw"]) @ RX(hips_pitch))
    set_rest_rot(B["spine"], RZ(P["chest_yaw"] * 0.5) @ RX(L * 0.30))
    set_rest_rot(B["chest"], RZ(P["chest_yaw"] * 0.5) @ RX(L * 0.15))
    set_rest_rot(B["chest2"], RX(L * 0.10))
    head_yaw = -(P["pelvis_yaw"] + P["chest_yaw"]) * 0.5
    set_rest_rot(B["neck"], RZ(head_yaw) @ RX(-L * 0.45))
    set_rest_rot(B["head"], RZ(head_yaw) @ RX(-L * 0.40))
    flexes = {}
    for s, sgn in (("L", 1.0), ("R", -1.0)):
        hip = P["hip_" + s]
        flexes[s] = hip
        set_rest_rot(B["thigh_" + s], RX(-(hip + hips_pitch)))
        set_rest_rot(B["knee_" + s], RX(P["knee_" + s]))
        set_rest_rot(B["ankle_" + s], RX(P["ankle_" + s]))
        set_rest_rot(B["toe_" + s], RX(-6.0 * amp))
        a = P["arm_" + s] + L          # torso leans forward: the arm needs L more to keep its world angle
        set_rest_rot(B["shoulder_" + s], RZ(-sgn * P["clav_" + s]) @ RY(sgn * 4.0))
        set_rest_rot(B["arm_" + s], RX(-a) @ RZ(-sgn * max(0.0, a - L) * 0.15) @ RY(sgn * ARM_DOWN))
        set_rest_rot(B["elbow_" + s], RZ(-sgn * P["elbow_" + s]))
        set_rest_rot(B["wrist_" + s], RZ(-sgn * P["wrist_" + s]) @ RY(sgn * 8.0))
        # loose fist: fingers curl toward the palm (RY in rest axes, palm down in the T-pose)
        for f, sc in sprint_cycle.FINGER_SCALE.items():
            for k, c in enumerate(sprint_cycle.FINGER_CURL):
                set_rest_rot(FINGER(s, f, k + 1), RY(sgn * c * sc * P["hand_curl"]))
        for k, c in enumerate(sprint_cycle.THUMB_CURL):
                set_rest_rot(FINGER(s, "Thumb", k + 1), RX(c * P["hand_curl"]) @ RZ(sgn * c * THUMB_IN * P["hand_curl"]))
    return hips_pitch, flexes

B = {'hips': 'Hip', 'spine': 'Waist', 'chest': 'Spine', 'chest2': 'Chest', 'neck': 'Neck', 'head': 'Head', 'thigh_L': 'Thigh_L', 'knee_L': 'Knee_L', 'ankle_L': 'Ankle_L', 'toe_L': 'Toe_L', 'shoulder_L': 'Shoulder_L', 'arm_L': 'Arm_L', 'elbow_L': 'Elbow_L', 'wrist_L': 'Wrist_L', 'thigh_R': 'Thigh_R', 'knee_R': 'Knee_R', 'ankle_R': 'Ankle_R', 'toe_R': 'Toe_R', 'shoulder_R': 'Shoulder_R', 'arm_R': 'Arm_R', 'elbow_R': 'Elbow_R', 'wrist_R': 'Wrist_R'}

def apply_run_pose(t, amp=1.0, lean=1.0, phase_i=0):
    reset_pose()
    pitch, yaw, roll = root_euler(t)
    yaw = (yaw - ROOT_MEAN[1]) * YAW_SIGN
    roll = roll - ROOT_MEAN[2]
    pitch = pitch - ROOT_MEAN[0]
    ph = 2.0 * math.pi * phase_i / N_FRAMES

    hips_pitch = 24.0 * lean + pitch * 0.4 * amp
    set_rest_rot("Hip", RZ(yaw * 0.40 * amp) @ RY(-roll * 0.15 * amp) @ RX(hips_pitch))

    sp_fb = (sample("Spine Front-Back", t) - MEANS["Spine Front-Back"]) * 40.0
    ch_fb = (sample("Chest Front-Back", t) - MEANS["Chest Front-Back"]) * 40.0
    sp_tw = (sample("Spine Twist Left-Right", t) - MEANS["Spine Twist Left-Right"]) * 40.0 * TWIST_SIGN
    ch_tw = (sample("Chest Twist Left-Right", t) - MEANS["Chest Twist Left-Right"]) * 40.0 * TWIST_SIGN
    sp_lr = (sample("Spine Left-Right", t) - MEANS["Spine Left-Right"]) * 40.0
    set_rest_rot("Waist", RZ(sp_tw * 0.6 * amp) @ RY(sp_lr * 0.08 * amp) @ RX(15.0 * lean + sp_fb * 0.5 * amp))
    set_rest_rot("Spine", RZ(ch_tw * 0.6 * amp) @ RX(12.0 * lean + ch_fb * 0.5 * amp))
    set_rest_rot("Chest", RX(9.0 * lean))
    torso_yaw = yaw * 0.40 * amp + (sp_tw + ch_tw) * 0.6 * amp
    hd_nod = (sample("Head Nod Down-Up", t) - MEANS["Head Nod Down-Up"]) * 30.0
    set_rest_rot("Neck", RZ(-torso_yaw * 0.4) @ RX(-20.0 * lean))
    set_rest_rot("Head", RZ(-torso_yaw * 0.4) @ RX(-26.0 * lean - hd_nod * 0.5 * amp))

    flexes = {}
    for side, s, sgn in (("Left", "L", 1.0), ("Right", "R", -1.0)):
        fb = sample(f"{side} Upper Leg Front-Back", t)
        io = sample(f"{side} Upper Leg In-Out", t) - mean_io[side]
        flex = (-fb * 95.0 if fb < 0 else -fb * 66.0) * amp
        flexes[s] = flex
        set_rest_rot(f"Thigh_{s}", RY(-sgn * io * 18.0 * amp) @ RX(-(flex + hips_pitch * 0.85)))
        stretch = sample(f"{side} Lower Leg Stretch", t)
        set_rest_rot(f"Knee_{s}", RX(max(2.0, (1.0 - stretch) * 78.0) * (0.35 + 0.65 * amp)))
        set_rest_rot(f"Ankle_{s}", RX((sample(f"{side} Foot Up-Down", t) - 0.35) * 55.0 * amp))
        set_rest_rot(f"Toe_{s}", RX(-sample(f"{side} Toes Up-Down", t) * 30.0 * amp))

    for side, s, sgn in (("Left", "L", 1.0), ("Right", "R", -1.0)):
        fb = sample(f"{side} Arm Front-Back", t) * ARM_SIGN
        du = sample(f"{side} Arm Down-Up", t)
        swing = -fb * ARM_SWING * amp + ARM_BIAS * lean
        down = 72.0 - du * 18.0 * amp
        inward = max(0.0, swing) * 0.25
        set_rest_rot(f"Shoulder_{s}", RZ(-sgn * 12.0 * lean) @ RY(sgn * 6.0))
        set_rest_rot(f"Arm_{s}", RX(-swing) @ RZ(-sgn * inward) @ RY(sgn * down))
        fs = sample(f"{side} Forearm Stretch", t)
        elbow = (ELBOW + (1.0 - fs) * 26.0) * (0.55 + 0.45 * amp) + 25.0 * (1.0 - amp)
        if ELBOW_PUMP:   # sprinter: elbow closes when the arm comes forward, opens behind
            elbow += ELBOW_PUMP * max(-1.0, min(1.0, (swing - ARM_BIAS * lean) / max(1.0, ARM_SWING * 0.3)))
        set_rest_rot(f"Elbow_{s}", RZ(-sgn * elbow))
        set_rest_rot(f"Wrist_{s}", RY(sgn * 10.0))
        # long sleeves: lag behind the arm swing and flap
        for k, n in enumerate(SLEEVES[s]):
            lag = -sgn * 7.0 * amp * math.sin(ph + (0.0 if s == "L" else math.pi) - 1.2 - k * 0.7)
            set_rest_rot(n, RZ(lag))

    if SPRINT:
        hips_pitch, flexes = sprint_body(phase_i, amp, lean)

    # ---- Lab coat (6 panels x 4 segments). Rotation about X in rest axes: +RX swings a hanging panel back.
    for key, names in COAT.items():
        s = "L" if key in ("FLL", "L", "BL") else "R"
        other = "R" if s == "L" else "L"
        front, back = key.startswith("F"), key.startswith("B")
        fl = flexes[s]
        for k, n in enumerate(names):
            if k == 0:
                if front:      # pushed forward by its thigh, never behind it; counter the pelvis tilt
                    base = -max(0.0, fl) * 0.75 - hips_pitch * 0.85 + 6.0 * lean
                elif back:     # pushed back by the extended thigh + wind
                    base = -min(0.0, fl) * 0.55 + 14.0 * lean - hips_pitch * 0.35
                else:          # sides: half way between the thighs, a bit of wind
                    base = -fl * 0.45 - flexes[other] * 0.10 - hips_pitch * 0.60 + 8.0 * lean
            else:
                base = (9.0 if back else (10.0 if front else 7.0)) * lean   # each lower segment trails more (wind)
            flutter = (5.0 + 2.5 * k) * amp * math.sin(2.0 * ph - 0.9 * k + (0.0 if s == "L" else 0.6))
            spread = (1.0 if s == "L" else -1.0) * (3.0 * amp if k == 0 and not front else 0.0)
            set_rest_rot(n, RY(-spread) @ RX(base + flutter))

    # ---- Tail streams back and whips
    for k, n in enumerate(TAIL):
        lift = (30.0 if k == 0 else 9.0) * lean
        wave = 8.0 * amp * math.sin(2.0 * ph - k * 0.9)
        sway = 3.0 * amp * math.sin(ph - k * 0.9)
        if SPRINT:   # travelling waves, bigger toward the tip and with speed
            sway, wave = sprint_cycle.tail(phase_i / N_FRAMES, k, amp)
        set_rest_rot(n, RZ(sway) @ RX(lift + wave))

    # ---- Hair: wind + bounce (sign per chain so the tip always goes back)
    for names, d, side in HAIR:
        sgn_back = 1.0 if d.z < 0 else -1.0
        for k, n in enumerate(names):
            lift = (18.0 if k == 0 else 8.0) * lean
            bounce = 8.5 * amp * math.sin(2.0 * ph - 0.8 - k * 0.8)
            flap = side * 5.5 * amp * math.sin(ph - k * 0.8)
            set_rest_rot(n, RZ(flap) @ RX(sgn_back * (lift + bounce)))
    hang_pose(ph, amp, lean)
    cloth_pose(ph, amp, lean)
    bpy.context.view_layer.update()

def apply_idle_pose():
    reset_pose()
    set_rest_rot("Waist", RX(2.0))
    set_rest_rot("Spine", RX(1.5))
    set_rest_rot("Head", RX(-2.0) @ RZ(4.0))
    set_rest_rot("Thigh_L", RY(-3.0) @ RX(2.0))
    set_rest_rot("Thigh_R", RY(3.0) @ RX(-2.0))
    set_rest_rot("Knee_L", RX(4.0))
    set_rest_rot("Knee_R", RX(4.0))
    for s, sgn in (("L", 1.0), ("R", -1.0)):
        set_rest_rot(f"Shoulder_{s}", RY(sgn * 4.0))
        set_rest_rot(f"Arm_{s}", RX(-6.0) @ RY(sgn * 76.0))
        set_rest_rot(f"Elbow_{s}", RZ(-sgn * 16.0))
        for f, sc in sprint_cycle.FINGER_SCALE.items():   # relaxed hands, half closed
            for k, c in enumerate(sprint_cycle.FINGER_CURL):
                set_rest_rot(FINGER(s, f, k + 1), RY(sgn * c * sc * IDLE_CURL))
        for k, c in enumerate(sprint_cycle.THUMB_CURL):
            set_rest_rot(FINGER(s, "Thumb", k + 1), RX(c * IDLE_CURL))
    for k, n in enumerate(TAIL):
        set_rest_rot(n, RX(6.0 if k == 0 else 2.0))
    hang_pose(0.0, 0.0, 0.0)
    bpy.context.view_layer.update()

# ---------------------------------------------------------------- 4. Bake
def eval_verts():
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for obj in meshes:
        eo = obj.evaluated_get(dg)
        me = eo.to_mesh()
        omw = eo.matrix_world
        push = Vector((0.0, -push_of(obj), 0.0))
        out.append([tuple(omw @ v.co + push) for v in me.vertices])
        eo.to_mesh_clear()
    return out

def min_z(frame):
    return min(p[2] for m in frame for p in m)

def shift(frame, dz):
    return [[(p[0], p[1], p[2] + dz) for p in m] for m in frame]

apply_idle_pose()
idle_frame = eval_verts()
GROUND = min_z(idle_frame)
idle_h = max(p[2] for m in idle_frame for p in m) - GROUND
# Keep the in-game size of v1 (v1 normalised a frame 0 that was 0.8788 x the idle height to 1.65 m).
REF_HEIGHT = idle_h * float(_P.get("ref_height_factor", 0.8788))
AIR = 0.042 * idle_h

def wave_pose(i):   # victory lap: jog + right arm waving (sprint_cycle.wave_arm)
    sprint_cycle.wave_arm(set_rest_rot, B, FINGER, RX, RY, RZ, i / N_FRAMES)
    bpy.context.view_layer.update()

def bake_cycle(amp, lean, air, after=None):
    frames = []
    for i, t in enumerate(sample_times):
        apply_run_pose(t, amp=amp, lean=lean, phase_i=i)
        if after:
            after(i)
        fr = eval_verts()
        r = sprint_cycle.air(i / N_FRAMES, amp) if SPRINT else (sample("RootT.y", t) - RY_MIN) / max(1e-6, RY_MAX - RY_MIN)
        frames.append(shift(fr, GROUND - min_z(fr) + air * r))
    return frames

if not PREVIEW_ONLY:
    sprint_frames = bake_cycle(1.0, 1.0, AIR)
    trot_frames = bake_cycle(0.5, 0.45, AIR / 3.0)
    wave_frames = bake_cycle(0.5, 0.45, AIR / 3.0, after=wave_pose)

# ---------------------------------------------------------------- 5. Previews
scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
scene.render.resolution_x = 360
scene.render.resolution_y = 432
cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
scene.collection.objects.link(cam)
scene.camera = cam
cam.data.type = 'ORTHO'
pts = [Vector(p) for m in idle_frame for p in m]
c = sum(pts, Vector()) / len(pts)
h_span = idle_h
cam.data.ortho_scale = h_span * 1.25
cam.data.clip_start = h_span * 0.01   # models come at any scale (Gold Ship/Teio ~100x Agnes)
cam.data.clip_end = h_span * 20.0

def render_view(path, view):
    if view == "side":
        cam.location = (c.x + h_span * 3, c.y, c.z)
    elif view == "front":
        cam.location = (c.x, c.y - h_span * 3, c.z + h_span * 0.2)
    elif view == "back":
        cam.location = (c.x, c.y + h_span * 3, c.z + h_span * 0.6)
    else:
        cam.location = (c.x + h_span * 2.1, c.y - h_span * 2.1, c.z + h_span * 0.3)
    cam.rotation_euler = (c - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)

for amp, lean, tag in ((1.0, 1.0, "run"), (0.5, 0.45, "trot")):
    for fi in (range(N_FRAMES) if os.environ.get("PREVIEW_ALL") == "1" else (0, 6, 12, 18, 24, 30)):
        apply_run_pose(sample_times[fi], amp=amp, lean=lean, phase_i=fi)
        render_view(OUT_PREV.replace(".png", f"_{tag}_side_f{fi}.png"), "side")
        if tag == "run" and fi in (0, 18):
            render_view(OUT_PREV.replace(".png", f"_{tag}_34_f{fi}.png"), "34")
            render_view(OUT_PREV.replace(".png", f"_{tag}_back_f{fi}.png"), "back")
for fi in (0, 9, 18, 27):
    apply_run_pose(sample_times[fi], amp=0.5, lean=0.45, phase_i=fi)
    wave_pose(fi)
    render_view(OUT_PREV.replace(".png", f"_wave_front_f{fi}.png"), "front")
    if fi == 0:
        render_view(OUT_PREV.replace(".png", "_wave_34_f0.png"), "34")
apply_idle_pose()
render_view(OUT_PREV.replace(".png", "_idle.png"), "34")

if os.environ.get("PREVIEW_SEQ") == "1":   # grid sequence through the runtime state machine
    import preview_seq
    if PREVIEW_ONLY:
        sprint_frames = bake_cycle(1.0, 1.0, AIR)
        trot_frames = bake_cycle(0.5, 0.45, AIR / 3.0)
    preview_seq.run(meshes, sprint_frames, trot_frames, idle_frame,
                    lambda path: render_view(path, "side"), OUT_PREV)
    apply_idle_pose()

if PREVIEW_ONLY:
    raise SystemExit(0)

# ---------------------------------------------------------------- 6. Export frame 0 GLB + JSON
apply_run_pose(sample_times[0], amp=1.0, lean=1.0, phase_i=0)
f0_dz = GROUND - min_z(eval_verts()) + AIR * (sprint_cycle.air(0.0) if SPRINT else (sample("RootT.y", sample_times[0]) - RY_MIN) / max(1e-6, RY_MAX - RY_MIN))
bpy.ops.object.mode_set(mode='OBJECT')
for obj in meshes:
    bpy.context.view_layer.objects.active = obj
    for mod in list(obj.modifiers):
        if mod.type == 'ARMATURE':
            bpy.ops.object.modifier_apply(modifier=mod.name)
for obj in meshes:   # keep world placement when the armature (parent; rotated/scaled in Gold Ship/Teio) goes
    if obj.parent is not None and _P.get("world_axes"):
        mw = obj.matrix_world.copy()   # vertices into world space (load_glb ignores node transforms)
        obj.parent = None
        obj.data.transform(mw)
        obj.matrix_world = Matrix.Identity(4)
bpy.data.objects.remove(arm, do_unlink=True)
for obj in meshes:   # eye/brow push + frame-0 ground shift, in world space (meshes have a scaled parent)
    d = push_of(obj)
    w2l = obj.matrix_world.inverted().to_3x3()
    off = w2l @ Vector((0.0, -d, f0_dz))
    for v in obj.data.vertices:
        v.co += off

bpy.ops.export_scene.gltf(filepath=OUT_GLB, export_format='GLB', export_apply=True,
                          export_animations=False, export_skins=False)
with open(OUT_RUN, "w") as f:
    json.dump({"frames": sprint_frames, "trot": trot_frames, "wave": wave_frames, "idle": idle_frame,
               "ground_z": GROUND, "ref_height": REF_HEIGHT, "version": 2}, f)
print(f"[bake_agnes_unity_run v2] {len(sprint_frames)} sprint + {len(trot_frames)} trot + idle; "
      f"ground={GROUND:.5f} ref_h={REF_HEIGHT:.5f}")

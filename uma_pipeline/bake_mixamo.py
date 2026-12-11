"""Bake Haru Urara run/trot/idle vertex frames from the Unity humanoid clip (v2).

v2 (2026-12-06): rewritten mapping of the Unity muscle curves.
 * Every rotation is expressed in the armature REST axes (Z up, -Y forward, +X = Haru's left)
   and converted to each bone's local frame, so no per-rig Euler guessing.
 * Legs: Unity "Upper Leg Front-Back" < 0 = thigh FORWARD (knee drive, knee bent), > 0 = thigh
   BACK (push-off, knee straight). Verified against the foot IK goals + Lower Leg Stretch of the clip.
   (v1 had this reversed, which produced a stiff "goose-step".)
 * Pelvis yaw/roll from RootQ (oscillation around its mean), torso counter-twist, real forward lean,
   per-frame ground contact + flight phase from RootT.y, tail with its own bone chain (streams back).
Outputs (same as v1): Modelos_Opt/haru_urara_2400.glb (frame 0), haru_urara_run_frames.json
 (frames=sprint, trot, idle, + ground_z/ref_height used by patch_uma_full_inplace.py), preview PNGs.
Rig "mixamo" of uma_build.py (Haru Urara). Run it through the pipeline:
    python "NFS uma\\uma_build.py" haru --steps bake        (PREVIEW_ONLY=1 -> only the previews)
"""
import json
import math
import os
import re
import bpy
import mathutils
from mathutils import Matrix, Vector

# Paths and per-model numbers come from the Uma's config (umas/<id>.json), written by
# uma_build.py into the JSON file named by UMA_BAKE_CONFIG (all paths absolute).
_CFG = json.load(open(os.environ["UMA_BAKE_CONFIG"], encoding="utf-8"))
_P = _CFG.get("params", {})
ANIM_PATH = _CFG["anim"]
HARU_GLB = _CFG["model"]
OUT_GLB   = _CFG["out_glb"]
OUT_RUN   = _CFG["out_frames"]
OUT_PREV  = _CFG["out_preview"]
PREVIEW_ONLY = os.environ.get("PREVIEW_ONLY") == "1"

# ---------------------------------------------------------------- 1. Unity curves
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

# One full stride (L+R) of the clip = 0.6 s = 18 frames @30 fps (checked: Upper Leg F-B repeats every 18 frames)
N_FRAMES = 36  # v2.1: 36 frames per stride (60 fps of the clip) -> smoother + half the stride rate in nv2a_gl
T_START = 1.0 / 30.0
sample_times = [T_START + i / 60.0 for i in range(N_FRAMES)]
CYCLE = [T_START + i / 60.0 for i in range(36)]  # dense samples for means/ranges

def mean_of(attr):
    return sum(sample(attr, t) for t in CYCLE) / len(CYCLE)

def root_euler(t):
    """RootQ (Unity, left-handed: x right, y up, z fwd) -> (pitch, yaw, roll) degrees, small-angle."""
    qx, qy, qz, qw = (sample("RootQ." + c, t) for c in "xyzw")
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    qx, qy, qz, qw = qx / n, qy / n, qz / n, qw / n
    return (math.degrees(2 * math.asin(max(-1, min(1, qx)))),
            math.degrees(2 * math.asin(max(-1, min(1, qy)))),
            math.degrees(2 * math.asin(max(-1, min(1, qz)))))

ROOT_MEAN = [sum(root_euler(t)[k] for t in CYCLE) / len(CYCLE) for k in range(3)]
MEANS = {a: mean_of(a) for a in ("Spine Front-Back", "Chest Front-Back", "Spine Twist Left-Right",
                                 "Chest Twist Left-Right", "Spine Left-Right", "Chest Left-Right",
                                 "Head Nod Down-Up", "Neck Nod Down-Up", "Head Turn Left-Right")}
ry_vals = [sample("RootT.y", t) for t in sample_times]
RY_MIN, RY_MAX = min(ry_vals), max(ry_vals)

def corr(a, b):
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b))

# Physical sign checks (do not trust Unity's left-handed conventions blindly):
#  pelvis yaw must be > 0 (left hip forward, facing turns to +X) while the LEFT thigh is forward (F-B < 0).
YAW_SIGN = 1.0 if corr([root_euler(t)[1] for t in CYCLE], [-sample("Left Upper Leg Front-Back", t) for t in CYCLE]) >= 0 else -1.0
twist_data = [sample("Spine Twist Left-Right", t) + sample("Chest Twist Left-Right", t) for t in CYCLE]
#  torso twist must counter-rotate the pelvis (shoulders opposite to hips)
TWIST_SIGN = 1.0 if corr(twist_data, [-YAW_SIGN * root_euler(t)[1] for t in CYCLE]) >= 0 else -1.0
#  left arm must be forward when the left thigh is back (contralateral swing)
ARM_SIGN = 1.0 if corr([-sample("Left Arm Front-Back", t) for t in CYCLE], [sample("Left Upper Leg Front-Back", t) for t in CYCLE]) >= 0 else -1.0
print(f"[bake] signs yaw={YAW_SIGN} twist={TWIST_SIGN} arm={ARM_SIGN} root_mean={ROOT_MEAN}")

# ---------------------------------------------------------------- 2. Load Haru, weld & decimate
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=HARU_GLB)
for obj in list(bpy.data.objects):
    if obj.type == 'MESH' and (obj.name.startswith("Icosphere") or len(obj.data.materials) == 0):
        bpy.data.objects.remove(obj, do_unlink=True)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
arm.animation_data_clear()
meshes = [o for o in bpy.data.objects if o.type == 'MESH']
tail_obj = None
for obj in meshes:
    mat_names = " ".join((m.name.lower() if m else "") for m in obj.data.materials)
    if "tail" in mat_names or "tail" in obj.name.lower():
        tail_obj = obj

for obj in meshes:
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.remove_doubles(threshold=0.0005, use_sharp_edge_from_normals=False)
    bpy.ops.object.mode_set(mode='OBJECT')

total_tris = sum(max(1, len(p.vertices) - 2) for obj in meshes for p in obj.data.polygons)
target_tris = int(_P.get("target_tris", 2300))
if total_tris > target_tris:
    base_ratio = max(0.08, min(1.0, target_tris / float(total_tris)))
    for obj in meshes:
        m_tris = sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)
        if m_tris <= 350:
            continue
        ratio = max(350.0 / m_tris, base_ratio)
        if ratio < 0.99:
            bpy.context.view_layer.objects.active = obj
            mod = obj.modifiers.new(name="DecimateOpt", type='DECIMATE')
            mod.decimate_type = 'COLLAPSE'
            mod.ratio = ratio
            mod.use_collapse_triangulate = True
            bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
            bpy.ops.object.modifier_apply(modifier=mod.name)

for img in bpy.data.images:
    w, h = img.size[0], img.size[1]
    if w > 128 or h > 128:
        scale = min(128 / float(w), 128 / float(h))
        img.scale(max(16, (int(w * scale) // 4) * 4), max(16, (int(h * scale) // 4) * 4))

def find_bone_name(substr):
    for b in arm.data.bones:
        if substr in b.name:
            return b.name
    return None

HIPS = find_bone_name("Hips")

# ---------------------------------------------------------------- 2b. Tail bone chain (tail was rigid on Hips)
TAIL_BONES = []
if tail_obj is not None:
    to_arm = arm.matrix_world.inverted() @ tail_obj.matrix_world
    tv = [to_arm @ v.co for v in tail_obj.data.vertices]
    hips_head = arm.data.bones[HIPS].head_local
    root = min(tv, key=lambda p: (p - hips_head).length)
    tip = max(tv, key=lambda p: (p - root).length)
    axis = (tip - root)
    L = axis.length
    axis.normalize()
    NSEG = 4
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    parent = arm.data.edit_bones[HIPS]
    for k in range(NSEG):
        eb = arm.data.edit_bones.new(f"UmaTail{k}")
        eb.head = root + axis * (L * k / NSEG)
        eb.tail = root + axis * (L * (k + 1) / NSEG)
        eb.parent = parent
        eb.use_connect = k > 0
        parent = eb
        TAIL_BONES.append(eb.name)
    bpy.ops.object.mode_set(mode='OBJECT')
    tail_obj.vertex_groups.clear()
    groups = [tail_obj.vertex_groups.new(name=n) for n in TAIL_BONES]
    for v, p in zip(tail_obj.data.vertices, tv):
        s = max(0.0, min(0.999, (p - root).dot(axis) / L)) * NSEG
        k = int(s)
        f = s - k
        # smooth blend between neighbouring segments
        if f < 0.5 and k > 0:
            w_prev = 0.5 - f
            groups[k - 1].add([v.index], w_prev, 'REPLACE')
            groups[k].add([v.index], 1.0 - w_prev, 'REPLACE')
        elif f >= 0.5 and k < NSEG - 1:
            w_next = f - 0.5
            groups[k + 1].add([v.index], w_next, 'REPLACE')
            groups[k].add([v.index], 1.0 - w_next, 'REPLACE')
        else:
            groups[k].add([v.index], 1.0, 'REPLACE')
    print(f"[bake] tail chain: {NSEG} bones, length={L:.2f}, axis={tuple(round(a, 2) for a in axis)}")


# ---------------------------------------------------------------- 2c. Hair chains (hair was rigid on Head)
def make_chain(obj, idxs, parent_bone, prefix, nseg=3, root=None, root_blend=0.25):
    """Bone chain over the vertices `idxs` of `obj` (armature-space root -> farthest vertex).
    Vertices near the root keep part of their weight on `parent_bone` so the seam does not tear.
    Returns (bone names, direction)."""
    to_arm = arm.matrix_world.inverted() @ obj.matrix_world
    pts = {i: to_arm @ obj.data.vertices[i].co for i in idxs}
    if root is None:
        ph = arm.data.bones[parent_bone].head_local
        root = min(pts.values(), key=lambda p: (p - ph).length)
    tip = max(pts.values(), key=lambda p: (p - root).length)
    axis = tip - root
    L = max(1e-6, axis.length)
    axis.normalize()
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    par = arm.data.edit_bones[parent_bone]
    names = []
    for k in range(nseg):
        eb = arm.data.edit_bones.new(f"{prefix}{k}")
        eb.head = root + axis * (L * k / nseg)
        eb.tail = root + axis * (L * (k + 1) / nseg)
        eb.parent = par
        eb.use_connect = k > 0
        par = eb
        names.append(eb.name)
    bpy.ops.object.mode_set(mode='OBJECT')
    groups = [obj.vertex_groups.get(n) or obj.vertex_groups.new(name=n) for n in names]
    pg = obj.vertex_groups.get(parent_bone) or obj.vertex_groups.new(name=parent_bone)
    for i, p in pts.items():
        u = max(0.0, min(0.999, (p - root).dot(axis) / L))
        for g in obj.data.vertices[i].groups:      # drop old weights
            obj.vertex_groups[g.group].remove([i])
        keep = max(0.0, 1.0 - u / root_blend) if root_blend > 0 else 0.0
        s = u * nseg
        k = int(s)
        groups[k].add([i], 1.0 - keep, 'REPLACE')
        if keep > 0:
            pg.add([i], keep, 'REPLACE')
    print(f"[bake] chain {prefix}: {len(idxs)} verts, L={L:.1f}, dir={tuple(round(a, 2) for a in axis)}")
    return names, axis.copy()

HAIR_CHAINS = []   # (bone names, direction, side)
hair_obj = next((o for o in meshes if any(m and "hair" in m.name.lower() for m in o.data.materials)), None)
HEAD = find_bone_name("Head_06")
if hair_obj is not None and HEAD:
    to_arm = arm.matrix_world.inverted() @ hair_obj.matrix_world
    hp = [(v.index, to_arm @ v.co) for v in hair_obj.data.vertices]
    head_z = arm.data.bones[HEAD].head_local.z
    # long back hair hanging below the head, and the two twin tails (behind the head, at the sides)
    back = [i for i, p in hp if p.z < head_z - 1.0 and abs(p.x) < 6.0 and p.y > 0.0]
    if len(back) > 20:
        HAIR_CHAINS.append(make_chain(hair_obj, back, HEAD, "UmaHairB", 3) + (0,))
    # (twin tails: too few vertices after decimation to bend without tearing -> left rigid)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='POSE')

def RX(d): return Matrix.Rotation(math.radians(d), 3, 'X')
def RY(d): return Matrix.Rotation(math.radians(d), 3, 'Y')
def RZ(d): return Matrix.Rotation(math.radians(d), 3, 'Z')

def set_rest_rot(substr, R):
    """Apply rotation R (expressed in armature REST axes: +X Haru-left, -Y forward, +Z up)
    to the bone, relative to its parent (FK)."""
    name = substr if substr in arm.pose.bones else find_bone_name(substr)
    if not name:
        return
    pb = arm.pose.bones[name]
    Bl = pb.bone.matrix_local.to_3x3()
    pb.rotation_mode = 'QUATERNION'
    pb.rotation_quaternion = (Bl.inverted() @ R @ Bl).to_quaternion()

def reset_pose():
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.location = Vector((0.0, 0.0, 0.0))

# Conventions in rest axes:
#   +RX on torso bones = lean forward ; -RX on a leg = thigh forward ; +RX on shin = knee bend
#   +RX on foot = toes down ; RZ>0 = turn to Haru's left->... (facing -Y turns toward +X)
ARM_SWING = float(_P.get("arm_swing", 135.0))   # degrees per unit of the Unity "Arm Front-Back" curve
ARM_BIAS = float(_P.get("arm_bias", 34.0))       # mean forward swing
ELBOW = float(_P.get("elbow", 62.0))
ELBOW_PUMP = float(_P.get("elbow_pump", 0.0))
#   Left arm: RY(+a) lowers it to the side, then RX(-s) swings it forward.


# ---- Hand-keyed sprint (bake_params "cycle": "sprint"): uma_pipeline/sprint_cycle.py
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sprint_cycle
SPRINT = _P.get("cycle") == "sprint"
TRUNK_LEAN = float(_P.get("trunk_lean", 55.0))
ARM_DOWN = float(_P.get("arm_down", 76.0))

def FINGER(s, f, k): return f"{'Left' if s == 'L' else 'Right'}Hand{f}{k}"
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

B = {'hips': HIPS, 'spine': 'Spine_02', 'chest': 'Spine1_03', 'chest2': 'Spine2_04', 'neck': 'Neck_05', 'head': 'Head_06', 'thigh_L': 'LeftUpLeg', 'knee_L': 'LeftLeg', 'ankle_L': 'LeftFoot', 'toe_L': 'LeftToeBase', 'shoulder_L': 'LeftShoulder', 'arm_L': 'LeftArm', 'elbow_L': 'LeftForeArm', 'wrist_L': 'LeftHand', 'thigh_R': 'RightUpLeg', 'knee_R': 'RightLeg', 'ankle_R': 'RightFoot', 'toe_R': 'RightToeBase', 'shoulder_R': 'RightShoulder', 'arm_R': 'RightArm', 'elbow_R': 'RightForeArm', 'wrist_R': 'RightHand'}

def apply_run_pose(t, amp=1.0, lean=1.0, phase_i=0):
    reset_pose()
    pitch, yaw, roll = root_euler(t)
    yaw = (yaw - ROOT_MEAN[1]) * YAW_SIGN
    roll = (roll - ROOT_MEAN[2])
    pitch = (pitch - ROOT_MEAN[0])

    # ---- Pelvis: forward tilt + yaw/roll oscillation from RootQ
    hips_pitch = 24.0 * lean + pitch * 0.4 * amp
    set_rest_rot(HIPS, RZ(yaw * 0.40 * amp) @ RY(-roll * 0.15 * amp) @ RX(hips_pitch))

    # ---- Spine / chest: more lean + counter-twist (shoulders opposite the hips)
    sp_fb = (sample("Spine Front-Back", t) - MEANS["Spine Front-Back"]) * 40.0
    ch_fb = (sample("Chest Front-Back", t) - MEANS["Chest Front-Back"]) * 40.0
    sp_tw = (sample("Spine Twist Left-Right", t) - MEANS["Spine Twist Left-Right"]) * 40.0 * TWIST_SIGN
    ch_tw = (sample("Chest Twist Left-Right", t) - MEANS["Chest Twist Left-Right"]) * 40.0 * TWIST_SIGN
    sp_lr = (sample("Spine Left-Right", t) - MEANS["Spine Left-Right"]) * 40.0
    set_rest_rot("Spine_02", RZ(sp_tw * 0.6 * amp) @ RY(sp_lr * 0.08 * amp) @ RX(15.0 * lean + sp_fb * 0.5 * amp))
    set_rest_rot("Spine1_03", RZ(ch_tw * 0.6 * amp) @ RX(12.0 * lean + ch_fb * 0.5 * amp))
    set_rest_rot("Spine2_04", RX(9.0 * lean))  # rounded upper back ("encorvada")
    # Head keeps looking ahead: undo most of the lean and the torso twist
    torso_yaw = yaw * 0.40 * amp + (sp_tw + ch_tw) * 0.6 * amp
    hd_nod = (sample("Head Nod Down-Up", t) - MEANS["Head Nod Down-Up"]) * 30.0
    set_rest_rot("Neck_05", RZ(-torso_yaw * 0.4) @ RX(-20.0 * lean))
    set_rest_rot("Head_06", RZ(-torso_yaw * 0.4) @ RX(-26.0 * lean - hd_nod * 0.5 * amp))

    # ---- Legs (Unity defaults: Upper Leg F-B range [-90 fwd, +50 back], Lower Leg Stretch +-80)
    for side, sgn in (("Left", 1.0), ("Right", -1.0)):
        fb = sample(f"{side} Upper Leg Front-Back", t)
        io = sample(f"{side} Upper Leg In-Out", t) - mean_io[side]
        flex = (-fb * 95.0 if fb < 0 else -fb * 66.0) * amp        # + = thigh forward
        flex += hips_pitch * 0.85                                    # keep legs under the leaning pelvis
        set_rest_rot(f"{side}UpLeg", RY(-sgn * io * 18.0 * amp) @ RX(-flex))
        stretch = sample(f"{side} Lower Leg Stretch", t)
        bend = max(2.0, (1.0 - stretch) * 78.0) * (0.35 + 0.65 * amp)
        set_rest_rot(f"{side}Leg", RX(bend))
        foot = (sample(f"{side} Foot Up-Down", t) - 0.35) * 55.0 * amp  # + = toes down (push-off)
        set_rest_rot(f"{side}Foot", RX(foot))
        toes = sample(f"{side} Toes Up-Down", t) * 30.0 * amp
        set_rest_rot(f"{side}ToeBase", RX(-toes))

    # ---- Arms: lowered to the sides, pumping fwd/back opposite to the legs, elbows ~90 deg
    for side, sgn in (("Left", 1.0), ("Right", -1.0)):
        fb = sample(f"{side} Arm Front-Back", t) * ARM_SIGN          # < 0 = forward
        du = sample(f"{side} Arm Down-Up", t)
        swing = -fb * ARM_SWING * amp + ARM_BIAS * lean             # + = forward (+ lean compensation)
        down = 72.0 - du * 18.0 * amp
        inward = max(0.0, swing) * 0.25                              # hands cross a bit in front
        set_rest_rot(f"{side}Shoulder", RZ(-sgn * 12.0 * lean) @ RY(sgn * 6.0))  # shoulders rolled forward
        set_rest_rot(f"{side}Arm", RX(-swing) @ RZ(-sgn * inward) @ RY(sgn * down))
        fs = sample(f"{side} Forearm Stretch", t)
        elbow = (ELBOW + (1.0 - fs) * 26.0) * (0.55 + 0.45 * amp) + 25.0 * (1.0 - amp)
        if ELBOW_PUMP:   # sprinter: elbow closes when the arm comes forward, opens behind
            elbow += ELBOW_PUMP * max(-1.0, min(1.0, (swing - ARM_BIAS * lean) / max(1.0, ARM_SWING * 0.3)))
        set_rest_rot(f"{side}ForeArm", RZ(-sgn * elbow))
        set_rest_rot(f"{side}Hand", RY(sgn * 10.0))

    if SPRINT:
        sprint_body(phase_i, amp, lean)

    # ---- Tail streams backwards and whips with the stride
    ph = 2.0 * math.pi * phase_i / N_FRAMES
    for k, name in enumerate(TAIL_BONES):
        lift = (32.0 if k == 0 else 10.0) * lean
        wave = 9.0 * amp * math.sin(2.0 * ph - k * 0.9)       # 2 waves per stride (one per footfall)
        sway = 3.0 * amp * math.sin(ph - k * 0.9)
        if SPRINT:   # travelling waves, bigger toward the tip and with speed
            sway, wave = sprint_cycle.tail(phase_i / N_FRAMES, k, amp)
        set_rest_rot(name, RZ(sway) @ RX(lift + wave))
    # ---- Hair streams back (wind) and bounces with each footfall
    for names, d, side in HAIR_CHAINS:
        sgn_back = 1.0 if d.z < 0 else -1.0        # RX sign that moves this chain's tip toward +Y (back)
        for k, name in enumerate(names):
            lift = (26.0 if k == 0 else 9.0) * lean
            bounce = 6.0 * amp * math.sin(2.0 * ph - 0.8 - k * 0.8)
            flap = side * 4.0 * amp * math.sin(ph - k * 0.8)
            set_rest_rot(name, RZ(flap) @ RX(sgn_back * (lift + bounce)))
    bpy.context.view_layer.update()

mean_io = {s: sum(sample(f"{s} Upper Leg In-Out", t) for t in CYCLE) / len(CYCLE) for s in ("Left", "Right")}

def apply_idle_pose():
    """Standing-ready pose (grid & stopped): upright, arms relaxed at the sides."""
    reset_pose()
    set_rest_rot("Spine_02", RX(2.0))
    set_rest_rot("Spine1_03", RX(1.5))
    set_rest_rot("Head_06", RX(-2.0) @ RZ(4.0))
    set_rest_rot("LeftUpLeg", RY(-3.0) @ RX(2.0))
    set_rest_rot("RightUpLeg", RY(3.0) @ RX(-2.0))
    set_rest_rot("LeftLeg", RX(4.0))
    set_rest_rot("RightLeg", RX(4.0))
    for side, sgn in (("Left", 1.0), ("Right", -1.0)):
        set_rest_rot(f"{side}Shoulder", RY(sgn * 4.0))
        set_rest_rot(f"{side}Arm", RX(-6.0) @ RY(sgn * 78.0))
        set_rest_rot(f"{side}ForeArm", RZ(-sgn * 16.0))
        for f, sc in sprint_cycle.FINGER_SCALE.items():   # relaxed hands, half closed
            for k, c in enumerate(sprint_cycle.FINGER_CURL):
                set_rest_rot(FINGER("L" if side == "Left" else "R", f, k + 1), RY(sgn * c * sc * IDLE_CURL))
        for k, c in enumerate(sprint_cycle.THUMB_CURL):
            set_rest_rot(FINGER("L" if side == "Left" else "R", "Thumb", k + 1), RX(c * IDLE_CURL))
    for k, name in enumerate(TAIL_BONES):
        set_rest_rot(name, RX(6.0 if k == 0 else 2.0))
    bpy.context.view_layer.update()

# ---------------------------------------------------------------- 3. Bake
def eval_verts():
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for obj in meshes:
        eo = obj.evaluated_get(dg)
        me = eo.to_mesh()
        omw = eo.matrix_world
        out.append([tuple(omw @ v.co) for v in me.vertices])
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
# Keep the in-game size of v1: v1 normalised its frame 0 (height 1.4164) to 1.65 m while its idle was 1.4427.
REF_HEIGHT = idle_h * float(_P.get("ref_height_factor", 1.4164 / 1.4427))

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
    sprint_frames = bake_cycle(1.0, 1.0, 0.06)
    trot_frames = bake_cycle(0.5, 0.45, 0.02)
    wave_frames = bake_cycle(0.5, 0.45, 0.02, after=wave_pose)

# ---------------------------------------------------------------- 4. Previews (side strip + 3/4)
scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
scene.render.resolution_x = 360
scene.render.resolution_y = 432
scene.render.film_transparent = False
cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
scene.collection.objects.link(cam)
scene.camera = cam
cam.data.type = 'ORTHO'

apply_idle_pose()
pts = [obj.matrix_world @ Vector(b) for obj in meshes for b in obj.bound_box]
c = sum(pts, Vector()) / len(pts)
h_span = max(p.z for p in pts) - min(p.z for p in pts)
cam.data.ortho_scale = h_span * 1.25
base_loc = arm.location.copy()

def render_view(path, view):
    if view == "side":      # camera on Haru's right (-X), looking +X: forward (-Y) is screen-left... use +X side
        cam.location = (c.x + h_span * 3, c.y, c.z)
    elif view == "front":
        cam.location = (c.x, c.y - h_span * 3, c.z + h_span * 0.2)
    else:                   # 3/4 front-right
        cam.location = (c.x + h_span * 2.1, c.y - h_span * 2.1, c.z + h_span * 0.3)
    cam.rotation_euler = (c - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)

prev_frames = list(range(N_FRAMES)) if os.environ.get("PREVIEW_ALL") == "1" else [0, 6, 12, 18, 24, 30]
for amp, lean, tag in ((1.0, 1.0, "run"), (0.5, 0.45, "trot")):
    for fi in prev_frames:
        apply_run_pose(sample_times[fi], amp=amp, lean=lean, phase_i=fi)
        _pb = arm.pose.bones
        def _p(n): return arm.matrix_world @ _pb[find_bone_name(n)].head
        _hip, _neck = _p("Hips"), _p("Neck_05")
        _v = _neck - _hip
        _lean = math.degrees(math.atan2(-_v.y, _v.z))
        _th = _p("LeftLeg") - _p("LeftUpLeg"); _thl = math.degrees(math.atan2(-_th.y, -_th.z))
        _ua = _p("LeftForeArm") - _p("LeftArm"); _ual = math.degrees(math.atan2(-_ua.y, -_ua.z))
        print(f"[dbg] {tag} f{fi}: torso_lean_fwd={_lean:+.1f} Lthigh_fwd={_thl:+.1f} Luparm_fwd={_ual:+.1f}")
        render_view(OUT_PREV.replace(".png", f"_{tag}_side_f{fi}.png"), "side")
        if fi in (0, 18) and tag == "run":
            render_view(OUT_PREV.replace(".png", f"_{tag}_34_f{fi}.png"), "34")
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
        sprint_frames = bake_cycle(1.0, 1.0, 0.06)
        trot_frames = bake_cycle(0.5, 0.45, 0.02)
    preview_seq.run(meshes, sprint_frames, trot_frames, idle_frame,
                    lambda path: render_view(path, "side"), OUT_PREV)
    apply_idle_pose()

if PREVIEW_ONLY:
    raise SystemExit(0)

# ---------------------------------------------------------------- 5. Export frame 0 GLB + frames JSON
apply_run_pose(sample_times[0], amp=1.0, lean=1.0, phase_i=0)
f0_dz = GROUND - min_z(eval_verts()) + 0.06 * (sprint_cycle.air(0.0) if SPRINT else (sample("RootT.y", sample_times[0]) - RY_MIN) / max(1e-6, RY_MAX - RY_MIN))
bpy.ops.object.mode_set(mode='OBJECT')
for obj in meshes:
    bpy.context.view_layer.objects.active = obj
    for mod in list(obj.modifiers):
        if mod.type == 'ARMATURE':
            bpy.ops.object.modifier_apply(modifier=mod.name)
bpy.data.objects.remove(arm, do_unlink=True)
for obj in meshes:  # match json frame 0 exactly (same ground shift)
    obj.location.z += f0_dz

bpy.ops.export_scene.gltf(filepath=OUT_GLB, export_format='GLB', export_apply=True,
                          export_animations=False, export_skins=False)

with open(OUT_RUN, "w") as f:
    json.dump({"frames": sprint_frames, "trot": trot_frames, "wave": wave_frames, "idle": idle_frame,
               "ground_z": GROUND, "ref_height": REF_HEIGHT, "version": 2}, f)
print(f"[bake_uma_unity_run v2] {len(sprint_frames)} sprint + {len(trot_frames)} trot + idle; "
      f"ground={GROUND:.4f} ref_h={REF_HEIGHT:.4f}")

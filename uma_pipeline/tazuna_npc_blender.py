"""Tazuna Hayakawa as the race-start flag girl (Blender part, 2026-12-07).

The flag girl (FLAG_GIRL_MODEL_5/7/8/9[_RADIO_RIG|_FLARES], ZZDATA6 scene bundles) is a skinned mesh
in an A-pose (arms ~35 deg below horizontal, Z up, -Y forward, ~1.77 m). This script puts Tazuna in
the same pose and size and exports decimated versions for tazuna_npc.py (which transfers the girl's
skin weights and writes the bundles).

    blender -b --python uma_pipeline/tazuna_npc_blender.py
Env: TAZUNA_GLB (default Modelos/tazuna_hayakawa.glb), TAZUNA_OUT (default Modelos_Opt/tazuna_npc.json)
Output JSON: {"images": n, "levels": {"<tris>": {"v": [[x,y,z,u,v,img],...], "t": [[a,b,c],...]}}}
"""
import json
import math
import os
import re
import bpy
from mathutils import Matrix

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLB = os.environ.get("TAZUNA_GLB", os.path.join(ROOT, "Modelos", "tazuna_hayakawa.glb"))
OUT = os.environ.get("TAZUNA_OUT", os.path.join(ROOT, "Modelos_Opt", "tazuna_npc.json"))
ARM_DOWN = float(os.environ.get("TAZUNA_ARM_DOWN", "37"))     # degrees below horizontal (girl: ~35)
HEIGHT = float(os.environ.get("TAZUNA_HEIGHT", "1.74"))        # top of the hair (girl with heels: 1.77)
LEVELS = [int(x) for x in os.environ.get("TAZUNA_LEVELS", "1250,1400,1550,1700,1850,2000,2150,2300,2450,2600,2900,3200").split(",")]
FACE_SHARE = 0.20
DROP = ("mtl_bdy9001_00.001",)
IMG_OF = {"mtl_bdy9001_00": 0, "mtl_chr9001_00_face": 1, "mtl_chr9001_00_face.001": 1,
          "mtl_chr9001_00_eye": 2, "mtl_chr9001_00_hair": 3, "mtl_chr9001_00_mayu": 1}

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=GLB)
arm = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]
for o in list(bpy.data.objects):
    if o.type == 'MESH' and ('icosphere' in o.name.lower() or len(o.data.vertices) < 10):
        bpy.data.objects.remove(o, do_unlink=True)


def mat_name(o):
    return (o.data.materials[0].name if o.data.materials and o.data.materials[0] else "")


for o in list(bpy.data.objects):
    if o.type == 'MESH' and mat_name(o) in DROP:
        bpy.data.objects.remove(o, do_unlink=True)
meshes = [o for o in bpy.data.objects if o.type == 'MESH']

# bind pose -> rest pose (as bake_cygames apply_pose)
for o in meshes:
    mods = [m for m in o.modifiers if m.type == 'ARMATURE']
    bpy.context.view_layer.objects.active = o
    for m in mods:
        bpy.ops.object.modifier_apply(modifier=m.name)
    nm = o.modifiers.new("Armature", 'ARMATURE')
    nm.object = arm
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='POSE')
bpy.ops.pose.select_all(action='SELECT')
bpy.ops.pose.armature_apply(selected=False)
ARM_ROT = arm.matrix_world.to_quaternion().to_matrix()


def bone(base):
    rx = re.compile(re.escape(base) + r"_\d+$")
    for b in arm.data.bones:
        if rx.match(b.name):
            return b.name
    return None


def set_rot(base, R):
    """Turn a bone by R (world axes) about its head."""
    pb = arm.pose.bones[bone(base)]
    Mw = arm.matrix_world
    h = Mw @ pb.head
    W = Matrix.Translation(h) @ R.to_4x4() @ Matrix.Translation(-h) @ Mw @ pb.matrix
    pb.matrix = Mw.inverted() @ W
    bpy.context.view_layer.update()
    print(f"[tazuna] {pb.name}: head {tuple(round(c, 3) for c in h)} tail now {tuple(round(c, 3) for c in Mw @ pb.tail)}")


# arms down: +X arm turns about +Y (forward axis -Y): RY(+a) sends +X to -Z
set_rot("Arm_L", Matrix.Rotation(math.radians(ARM_DOWN), 3, 'Y'))
set_rot("Arm_R", Matrix.Rotation(math.radians(-ARM_DOWN), 3, 'Y'))
bpy.ops.object.mode_set(mode='OBJECT')
bpy.context.view_layer.update()

# freeze the pose into the meshes
for o in meshes:
    bpy.context.view_layer.objects.active = o
    for m in [m for m in o.modifiers if m.type == 'ARMATURE']:
        bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.remove_doubles(threshold=0.0005)
    bpy.ops.object.mode_set(mode='OBJECT')

# world positions and size
zs = []
for o in meshes:
    mw = o.matrix_world
    zs += [(mw @ v.co).z for v in o.data.vertices]
z0, z1 = min(zs), max(zs)
for o in meshes:
    if 'bdy' in mat_name(o):
        ws = [o.matrix_world @ v.co for v in o.data.vertices]
        print("[tazuna] hand tips", [tuple(round(c, 3) for c in max(ws, key=lambda p: s * p.x)) for s in (1, -1)])
SCALE = HEIGHT / (z1 - z0)
print(f"[tazuna] height {z1 - z0:.3f} m -> scale {SCALE:.4f}")

KEEP = ('eye', 'mayu')
PUSH = {2: 0.0018}   # eyes a bit forward (-Y) so they stay in front of the face skin (as bake_cygames)
out = {"images": 4, "levels": {}, "scale": SCALE, "arm_down": ARM_DOWN}
for target in LEVELS:
    copies = []
    for o in meshes:
        c = o.copy()
        c.data = o.data.copy()
        bpy.context.collection.objects.link(c)
        copies.append((o, c))
    fixed = sum(len(c.data.polygons) for o, c in copies if any(k in mat_name(o) for k in KEEP) or len(c.data.polygons) <= 40)
    face = [c for o, c in copies if 'face' in mat_name(o) and len(c.data.polygons) > 40]
    rest = [c for o, c in copies if c not in face and not (any(k in mat_name(o) for k in KEEP) or len(c.data.polygons) <= 40)]
    face_t = int(target * FACE_SHARE)
    ratio = min(1.0, (target - fixed - face_t) / max(1, sum(len(c.data.polygons) for c in rest)))
    for c in face + rest:
        r = min(1.0, face_t / len(c.data.polygons)) if c in face else ratio
        bpy.context.view_layer.objects.active = c
        md = c.modifiers.new("Decimate", 'DECIMATE')
        md.ratio = r
        bpy.ops.object.modifier_apply(modifier=md.name)
    V, T, vmap = [], [], {}
    for o, c in copies:
        img = IMG_OF.get(mat_name(o), 0)
        me = c.data
        me.calc_loop_triangles()
        uvl = me.uv_layers.active.data
        mw = c.matrix_world
        for lt in me.loop_triangles:
            tri = []
            for li in lt.loops:
                vi = me.loops[li].vertex_index
                u, v = uvl[li].uv
                key = (c.name, vi, round(u, 5), round(v, 5))
                if key not in vmap:
                    p = mw @ me.vertices[vi].co
                    vmap[key] = len(V)
                    V.append([round((p.x) * SCALE, 5), round(p.y * SCALE - PUSH.get(img, 0.0), 5), round((p.z - z0) * SCALE, 5),
                              round(u, 5), round(1.0 - v, 5), img])
                tri.append(vmap[key])
            T.append(tri)
    out["levels"][str(target)] = {"v": V, "t": T}
    print(f"[tazuna] level {target}: {len(T)} tris {len(V)} verts")
    for o, c in copies:
        bpy.data.objects.remove(c, do_unlink=True)
json.dump(out, open(OUT, "w"))
print("[tazuna] wrote", OUT)

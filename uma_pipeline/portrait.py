"""Blender: head-and-shoulders portrait of an Uma for the car select screen (uma_build.py step "logo").

Run: blender -b -P portrait.py  with UMA_BAKE_CONFIG = config json path, UMA_PORTRAIT_OUT = png path.
Optional: UMA_PORTRAIT_DIRS = "front" (default) / "all" (renders -Y, +Y, -X, +X to pick a "view").
Config keys used: model, drop_materials (bake_params), portrait {view, zoom, up, side, yaw}.
Flat-lit texture colour (Workbench), transparent background, 512x256 (2:1 like the logo slot).
"""
import json
import math
import os

import bpy
from mathutils import Vector

CFG = json.load(open(os.environ["UMA_BAKE_CONFIG"], encoding="utf-8"))
NFS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ["UMA_PORTRAIT_OUT"]
P = CFG.get("portrait", {})
BP = CFG.get("bake_params", {})

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.join(NFS, CFG["model"]))
for o in list(bpy.data.objects):
    if o.type == 'MESH' and ('icosphere' in o.name.lower() or len(o.data.vertices) < 10
                             or len(o.data.materials) == 0):
        bpy.data.objects.remove(o, do_unlink=True)
drop = [m.lower() for m in BP.get("drop_materials", [])]
for o in list(bpy.data.objects):
    if o.type == 'MESH' and o.data.materials and o.data.materials[0] \
            and o.data.materials[0].name.lower() in drop:
        bpy.data.objects.remove(o, do_unlink=True)

dg = bpy.context.evaluated_depsgraph_get()
pts = []
for o in bpy.data.objects:
    if o.type != 'MESH':
        continue
    e = o.evaluated_get(dg)
    m = e.to_mesh()
    mw = o.matrix_world
    pts += [mw @ v.co for v in m.vertices]
    e.to_mesh_clear()
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
H = hi.z - lo.z

head = None
for a in bpy.data.objects:
    if a.type != 'ARMATURE':
        continue
    for pb in a.pose.bones:
        n = pb.name.lower()
        if n == "head" or n.startswith("head_") or n.endswith(":head") or n == "head_06":
            head = a.matrix_world @ pb.head
            break
if head is None:
    head = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, hi.z - 0.1 * H))
print(f"[portrait] H={H:.3f} head={tuple(round(c, 3) for c in head)} bbox {tuple(lo)} {tuple(hi)}")

scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'FLAT'
scene.display.shading.color_type = 'TEXTURE'
scene.display.render_aa = '16'
scene.render.film_transparent = True
scene.render.resolution_x = 512
scene.render.resolution_y = 256
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
scene.view_settings.view_transform = 'Standard'

cam_data = bpy.data.cameras.new("cam")
cam_data.type = 'ORTHO'
cam_data.ortho_scale = H * 0.33 / P.get("zoom", 1.0)
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam

VIEWS = {"-Y": Vector((0, -1, 0)), "+Y": Vector((0, 1, 0)), "-X": Vector((-1, 0, 0)), "+X": Vector((1, 0, 0))}
dirs = list(VIEWS) if os.environ.get("UMA_PORTRAIT_DIRS") == "all" else [P.get("view", "-Y")]
for dname in dirs:
    d = VIEWS[dname].copy()
    yaw = math.radians(P.get("yaw", 0.0))          # turn the camera a little for a 3/4 view
    d = Vector((d.x * math.cos(yaw) - d.y * math.sin(yaw), d.x * math.sin(yaw) + d.y * math.cos(yaw), 0))
    side = Vector((-d.y, d.x, 0))
    target = head + Vector((0, 0, H * P.get("up", 0.045))) + side * H * P.get("side", 0.0)
    cam.location = target + d * H * 2.0
    cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    cam_data.clip_end = H * 10
    out = OUT if len(dirs) == 1 else OUT.replace(".png", f"_{dname.replace('+', 'p').replace('-', 'm')}.png")
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print(f"[portrait] wrote {out}")

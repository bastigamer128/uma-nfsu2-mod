"""Generate the C side of the Uma table from umas/*.json (step "gen" of uma_build.py).

nfsu2-sw\\xboxrecomp\\src\\nv2a_gl\\uma_table.h   g_uma_defs[UMA_COUNT]: car, vertex tag range, voices,
                                                 CarTypeInfo patch (hitbox + camera). Included by
                                                 nv2a_gl.c, uma_audio.c and recomp_manual.c.
nfsu2-sw\\xboxrecomp\\src\\nv2a_gl\\uma_frames.h  g_uma_frames[UMA_COUNT]: pointers into each
                                                 uma_frames_<id>.h (written by the patch step).
                                                 Included by nv2a_gl.c only (the tables are big).
The index of an Uma in both tables is its "index" in the config (= the tag base of its vertices).
"""
import os

from common import NV2A_DIR

# CarTypeInfo (MEM32(0x45AF88) + id * 0x890) offsets patched in RAM by nv2a_gl.c
CTI_LENGTH, CTI_WIDTH, CTI_HEIGHT, CTI_RADIUS = 0x224, 0x228, 0x22C, 0x270
CTI_WHEEL0, CTI_WHEEL_STRIDE = 0x120, 0x30          # wheel i: x +0, y +4, third value +0x1C
CTI_CAMERAS = (0x754, 0x764, 0x774, 0x7B4, 0x7C4, 0x7D4)  # bumper, driver, hood (+ alt): y +0, z +4
MAX_CTI = 64

# CarTypeInfo physics fields (offsets checked against the original GLOBALB.LZC records, chunk 0x34600:
# e.g. MIATA mass 1.04, 3.87 x 1.65 x 1.21 m, tyres 12 deg / mu 1.65-1.45; same layout as the PC game)
CTI_MASS = 0x220                    # tonnes
CTI_INERTIA = (0x230, 0x244, 0x258)  # diagonal of the 4x4 inertia matrix
CTI_YAW_INERTIA = 0x270             # yaw inertia scale (hitbox "radius" in the old configs)
CTI_TYRE = (0x1E0, 0x200)           # front, rear: +0 max slip angle (deg), +0xC static mu, +0x10 dynamic mu
CTI_STEER_RATE, CTI_BRAKE, CTI_HANDBRAKE = 0x380, 0x384, 0x388
CTI_DRIFT_RECOVERY = 0x394          # rear grip that pulls the car out of a slide
CTI_FINAL_DRIVE = (0x2C8, 0x2CC)
_GLOBALB = None


def original_record(car):
    """The car's untouched CarTypeInfo (0x890 B) from backup_orig\\GLOBALB.LZC (cached in build_switch\\)."""
    global _GLOBALB
    import struct
    from common import NFS
    from build_uma_car import xbe_jdlz_exact
    if _GLOBALB is None:
        cache = os.path.join(NFS, "build_switch", "GLOBALB.BIN")
        if not os.path.exists(cache):
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            with open(cache, "wb") as f:
                f.write(xbe_jdlz_exact(open(os.path.join(NFS, "backup_orig", "GLOBALB.LZC"), "rb").read()))
        _GLOBALB = open(cache, "rb").read()
    g = _GLOBALB
    off = g.find(struct.pack("<II", 0x34600, 0x189E8))
    assert off >= 0, "CarTypeInfo chunk not found in GLOBALB"
    p = off + 8
    while g[p] == 0x11:
        p += 1
    for i in range(0x189E0 // 0x890):
        r = g[p + i * 0x890: p + (i + 1) * 0x890]
        if r[:len(car) + 1] == car.encode() + b"\0":
            return r
    raise SystemExit(f"{car} not in GLOBALB CarTypeInfo")


def cti_patch(cfg):
    import struct
    orig = original_record(cfg["car"])
    f = lambda o: struct.unpack_from("<f", orig, o)[0]
    hb = cfg["hitbox"]
    out = [(CTI_LENGTH, hb["length"]), (CTI_WIDTH, hb["width"]), (CTI_HEIGHT, hb["height"])]
    if "radius" in hb:
        out.append((CTI_RADIUS, hb["radius"]))
    assert len(hb["wheels"]) == 4
    for i, (x, y, w) in enumerate(hb["wheels"]):
        base = CTI_WHEEL0 + i * CTI_WHEEL_STRIDE
        out += [(base, x), (base + 4, y), (base + 0x1C, w)]
    cam = cfg.get("camera")
    if cam:
        for off in CTI_CAMERAS:
            out += [(off, cam["y"]), (off + 4, cam["z"])]
    ph = cfg.get("physics", {})
    if "mass" in ph:
        out.append((CTI_MASS, ph["mass"]))
    if "inertia_scale" in ph:
        out += [(o, f(o) * ph["inertia_scale"]) for o in CTI_INERTIA]
    if "yaw_inertia" in ph:
        out.append((CTI_YAW_INERTIA, ph["yaw_inertia"]))
    for t in CTI_TYRE:
        if "tyre_slip_deg" in ph:
            out.append((t, ph["tyre_slip_deg"]))
        if "tyre_grip_scale" in ph:
            out += [(t + 0xC, f(t + 0xC) * ph["tyre_grip_scale"]), (t + 0x10, f(t + 0x10) * ph["tyre_grip_scale"])]
    for key, off in (("steering_rate", CTI_STEER_RATE), ("brake", CTI_BRAKE), ("handbrake", CTI_HANDBRAKE),
                     ("drift_recovery", CTI_DRIFT_RECOVERY)):
        if key in ph:
            out.append((off, ph[key]))
    if "final_drive_scale" in ph:
        out += [(o, f(o) * ph["final_drive_scale"]) for o in CTI_FINAL_DRIVE]
    for k, v in ph.get("raw", {}).items():   # {"0x39C": 12.0}: any other float of the record
        out.append((int(k, 16), v))
    offs = [o for o, _ in out]
    assert len(set(offs)) == len(offs), f"{cfg['id']}: CarTypeInfo offset patched twice"
    assert len(out) <= MAX_CTI
    print(f"  {cfg['id']} ({cfg['car']}) CarTypeInfo:", ", ".join(f"+0x{o:03X} {f(o):.4g}->{v:.4g}" for o, v in out))
    return out


def cfloat(v):
    s = repr(float(v))
    return s + "f"


def cstr(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_if_changed(path, text):
    if os.path.exists(path) and open(path, encoding="utf-8").read() == text:
        return False
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return True


def run(cfgs):
    n = len(cfgs)
    t = []
    t.append("/* GENERATED by NFS uma\\uma_build.py from the umas/<id>.json files -- do not edit.\n"
             " * One entry per Uma; the index is the Uma id used everywhere in C (g_uma_active_id,\n"
             " * g_uma_player_model, ...) and the base of her vertex tags (normal.x = 0.001 + 0.01 * id). */\n")
    t.append("#pragma once\n#include <stdint.h>\n\n")
    t.append(f"#define UMA_COUNT {n}\n#define UMA_MAX_CTI {MAX_CTI}\n\n")
    # Stride phases (fraction of the baked cycle) where the trot's legs pass each other: nv2a_gl.c only
    # settles into the idle pose there and starts the first step from there (sprint_cycle.stop_phases).
    import sprint_cycle
    s0, s1 = sprint_cycle.stop_phases(0.5)
    t.append(f"#define UMA_STOP_PHASE0 {s0:.4f}f\n#define UMA_STOP_PHASE1 {s1:.4f}f\n\n")
    t.append("typedef struct UmaCtiPatch { uint16_t off; float v; } UmaCtiPatch;\n\n")
    t.append("typedef struct UmaDef {\n"
             "    const char *id;          /* uma_tex/<id>.utex, debug log */\n"
             "    const char *name;\n"
             "    const char *car;         /* CarTypeInfo name, e.g. \"MIATA\" */\n"
             "    float tag_base;          /* normal.x of vertex id 0 */\n"
             "    float tag_lo, tag_hi;    /* a vertex is hers when normal.x is in [tag_lo, tag_hi] */\n"
             "    const char *greet_wav;   /* uma_sfx/ */\n"
             "    const char *run_wav;\n"
             "    int n_cti;               /* CarTypeInfo patch in RAM: hitbox, wheels, cameras */\n"
             "    UmaCtiPatch cti[UMA_MAX_CTI];\n"
             "} UmaDef;\n\n")
    # Name hashes of every part of each Uma's car (its own GEOMETRY.BIN): models drawn on an Uma car with
    # another name (rivals' aftermarket rims, tyres, ...) are skipped by recomp_manual.c uma_part_ok().
    import re
    from common import car_file, bin_hash
    t.append("/* Sorted bStringHash of every <CAR>_* name in the car's GEOMETRY.BIN, per Uma. */\n")
    for c in cfgs:
        # Only the parts that carry the Uma (config parts, all four LODs): rivals' random mirrors,
        # spoilers, kits... of the same car are skipped too.
        hs = sorted({bin_hash(p[:-1] + lod) for p in c["parts"] for lod in "ABCD"})
        t.append(f"static const uint32_t g_uma_parts_{c['id']}[{len(hs)}] __attribute__((unused)) = {{\n")
        for k in range(0, len(hs), 8):
            t.append("    " + ", ".join(f"0x{h:08X}u" for h in hs[k:k + 8]) + ",\n")
        t.append("};\n")
    t.append("static const uint32_t *const g_uma_parts[UMA_COUNT] __attribute__((unused)) = { "
             + ", ".join(f"g_uma_parts_{c['id']}" for c in cfgs) + " };\n")
    t.append("static const int g_uma_parts_n[UMA_COUNT] __attribute__((unused)) = { "
             + ", ".join(f"(int)(sizeof g_uma_parts_{c['id']} / 4)" for c in cfgs) + " };\n\n")
    t.append("static const UmaDef g_uma_defs[UMA_COUNT] = {\n")
    for c in cfgs:
        base = 0.001 + 0.01 * c["index"]
        patch = cti_patch(c)
        v = c.get("voices", {})
        greet = cstr(v["greet"]["wav"]) if "greet" in v else "0"
        runw = cstr(v["run"]["wav"]) if "run" in v else "0"
        t.append(f"    {{ {cstr(c['id'])}, {cstr(c['name'])}, {cstr(c['car'])},\n")
        t.append(f"      {base:.3f}f, {base - 0.00005:.5f}f, {base + 0.0091:.5f}f,\n")
        t.append(f"      {greet}, {runw},\n")
        t.append(f"      {len(patch)}, {{\n")
        for off, val in patch:
            t.append(f"        {{ 0x{off:03X}, {cfloat(val)} }},\n")
        t.append("      } },\n")
    t.append("};\n")
    ch1 = write_if_changed(os.path.join(NV2A_DIR, "uma_table.h"), "".join(t))

    f = []
    f.append("/* GENERATED by NFS uma\\uma_build.py from the umas/<id>.json files -- do not edit.\n"
             " * Baked vertex positions of every Uma (uma_frames_<id>.h, from the patch step).\n"
             " * Include from uma_render.c only (shared by the GL and Vulkan renderers). */\n")
    f.append('#pragma once\n#include "uma_table.h"\n')
    for c in cfgs:
        f.append(f'#include "uma_frames_{c["id"]}.h"\n')
    f.append("\ntypedef struct UmaFrames {\n"
             "    int frames, verts;\n"
             "    const float *run;   /* [frames][verts][3] sprint */\n"
             "    const float *trot;  /* [frames][verts][3] */\n"
             "    const float *idle;  /* [verts][3] */\n"
             "    int ntris;\n"
             "    const uint16_t *tris; /* [ntris][3] vertex ids, outward winding (lighting normals) */\n"
             "    const uint8_t *flags; /* [verts] cel shading: 1 no shadow tone (face), 2 no outline (eyes, brows) */\n"
             "    int nwave;            /* victory wave: vertices that differ from the trot */\n"
             "    const uint16_t *wave_vids; /* [nwave] */\n"
             "    const float *wave;    /* [frames][nwave][3] */\n"
             "} UmaFrames;\n\n")
    f.append("static const UmaFrames g_uma_frames[UMA_COUNT] = {\n")
    for c in cfgs:
        i, U = c["id"], c["id"].upper()
        f.append(f"    {{ UMA_{U}_FRAMES, UMA_{U}_VERTS, &g_uma_{i}_run_pos[0][0][0], &g_uma_{i}_trot_pos[0][0][0],"
                 f" &g_uma_{i}_idle_pos[0][0], UMA_{U}_TRIS, &g_uma_{i}_tris[0][0], g_uma_{i}_flags,"
                 f" UMA_{U}_NWAVE, g_uma_{i}_wave_vids, &g_uma_{i}_wave_pos[0][0][0] }},\n")
    f.append("};\n")
    ch2 = write_if_changed(os.path.join(NV2A_DIR, "uma_frames.h"), "".join(f))
    for c in cfgs:
        assert os.path.exists(c["header"]), f"{c['header']} missing: run the patch step for {c['id']}"
    print(f"  uma_table.h {'updated' if ch1 else 'unchanged'}, uma_frames.h {'updated' if ch2 else 'unchanged'}"
          f" ({n} Umas: {', '.join(c['id'] for c in cfgs)})")

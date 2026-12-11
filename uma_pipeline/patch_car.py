"""Put an Uma into her car's GEOMETRY.BIN / TEXTURES.BIN inside ZZDATA (step "patch" of uma_build.py).

Generic version of the old patch_uma_full_inplace.py (Haru/MIATA) and patch_agnes_focus_inplace.py
(Agnes/FOCUS); everything that differed between them comes from umas/<id>.json:
  * car, parts that receive the triangles (in order), atlas texture (hash + how its TextureInfo is built),
    shadow textures to blank, Uma index (vertex tag base nx = 0.001 + 0.01 * index).
  * Sectors and sizes come from the original ZDIR (CARS\\<car>\\GEOMETRY.BIN / TEXTURES.BIN).
Reads the car's ORIGINAL files (extracted\\<car>\\, idempotent) and writes:
  * ZZDATA<n>.BIN in place (bytes it replaces are kept in backup_orig\\zz_regions\\ first),
  * nfsu2-sw\\xboxrecomp\\src\\nv2a_gl\\uma_frames_<id>.h (run/trot/idle positions per tagged vertex).
Then verifies what is on disk: regions read back, every recompressed texture through the model of the
game's JDLZ decoder (sub_0017D210), the GEOMETRY chunk tree, ZDIR untouched, vertex mapping exact.
"""
import json
import os
import struct

from PIL import Image

from common import H, NV2A_DIR, OPT_DIR, ZDIR_ORIG, GAME_DIR, EXTRACTED, car_file, zdir_entry, zz_path, \
    texture_table, backup_region, copy_if_changed
from build_uma_car import load_glb, encode_dxt1_block, jdlz_compress_fast, xbe_jdlz_exact, jdlz_game_decode, \
    make_chunk, make_aligned_chunk

MATTE_SHADER_HASH = 0x0FEDEE40   # Clean matte shader (NO silver chrome reflection!)
Z_GROUND_OFFSET = -0.28          # Lower feet onto the asphalt
TI_SIZE = 0xB8                   # TextureInfo at the end of every texture


def build_atlas_128x128(images: list[Image.Image], used_img_idxs: list[int], preview_path=None):
    atlas = Image.new("RGBA", (128, 128), (255, 200, 220, 255))
    uv_boxes = {}
    xs = [(0, 42), (42, 84), (84, 128)]
    ys = [(0, 64), (64, 128)]
    for slot, img_idx in enumerate(used_img_idxs):
        col = slot % 3
        row = slot // 3
        x0, x1 = xs[col]
        y0, y1 = ys[row]
        tile = images[img_idx].convert("RGBA").resize((x1 - x0, y1 - y0), Image.Resampling.BILINEAR)
        atlas.paste(tile, (x0, y0))
        uv_boxes[img_idx] = ((x0 + 1) / 128.0, (y0 + 1) / 128.0, (x1 - 1) / 128.0, (y1 - 1) / 128.0)
    if preview_path:
        atlas.save(preview_path)
    return atlas, uv_boxes


def encode_dxt1_mipmaps_128x128(atlas: Image.Image) -> bytes:
    out = bytearray()
    for dim in (128, 64, 32, 16, 8, 4):
        lvl = atlas.resize((dim, dim), Image.Resampling.BILINEAR)
        px = lvl.load()
        for by in range(0, dim, 4):
            for bx in range(0, dim, 4):
                block = [px[bx + dx, by + dy] for dy in range(4) for dx in range(4)]
                out.extend(encode_dxt1_block(block))
    while len(out) % 32 != 0:
        out.append(0)
    return bytes(out)


def remap_uvs(verts, box):
    u0, v0, u1, v1 = box
    du, dv = u1 - u0, v1 - v0
    out = []
    for (x, y, z, u, v, nx, ny, nz) in verts:
        uu = u % 1.0
        vv = v % 1.0
        zz = z + Z_GROUND_OFFSET
        # (old body-part tags; tag_v() below replaces them with the vertex id tags)
        if x < -0.09 and zz < 0.65:
            tag = 0.006
        elif zz < 0.52 and y > 0.015:
            tag = 0.002
        elif zz < 0.52 and y < -0.015:
            tag = 0.003
        elif 0.50 <= zz <= 1.08 and y > 0.14:
            tag = 0.004
        elif 0.50 <= zz <= 1.08 and y < -0.14:
            tag = 0.005
        else:
            tag = 0.001
        out.append((x, y, zz, u0 + uu * du, v0 + vv * dv, tag, 0.0, 1.0))
    return out


def patch_solid_obj_inplace(geom: bytearray, obj_off: int, verts, idxs, tex_hash: int | None,
                            shrink_bbox: bool = False, hide_markers: set | None = None, bbox=None,
                            src=None, src_off=None):
    """Rewrite the part chunk at obj_off. Its identity (header 0x134011 with the name hash, texture and
    shader lists, markers) comes from the chunk at src_off of src (default: itself); a different one
    moves a part into another part's (bigger) storage, see "borrow" in run()."""
    orig_cid, orig_csz = struct.unpack_from("<II", geom, obj_off)
    assert orig_cid == 0x80134010
    if src is None:
        src, src_off = geom, obj_off
    s_cid, s_csz = struct.unpack_from("<II", src, src_off)
    assert s_cid == 0x80134010

    sub = src_off + 8
    sub_end = src_off + 8 + s_csz
    kept_subs = bytearray()
    cur_p = obj_off + 8
    while sub < sub_end:
        sid, ssz = struct.unpack_from("<II", src, sub)
        if sid in (0x00134011, 0x00134012, 0x00134013, 0x0013401A):
            chk = bytearray(src[sub:sub + 8 + ssz])
            if sid == 0x00134011 and bbox is not None and ssz >= 0x40:
                # The part's bounding box = the Uma's (all animation frames): the game sizes the car's
                # ground shadow and culling from the parts' boxes (a car-sized dark patch under the Uma).
                (x0, y0, z0), (x1, y1, z1) = bbox
                struct.pack_into("<4f", chk, 8 + 0x20, x0, y0, z0, 0.0)
                struct.pack_into("<4f", chk, 8 + 0x30, x1, y1, z1, 0.0)
            elif sid == 0x00134011 and shrink_bbox and ssz >= 0x40:
                # Shrink wheel BBoxMin/BBoxMax to 0.1 mm so procedural _WHEEL_INNER_MASK disc vanishes!
                struct.pack_into("<4f", chk, 8 + 0x20, -0.0001, -0.0001, -0.0001, 0.0)
                struct.pack_into("<4f", chk, 8 + 0x30,  0.0001,  0.0001,  0.0001, 0.0)
            elif sid == 0x00134012 and tex_hash is not None and ssz >= 8:
                for k in range(0, ssz, 8):
                    struct.pack_into("<I", chk, 8 + k, tex_hash)
            elif sid == 0x00134013 and tex_hash is not None and ssz >= 8:
                for k in range(0, ssz, 8):
                    struct.pack_into("<I", chk, 8 + k, MATTE_SHADER_HASH)
            elif sid == 0x0013401A and hide_markers:
                # Collapse matching PositionMarker 4x4 matrices (REAR_LICENSE_PLATE, wheel inner marker)
                p = 8
                while p < len(chk) and chk[p] == 0x11:
                    p += 1
                while p + 80 <= len(chk):
                    mh = struct.unpack_from("<I", chk, p)[0]
                    if mh in hide_markers or "*" in hide_markers:
                        struct.pack_into("<16f", chk, p + 16,
                                         0.0, 0.0, 0.0, 0.0,
                                         0.0, 0.0, 0.0, 0.0,
                                         0.0, 0.0, 0.0, 0.0,
                                         0.0, 0.0, -50.0, 1.0)
                    p += 80
            kept_subs.extend(chk)
            cur_p += len(chk)
        sub += 8 + ssz

    vb = b"".join(struct.pack("<8f", *v) for v in verts)
    ib = b"".join(struct.pack("<H", idx) for idx in idxs)
    if len(ib) % 4 != 0:
        ib += b"\x00\x00"

    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]

    b00_raw = bytearray(52)
    struct.pack_into("<3I", b00_raw, 0, 0x0F, (len(verts) << 16) | 0x4180, 0x00200001)

    b02_raw = bytearray(64)
    struct.pack_into("<6f", b02_raw, 0, min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))
    struct.pack_into("<4I", b02_raw, 24, len(idxs), 0, 0x4080, 0)

    m_off = cur_p + 8
    c_b00 = make_aligned_chunk(0x00134B00, m_off, 0x10, bytes(b00_raw)); m_off += len(c_b00)
    c_b01 = make_aligned_chunk(0x00134B01, m_off, 0x80, vb); m_off += len(c_b01)
    c_b02 = make_aligned_chunk(0x00134B02, m_off, 0x10, bytes(b02_raw)); m_off += len(c_b02)
    c_b03 = make_aligned_chunk(0x00134B03, m_off, 0x10, ib); m_off += len(c_b03)
    c_mesh = make_chunk(0x80134100, c_b00 + c_b01 + c_b02 + c_b03)

    new_pay = bytes(kept_subs) + c_mesh
    assert len(new_pay) + 8 <= orig_csz, f"Part at 0x{obj_off:X} too big: {len(new_pay)+8} > {orig_csz}"
    pad_needed = orig_csz - len(new_pay) - 8
    new_pay += make_chunk(0x00000000, b"\x00" * pad_needed)
    geom[obj_off + 8 : obj_off + 8 + orig_csz] = new_pay


def pack_tris_for_slot(tris_list, start_idx, max_bytes):
    """Greedily pack triangles into a local vertex+index buffer fitting within max_bytes."""
    vmap = {}
    verts = []
    idxs = []
    i = start_idx
    n = len(tris_list)
    while i < n:
        tri = tris_list[i]
        new_v = 0
        for v in tri:
            k = (round(v[0], 4), round(v[1], 4), round(v[2], 4), round(v[3], 4), round(v[4], 4))
            if k not in vmap:
                new_v += 1
        est_bytes = (len(verts) + new_v) * 32 + (len(idxs) + 3) * 2
        if est_bytes > max_bytes:
            break
        for v in tri:
            k = (round(v[0], 4), round(v[1], 4), round(v[2], 4), round(v[3], 4), round(v[4], 4))
            if k not in vmap:
                vmap[k] = len(verts)
                verts.append(v)
            idxs.append(vmap[k])
        i += 1
    return verts, idxs, i


def cluster_tris(tris, cell, uvg=0):
    """Vertex clustering: every vertex is replaced by the first LOD A vertex of its grid cell (same atlas
    tile, so UVs do not smear across tiles). Triangles that collapse are dropped."""
    rep = {}

    def key(v):
        # 2026-12-07: also a 1/32 UV cell: with only the tile, a far rival (LOD B-D) took the UV of a
        # vertex from another island of the same texture (Haru Urara with pink hair blotches on white)
        tile = (int(v[3] * 3.0), int(v[4] * 2.0), int(v[3] * uvg), int(v[4] * uvg))
        return (int((v[0] + 10) // cell), int((v[1] + 10) // cell), int((v[2] + 10) // cell), tile)

    out, seen = [], set()
    for t in tris:
        r = []
        for v in t:
            r.append(rep.setdefault(key(v), v))
        ids = tuple(id(v) for v in r)
        if len(set(ids)) < 3:
            continue
        canon = tuple(sorted(ids))
        if canon in seen:
            continue
        seen.add(canon)
        out.append(tuple(r))
    return out


def fits(tris, slot_budgets):
    cursor = 0
    for b in slot_budgets:
        if cursor >= len(tris):
            break
        if b > 1000:
            _, _, cursor = pack_tris_for_slot(tris, cursor, b)
    return cursor >= len(tris)


def simplify_for_budget(tris, budget, slot_budgets):
    """The finest clustering whose triangles fit in the LOD's parts."""
    if fits(tris, slot_budgets):
        return tris
    # the finest UV grid (32, 16, 8, 4 cells per atlas side, then tiles only) that still fits
    for uvg in (32, 16, 8, 4, 0):
        lo, hi = 0.002, 0.5
        best = cluster_tris(tris, hi, uvg)
        if not fits(best, slot_budgets) and uvg:
            continue
        for _ in range(14):
            mid = (lo + hi) / 2
            c = cluster_tris(tris, mid, uvg)
            if fits(c, slot_budgets):
                best, hi = c, mid
            else:
                lo = mid
        return best


def put_texture(tex, entry_off, off, csz, raw):
    """JDLZ-compress raw into the slot of a texture entry (in place, padded with 0x11)."""
    comp = jdlz_compress_fast(raw)   # asserts the round trip through the game's decoder model
    assert len(comp) <= csz, f"texture does not fit: {len(comp)} > {csz}"
    tex[off:off + len(comp)] = comp
    if len(comp) < csz:
        tex[off + len(comp):off + csz] = b"\x11" * (csz - len(comp))
    struct.pack_into("<II", tex, entry_off + 8, len(comp), len(raw))
    return len(comp)


def dxt1_texinfo(ti, dxt1_len):
    """Turn a 128x128 DXT3 TextureInfo into the opaque DXT1 one of the atlas (no alpha blend)."""
    struct.pack_into("<I", ti, 0x38, dxt1_len)
    struct.pack_into("<I", ti, 0x40, (128 // 4) * (128 // 4) * 8)
    ti[0x4A] = 0x22  # DXT1 format code
    ti[0x4E] = 6     # 6 mip levels: 128, 64, 32, 16, 8, 4
    ti[0x50] = 0x00  # CRITICAL: clear alpha-blend flag (was 0x05)!
    ti[0x55] = 0x01
    ti[0x56] = 0x00
    ti[0x57] = 0x01
    struct.pack_into("<I", ti, 0x7C, 0)
    struct.pack_into("<I", ti, 0x88, 0x0C)  # D3DFMT_DXT1
    # 128x128: 240SX/CIVIC_BADGING are 128x64 (+0x44 w, +0x46 h, +0x48/+0x49 log2 w/h); MIATA's already is
    struct.pack_into("<HH", ti, 0x44, 128, 128)
    ti[0x48] = 7
    ti[0x49] = 7


def find_texture(tex, tex_hash):
    h3, n = texture_table(tex)
    for k in range(n):
        th, off, csz, usz, f4, f5 = struct.unpack_from("<6I", tex, h3 + k * 24)
        if th == tex_hash:
            return h3 + k * 24, off, csz, usz
    raise SystemExit(f"texture 0x{tex_hash:08X} not in the table")


def atlas_texinfo(cfg, tex, off, csz, usz, dxt1_len):
    t = cfg["texture"]
    if t["texinfo"] == "own":
        # The car's own texture is JDLZ: keep its TextureInfo and only change the format fields
        assert bytes(tex[off:off + 4]) == b"JDLZ", f"{t['name']} is not JDLZ: use texinfo 'template'"
        ti = bytearray(xbe_jdlz_exact(tex[off:off + csz])[:usz][-TI_SIZE:])
    elif t["texinfo"] == "template":
        # e.g. FOCUS_BADGING is HUFF (no decoder here). It is the same kind of texture as MIATA_BADGING
        # (128x128 DXT3, 6 mips, usz 22008), so the template's TextureInfo is used with this texture's
        # identity: +0x0C name (0x18 bytes), +0x24 hash, +0x30/+0x34 data offset/end in the car's
        # texture pack (the pack lays textures out in hash order; data_range = the hole between the
        # neighbours of this hash, e.g. FOCUS_TIRE ends 0x181380, 0xB96BC26F starts 0x186900).
        tp = t["template"]
        ttex = car_file(tp["car"], "TEXTURES")
        _, toff, tcsz, tusz = find_texture(ttex, H(tp["hash"]))
        ti = bytearray(xbe_jdlz_exact(ttex[toff:toff + tcsz])[:tusz][-TI_SIZE:])
        name = t["name"].encode("ascii")
        assert len(name) < 0x18
        ti[0x0C:0x24] = name.ljust(0x18, b"\x00")
        struct.pack_into("<I", ti, 0x24, H(t["hash"]))
        struct.pack_into("<II", ti, 0x30, H(t["data_range"][0]), H(t["data_range"][1]))
    else:
        raise SystemExit(f"texture.texinfo must be 'own' or 'template', not {t['texinfo']!r}")
    dxt1_texinfo(ti, dxt1_len)
    assert struct.unpack_from("<I", ti, 0x24)[0] == H(t["hash"]), "TextureInfo hash != texture hash"
    return ti


def rescale_to_bake(groups, jdata):
    """v2 bake: load_glb normalises frame 0 to 1.65 m tall with its feet at z=0. A leaning sprint frame 0
    is shorter than the standing Uma, so rescale to the bake's reference height and put the ground at
    the bake's ground_z (idle feet) instead, keeping the in-game size stable whatever frame 0 looks like."""
    if "ref_height" not in jdata:
        return
    f0z = [p[2] for mesh_pts in jdata["frames"][0] for p in mesh_pts]
    h0, zmin_f0 = max(f0z) - min(f0z), min(f0z)
    s_old, s_new = 1.65 / h0, 1.65 / jdata["ref_height"]
    k = s_new / s_old
    dz = (zmin_f0 - jdata["ground_z"]) * s_new
    for g in groups.values():
        g["verts"] = [(x * k, y * k, z * k + dz, u, v, nx, ny, nz) for (x, y, z, u, v, nx, ny, nz) in g["verts"]]
    print(f"  v2 rescale: k={k:.4f} ground lift={dz:.4f} m")


def outward_tris(tri_vids, pts):
    """Unique non-degenerate triangles in vertex id space, wound so that their normals point out of the
    body (majority vote against the horizontal direction from the body's vertical axis, standing pose).
    nv2a_gl.c builds per-vertex normals for lighting from them at run time (the stored normal is the tag)."""
    seen, tris = set(), []
    for t in tri_vids:
        if len(set(t)) < 3:
            continue
        k = tuple(sorted(t))
        if k in seen:
            continue
        seen.add(k)
        tris.append(t)
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    votes = 0
    for a, b, c in tris:
        pa, pb, pc = pts[a], pts[b], pts[c]
        e1 = [pb[i] - pa[i] for i in range(3)]
        e2 = [pc[i] - pa[i] for i in range(3)]
        n = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
        mx = (pa[0] + pb[0] + pc[0]) / 3 - cx
        my = (pa[1] + pb[1] + pc[1]) / 3 - cy
        d = n[0] * mx + n[1] * my
        votes += 1 if d > 0 else -1 if d < 0 else 0
    if votes < 0:
        tris = [(a, c, b) for a, b, c in tris]
    print(f"  normals: {len(tris)} triangles, outward vote {abs(votes) / max(1, len(tris)):.2f}"
          f"{' (winding flipped)' if votes < 0 else ''}")
    return tris


def write_header(path, uma_id, frames, trot, idle, vid_to_src, tris=(), vflags=None, wave=None):
    U = uma_id.upper()
    with open(path, "w", newline="\n") as hf:
        hf.write(f"/* GENERATED by NFS uma\\uma_build.py from umas/{uma_id}.json -- do not edit */\n")
        hf.write(f"#pragma once\n#define UMA_{U}_FRAMES {len(frames)}\n#define UMA_{U}_VERTS {len(vid_to_src)}\n")
        hf.write(f"#define UMA_{U}_TRIS {len(tris)}\n")
        hf.write(f"static const uint16_t g_uma_{uma_id}_tris[UMA_{U}_TRIS][3] = {{\n")
        for k in range(0, len(tris), 6):
            hf.write("  " + "".join(f"{{{a},{b},{c}}}," for a, b, c in tris[k:k + 6]) + "\n")
        hf.write("};\n")
        vf = list(vflags) if vflags else [0] * len(vid_to_src)
        hf.write("/* cel shading per vertex: 1 = no shadow tone (face, eyes, brows), 2 = no outline (eyes, brows) */\n")
        hf.write(f"static const uint8_t g_uma_{uma_id}_flags[UMA_{U}_VERTS] = {{\n")
        for k in range(0, len(vf), 32):
            hf.write("  " + "".join(f"{x}," for x in vf[k:k + 32]) + "\n")
        hf.write("};\n")
        for label, frs in (("run", frames), ("trot", trot)):
            hf.write(f"static const float g_uma_{uma_id}_{label}_pos[UMA_{U}_FRAMES][UMA_{U}_VERTS][3] = {{\n")
            for fr in frs:
                hf.write("  {\n")
                for si in vid_to_src:
                    p = fr[si]
                    hf.write(f"    {{{p[0]:.5f}f,{p[1]:.5f}f,{p[2]:.5f}f}},\n")
                hf.write("  },\n")
            hf.write("};\n")
        # victory wave: only the vertices that differ from the trot (the waving arm), same frames
        wv = []
        if wave:
            for vid, si in enumerate(vid_to_src):
                if any(max(abs(wave[f][si][k] - trot[f][si][k]) for k in range(3)) > 2e-4 for f in range(len(trot))):
                    wv.append(vid)
        hf.write(f"#define UMA_{U}_NWAVE {len(wv)}\n")
        hf.write(f"static const uint16_t g_uma_{uma_id}_wave_vids[{max(1, len(wv))}] = {{ ")
        hf.write("".join(f"{v}," for v in wv) if wv else "0")
        hf.write(" };\n")
        hf.write(f"static const float g_uma_{uma_id}_wave_pos[UMA_{U}_FRAMES][{max(1, len(wv))}][3] = {{\n")
        for f in range(len(frames)):
            hf.write("  {")
            if wv:
                for vid in wv:
                    p = wave[f][vid_to_src[vid]]
                    hf.write(f"{{{p[0]:.5f}f,{p[1]:.5f}f,{p[2]:.5f}f}},")
            else:
                hf.write("{0,0,0}")
            hf.write("},\n")
        hf.write("};\n")
        print(f"  wave: {len(wv)} of {len(vid_to_src)} vertices move")
        hf.write(f"static const float g_uma_{uma_id}_idle_pos[UMA_{U}_VERTS][3] = {{\n")
        for si in vid_to_src:
            p = idle[si]
            hf.write(f"  {{{p[0]:.5f}f,{p[1]:.5f}f,{p[2]:.5f}f}},\n")
        hf.write("};\n")


def solid_index(geom):
    """(offset, size) of the 0x134004 solid index: entries {hash, chunk offset, size, size, 0, 0}."""
    rid, rsz = struct.unpack_from("<II", geom, 0)
    pos = 8
    while pos < 8 + rsz:
        cid, csz = struct.unpack_from("<II", geom, pos)
        if cid == 0x80134001:
            sp = pos + 8
            while sp < pos + 8 + csz:
                sid, ssz = struct.unpack_from("<II", geom, sp)
                if sid == 0x134004:
                    return sp + 8, ssz
                sp += 8 + ssz
        pos += 8 + csz
    raise SystemExit("solid index 0x134004 not found")


def fix_solid_index(geom, store):
    from common import bin_hash
    t_off, t_sz = solid_index(geom)
    by_hash = {bin_hash(n): (o, s) for n, (o, s) in store.items()}
    for k in range(t_off, t_off + t_sz, 24):
        h = struct.unpack_from("<I", geom, k)[0]
        if h in by_hash:
            o, s = by_hash[h]
            struct.pack_into("<III", geom, k + 4, o, s + 8, s + 8)


def check_solid_index(geom):
    """Every index entry points at a part chunk of its size whose header carries its hash."""
    t_off, t_sz = solid_index(geom)
    for k in range(t_off, t_off + t_sz, 24):
        h, o, s1, s2 = struct.unpack_from("<4I", geom, k)
        cid, csz = struct.unpack_from("<II", geom, o)
        assert cid == 0x80134010 and csz + 8 == s1 == s2, f"index 0x{h:08X}: chunk at 0x{o:X} does not match"
        sub = o + 8
        while True:
            sid, ssz = struct.unpack_from("<II", geom, sub)
            if sid == 0x134011:
                break
            sub += 8 + ssz
        assert struct.unpack_from("<I", geom, sub + 8 + 0x10)[0] == h, f"index 0x{h:08X}: header hash differs"


def verify_geometry(geom, orig):
    """Same chunk tree as the original: root size, every part at the same offset with the same size."""
    def parts(g):
        rid, rsz = struct.unpack_from("<II", g, 0)
        out, pos = [], 8
        while pos < 8 + rsz:
            cid, csz = struct.unpack_from("<II", g, pos)
            out.append((pos, cid, csz))
            pos += 8 + csz
        assert pos == 8 + rsz, "chunk walk does not end at the root's end"
        return (rid, rsz), out
    assert len(geom) == len(orig)
    a, pa = parts(geom)
    b, pb = parts(orig)
    assert a == b and pa == pb, "GEOMETRY chunk layout changed"
    for pos, cid, csz in pa:   # every part's own subchunks walk to its end
        if cid != 0x80134010:
            continue
        sub = pos + 8
        while sub < pos + 8 + csz:
            sid, ssz = struct.unpack_from("<II", geom, sub)
            sub += 8 + ssz
        assert sub == pos + 8 + csz, f"part at 0x{pos:X}: subchunks overrun"


def run(cfg):
    car = cfg["car"]
    uma_id = cfg["id"]
    tag_base = 0.001 + 0.01 * cfg["index"]
    atlas_hash = H(cfg["texture"]["hash"])
    shadow_hashes = {H(h) for h in cfg.get("shadow_hashes", [])}

    images, groups = load_glb(cfg["out_glb"])
    with open(cfg["out_frames"], "r") as jf:
        jdata = json.load(jf)
    rescale_to_bake(groups, jdata)
    sorted_grps = sorted(groups.items(), key=lambda kv: len(kv[1]["indices"]), reverse=True)
    used_imgs = [img_idx for img_idx, _ in sorted_grps]

    # 1. 128x128 OPAQUE DXT1 atlas into the car's atlas texture; shadows blanked
    atlas, uv_boxes = build_atlas_128x128(images, used_imgs, os.path.join(OPT_DIR, f"{cfg['stem']}_atlas_preview.png"))
    dxt1 = encode_dxt1_mipmaps_128x128(atlas)

    tex_orig = car_file(car, "TEXTURES")
    tex = bytearray(tex_orig)
    h3, n_tex = texture_table(tex)
    expected = {}   # entry offset -> raw bytes that must decode from it
    for k in range(n_tex):
        e_off = h3 + k * 24
        th, off, csz, usz, f4, f5 = struct.unpack_from("<6I", tex, e_off)
        if th == atlas_hash:
            ti = atlas_texinfo(cfg, tex, off, csz, usz, len(dxt1))
            raw = dxt1 + bytes(ti)
            # Small slots (240SX_BADGING 5713 B, CIVIC_BADGING 6026 B): posterize the 128 atlas until it
            # compresses into the slot. In game nv2a_gl.c swaps it for the HD <id>.utex (keyed by its
            # 8192-byte mip 0), so this one is only the key and the fallback.
            for colors in (64, 32, 24, 16, 12, 8):
                if len(jdlz_compress_fast(raw)) <= csz:
                    break
                q = atlas.convert("RGB").quantize(colors=colors, method=Image.Quantize.MEDIANCUT,
                                                  dither=Image.Dither.NONE).convert("RGBA")
                dxt1 = encode_dxt1_mipmaps_128x128(q)
                raw = dxt1 + bytes(ti)
                print(f"  atlas posterized to {colors} colours to fit the {csz} B slot")
            n = put_texture(tex, e_off, off, csz, raw)
            print(f"  {cfg['texture']['name']} opaque DXT1 atlas: comp={n} / {csz} B")
            expected[e_off] = raw
        elif th in shadow_hashes:
            orig_dec = xbe_jdlz_exact(tex[off:off + csz])[:usz]
            raw = bytes(len(orig_dec) - TI_SIZE) + bytes(orig_dec[-TI_SIZE:])
            n = put_texture(tex, e_off, off, csz, raw)
            print(f"  shadow 0x{th:08X} -> transparent: comp={n} / {csz} B")
            expected[e_off] = raw
    found = {struct.unpack_from("<I", tex, e)[0] for e in expected}
    assert atlas_hash in found, f"atlas texture 0x{atlas_hash:08X} not found"
    assert found == {atlas_hash} | shadow_hashes, f"shadow textures not found: {shadow_hashes - found}"

    # 2. Triangles (winding flipped (i0, i2, i1) to undo load_glb's reflection) + vertex id tags
    all_tris = []
    tri_kind = []   # cel shading flags of each triangle (load_glb "kind": face / eyes / brows)
    for img_idx, grp in sorted_grps:
        rv = remap_uvs(grp["verts"], uv_boxes[img_idx])
        idxs = grp["indices"]
        gk = grp.get("kind") or [0] * len(grp["verts"])
        for k in range(0, len(idxs) - 2, 3):
            all_tris.append((rv[idxs[k]], rv[idxs[k + 2]], rv[idxs[k + 1]]))
            tri_kind.append(gk[idxs[k]] | gk[idxs[k + 1]] | gk[idxs[k + 2]])
    print(f"  {cfg['name']}: {len(all_tris)} triangles to pack")

    bframes = jdata["frames"]
    btrot = jdata.get("trot", bframes)
    bwave = jdata.get("wave")
    bidle = jdata.get("idle", bframes[0])
    # Blender world coords -> NFSU2 coords (-by, -bx, bz)
    f0_pts = [(-p[1], -p[0], p[2]) for mesh_pts in bframes[0] for p in mesh_pts]
    xs0 = [p[0] for p in f0_pts]; ys0 = [p[1] for p in f0_pts]; zs0 = [p[2] for p in f0_pts]
    cx0 = (min(xs0) + max(xs0)) * 0.5
    cy0 = (min(ys0) + max(ys0)) * 0.5
    zmin0, zmax0 = min(zs0), max(zs0)
    scale0 = 1.65 / max(0.01, zmax0 - zmin0)
    if "ref_height" in jdata:
        scale0 = 1.65 / jdata["ref_height"]
        zmin0 = jdata["ground_z"]

    def to_nfsu2(p):
        return ((-p[1] - cx0) * scale0, (-p[0] - cy0) * scale0, (p[2] - zmin0) * scale0 + Z_GROUND_OFFSET)

    nfsu2_frames = [[to_nfsu2(p) for mesh_pts in fr for p in mesh_pts] for fr in bframes]
    nfsu2_trot = [[to_nfsu2(p) for mesh_pts in fr for p in mesh_pts] for fr in btrot]
    nfsu2_wave = [[to_nfsu2(p) for mesh_pts in fr for p in mesh_pts] for fr in bwave] if bwave else None
    idle_raw = [(-p[1], -p[0], p[2]) for mesh_pts in bidle for p in mesh_pts]
    idle_zmin = min(p[2] for p in idle_raw)
    nfsu2_idle = [((p[0] - cx0) * scale0, (p[1] - cy0) * scale0, (p[2] - idle_zmin) * scale0 + Z_GROUND_OFFSET)
                  for p in idle_raw]
    grid = {}
    for idx0, p0 in enumerate(nfsu2_frames[0]):
        cell = (round(p0[0], 2), round(p0[1], 2), round(p0[2], 2))
        grid.setdefault(cell, []).append(idx0)

    pos_to_vid = {}
    vid_to_src = []
    max_err = 0.0

    def get_vid(vx, vy, vz):
        nonlocal max_err
        pk = (round(vx, 4), round(vy, 4), round(vz, 4))
        if pk in pos_to_vid:
            return pos_to_vid[pk]
        cx_g, cy_g, cz_g = round(vx, 2), round(vy, 2), round(vz, 2)
        best_i, best_d2 = 0, 1e9
        for dx in (-0.01, 0.0, 0.01):
            for dy in (-0.01, 0.0, 0.01):
                for dz in (-0.01, 0.0, 0.01):
                    for cand in grid.get((round(cx_g + dx, 2), round(cy_g + dy, 2), round(cz_g + dz, 2)), ()):
                        cp = nfsu2_frames[0][cand]
                        d2 = (cp[0] - vx) ** 2 + (cp[1] - vy) ** 2 + (cp[2] - vz) ** 2
                        if d2 < best_d2:
                            best_d2 = d2; best_i = cand
        if best_d2 ** 0.5 > max_err:
            max_err = best_d2 ** 0.5
        vid = len(vid_to_src)
        pos_to_vid[pk] = vid
        vid_to_src.append(best_i)
        return vid

    def tag_v(v):
        vid = get_vid(v[0], v[1], v[2])
        nx_tag = tag_base + (vid // 100) * 0.0001
        ny_tag = 0.001 + (vid % 100) * 0.0001
        return (v[0], v[1], v[2], v[3], v[4], nx_tag, ny_tag, 1.0)

    all_tris = [(tag_v(t[0]), tag_v(t[1]), tag_v(t[2])) for t in all_tris]
    assert max_err < 5e-4, f"vertex mapping broken: max_match_err={max_err:.6f} (scale / ref_height?)"
    assert len(vid_to_src) <= 91 * 100, f"{len(vid_to_src)} vertices: the nx tag range (base .. base+0.0091) holds 9100"
    hdr = cfg["header"]
    tri_vids = [tuple(pos_to_vid[(round(v[0], 4), round(v[1], 4), round(v[2], 4))] for v in t) for t in all_tris]
    tris = outward_tris(tri_vids, [nfsu2_idle[s] for s in vid_to_src])
    vflags = [0] * len(vid_to_src)
    for tv, kd in zip(tri_vids, tri_kind):
        for vid in tv:
            vflags[vid] |= kd
    print(f"  cel flags: {sum(1 for f in vflags if f & 1)} face/eye verts, "
          f"{sum(1 for f in vflags if f & 2)} without outline")
    write_header(hdr, uma_id, nfsu2_frames, nfsu2_trot, nfsu2_idle, vid_to_src, tris, vflags, nfsu2_wave)
    print(f"  wrote {os.path.basename(hdr)}: {len(nfsu2_frames)} sprint + {len(nfsu2_trot)} trot + idle x "
          f"{len(vid_to_src)} verts (max_match_err={max_err:.6f})")

    # 3. GEOMETRY: the Uma into the target parts, every other body part hidden
    geom_orig = car_file(car, "GEOMETRY")
    geom = bytearray(geom_orig)
    root_id, root_sz = struct.unpack_from("<II", geom, 0)
    targets = cfg["parts"]
    parts = {}   # every part of this car: name -> (offset, size)
    pos = 8
    while pos < 8 + root_sz:
        cid, csz = struct.unpack_from("<II", geom, pos)
        if cid == 0x80134010:
            s11 = geom[pos + 16: pos + 16 + 0xC0]
            pname = s11[164:].split(b"\x00", 1)[0].decode("ascii", errors="replace")
            if pname.startswith(car + "_") and pname not in parts:
                parts[pname] = (pos, csz)
        pos += 8 + csz

    d_verts = [(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)] * 3
    d_idxs = [0, 0, 0]
    used = set()
    allp = [q for fr in nfsu2_frames + nfsu2_trot + (nfsu2_wave or []) + [nfsu2_idle] for q in fr]
    uma_bbox = (tuple(min(q[k] for q in allp) for k in range(3)), tuple(max(q[k] for q in allp) for k in range(3)))
    print("  Uma bbox (all frames): " + " .. ".join(str(tuple(round(v, 2) for v in b)) for b in uma_bbox))

    # "borrow": {"<CAR>_KIT00_BODY_A": "<CAR>_KITW03_BODY_A"}: the part trades its storage with a widebody
    # part the stock car never draws (~4x bigger): more triangles for the Uma. The solid index 0x134004
    # ({hash, file offset, size, size, 0, 0}, sorted by hash) is updated to match, so the file stays
    # self-consistent (as if the car had been packed in another order).
    store = dict(parts)   # name -> (offset, size) of the chunk that will carry that name
    borrow = cfg.get("borrow", {})
    for logical, donor in borrow.items():
        assert logical in parts and donor in parts, f"borrow {logical} <- {donor}: part missing"
        store[logical], store[donor] = parts[donor], parts[logical]
        print(f"  borrow: {logical} now in the {parts[donor][1]} B chunk of {donor} (was {parts[logical][1]} B)")

    def put(pname, verts, idxs, tex, **kw):
        patch_solid_obj_inplace(geom, store[pname][0], verts, idxs, tex, src=geom_orig, src_off=parts[pname][0], **kw)

    def fill(slot_names, tris, label):
        """Pack tris into the parts in order; parts left over are emptied. Returns tris packed."""
        cursor = 0
        for pname in slot_names:
            p_off, p_csz = store[pname]
            used.add(pname)
            budget = p_csz - 2800  # headroom for headers + 0x0013401A + 128B alignment
            if cursor < len(tris) and budget > 1000:
                verts, idxs, nxt = pack_tris_for_slot(tris, cursor, budget)
                put(pname, verts, idxs, atlas_hash, hide_markers={"*"}, bbox=uma_bbox)
                print(f"  {label} {pname}: {len(verts)} verts, {len(idxs)//3} tris (cursor {cursor}->{nxt}) in {p_csz} B")
                cursor = nxt
            else:
                put(pname, d_verts, d_idxs, None, hide_markers={"*"}, shrink_bbox=True)
        return cursor

    missing = [p for p in targets if p not in parts]
    for p in missing:
        print(f"  WARNING: part {p} not in {car} GEOMETRY.BIN")
    lod_a = [p for p in targets if p in parts]
    packed = fill(lod_a, all_tris, "LOD A")
    assert packed == len(all_tris), \
        f"only {packed} / {len(all_tris)} triangles fit: add parts or lower bake_params.target_tris"

    # Lower LODs (_B, _C, _D of the same parts): the game draws far cars (rivals) with them. A coarser Uma
    # made of a subset of the LOD A vertices (vertex clustering, same tags -> same animation).
    for lod in "BCD":
        slots = [p[:-1] + lod for p in lod_a if p.endswith("_A") and (p[:-1] + lod) in parts]
        if not slots:
            continue
        budget = sum(max(0, store[s][1] - 2800) for s in slots)
        tris = simplify_for_budget(all_tris, budget, [store[s][1] - 2800 for s in slots])
        n = fill(slots, tris, f"LOD {lod}")
        print(f"  LOD {lod}: {n} / {len(tris)} triangles (of {len(all_tris)}) in {len(slots)} parts")

    # Everything else of this car (body kits KIT01.., widebody, STYLE hoods/spoilers, decals, lights...)
    hidden = 0
    for pname, (p_off, p_csz) in store.items():
        if pname in used or min(p_csz, parts[pname][1]) < 600:
            continue
        put(pname, d_verts, d_idxs, None, shrink_bbox=True, hide_markers={"*"})
        hidden += 1
    print(f"  packed {packed} / {len(all_tris)} triangles, {hidden} other {car} parts hidden")
    if borrow:
        fix_solid_index(geom, store)
    check_solid_index(geom)
    verify_geometry(geom, geom_orig)

    # 4. Write into ZZDATA (old bytes backed up first) and verify what is on disk
    g_zz, g_sec, g_size = zdir_entry(car, "GEOMETRY")
    t_zz, t_sec, t_size = zdir_entry(car, "TEXTURES")
    assert len(geom) <= g_size and len(tex) <= t_size
    if copy_if_changed(ZDIR_ORIG, os.path.join(GAME_DIR, "ZDIR.BIN")):
        print("  ZDIR.BIN restored from backup_orig (must stay original)")
    for zz, sec, data, tag in ((g_zz, g_sec, geom, "GEOMETRY"), (t_zz, t_sec, tex, "TEXTURES")):
        with open(zz_path(zz), "rb") as f:
            f.seek(sec * 2048)
            same = f.read(len(data)) == data
        if same:
            print(f"  ZZDATA{zz} {car}\\{tag}.BIN already up to date")
            continue
        b = backup_region(zz, sec, len(data), f"{car}_{tag}")
        with open(zz_path(zz), "r+b") as f:
            f.seek(sec * 2048)
            f.write(data)
        print(f"  ZZDATA{zz} {car}\\{tag}.BIN written at sector 0x{sec:X} (previous bytes: zz_regions\\{b})")

    with open(zz_path(g_zz), "rb") as f:
        f.seek(g_sec * 2048)
        assert f.read(len(geom)) == geom, "GEOMETRY read back differs"
    with open(zz_path(t_zz), "rb") as f:
        f.seek(t_sec * 2048)
        disk_tex = f.read(len(tex))
    assert disk_tex == tex, "TEXTURES read back differs"
    for e_off, raw in expected.items():
        th, off, csz, usz, f4, f5 = struct.unpack_from("<6I", disk_tex, e_off)
        blob = disk_tex[off:off + csz]
        out, ok = jdlz_game_decode(blob)
        assert ok and out == raw and usz == len(raw), f"texture 0x{th:08X}: game decoder model disagrees"
    assert open(os.path.join(GAME_DIR, "ZDIR.BIN"), "rb").read() == open(ZDIR_ORIG, "rb").read()
    print(f"  verified: {car} regions on disk, {len(expected)} textures through the game's JDLZ decoder model,"
          f" chunk tree, ZDIR original")
    return {"triangles": len(all_tris), "verts": len(vid_to_src), "max_err": max_err}

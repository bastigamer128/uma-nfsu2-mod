import os
import io
import json
import struct
import math
from PIL import Image

def bhash(s: str) -> int:
    h = 0xFFFFFFFF
    for ch in s.encode("ascii"):
        h = (h * 33 + ch) & 0xFFFFFFFF
    return h

def encode_dxt1_block(rgba_4x4):
    lums = [0.299 * r + 0.587 * g + 0.114 * b for (r, g, b, _) in rgba_4x4]
    min_i = lums.index(min(lums))
    max_i = lums.index(max(lums))
    c0_rgb = rgba_4x4[max_i][:3]
    c1_rgb = rgba_4x4[min_i][:3]

    def to_565(rgb):
        r, g, b = rgb
        return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)

    def from_565(c):
        r = ((c >> 11) & 0x1F) * 255 // 31
        g = ((c >> 5) & 0x3F) * 255 // 63
        b = (c & 0x1F) * 255 // 31
        return (r, g, b)

    c0 = to_565(c0_rgb)
    c1 = to_565(c1_rgb)
    if c0 < c1:
        c0, c1 = c1, c0
    if c0 == c1:
        return struct.pack("<HHI", c0, c1, 0)

    p0 = from_565(c0)
    p1 = from_565(c1)
    pal = [
        p0,
        p1,
        ((2 * p0[0] + p1[0]) // 3, (2 * p0[1] + p1[1]) // 3, (2 * p0[2] + p1[2]) // 3),
        ((p0[0] + 2 * p1[0]) // 3, (p0[1] + 2 * p1[1]) // 3, (p0[2] + 2 * p1[2]) // 3),
    ]
    bits = 0
    for idx, (r, g, b, _) in enumerate(rgba_4x4):
        best_j = 0
        best_d = 1 << 30
        for j, (pr, pg, pb) in enumerate(pal):
            d = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
            if d < best_d:
                best_d = d
                best_j = j
        bits |= (best_j << (2 * idx))
    return struct.pack("<HHI", c0, c1, bits)

def image_to_dxt1_mipmaps(img: Image.Image, max_dim: int = 128):
    img = img.convert("RGBA")
    max_exp = int(round(math.log2(max_dim)))
    w = 1 << max(4, min(max_exp, int(round(math.log2(max(16, img.width))))))
    h = 1 << max(4, min(max_exp, int(round(math.log2(max(16, img.height))))))
    out = bytearray()
    mips = 0
    cw, ch = w, h
    # Match MIATA_TIRE exact mip chain (stops at 8x8 -> 128x128 has 5 mips = 0x2AA0 bytes)
    min_mip = 8 if min(w, h) >= 32 else 4
    while cw >= min_mip and ch >= min_mip:
        lvl = img.resize((cw, ch), Image.Resampling.BILINEAR)
        px = lvl.load()
        for by in range(0, ch, 4):
            for bx in range(0, cw, 4):
                block = [px[bx + dx, by + dy] for dy in range(4) for dx in range(4)]
                out.extend(encode_dxt1_block(block))
        mips += 1
        cw //= 2
        ch //= 2
    return w, h, mips, bytes(out)

def xbe_jdlz_exact(data: bytes) -> bytes:
    assert data[:4] == b"JDLZ" and data[4] == 2
    out_len = struct.unpack_from("<I", data, 8)[0]
    comp_len = struct.unpack_from("<I", data, 12)[0]
    ecx_rem = comp_len - 18
    flags1 = data[16] | 0x100
    flags2 = data[17] | 0x100
    in_pos = 18
    out = bytearray()
    while ecx_rem > 0:
        if flags1 & 1:
            b0, b1 = data[in_pos], data[in_pos + 1]
            if flags2 & 1:
                length = (((b0 & 0xF0) << 4) | b1) + 3
                dist = (b0 & 0x0F) + 1
            else:
                dist = (((b0 & 0xE0) << 3) | b1) + 17
                length = (b0 & 0x1F) + 3
            flags2 >>= 1
            in_pos += 2
            ecx_rem -= 2
            assert ecx_rem >= 0, f"JDLZ ecx_rem underflow in match: {ecx_rem}"
            for _ in range(length):
                out.append(out[-dist])
        else:
            out.append(data[in_pos])
            in_pos += 1
            ecx_rem -= 1
            assert ecx_rem >= 0, f"JDLZ ecx_rem underflow in literal: {ecx_rem}"
        flags1 >>= 1
        if flags1 == 1 and ecx_rem > 0:
            flags1 = data[in_pos] | 0x100
            in_pos += 1
            ecx_rem -= 1
        if flags2 == 1 and ecx_rem > 0:
            flags2 = data[in_pos] | 0x100
            in_pos += 1
            ecx_rem -= 1
    assert ecx_rem == 0, f"JDLZ ecx_rem={ecx_rem}"
    return bytes(out)

def jdlz_compress_fast(raw: bytes) -> bytes:
    n = len(raw)
    tokens = []
    pos = 0
    last_pos = {}
    while pos < n:
        best_len = 0
        best_dist = 0
        best_mode = 1
        for d in range(1, min(16, pos) + 1):
            l = 0
            lim = min(258, n - pos)
            while l < lim and raw[pos - d + (l % d)] == raw[pos + l]:
                l += 1
            if l >= 3 and l > best_len:
                best_len, best_dist, best_mode = l, d, 1
                if l >= 64:
                    break
        if best_len < 16 and pos + 3 <= n:
            key = raw[pos:pos + 3]
            prev = last_pos.get(key)
            if prev is not None:
                d = pos - prev
                if 17 <= d <= 2064:
                    l = 3
                    lim = min(34, n - pos)
                    while l < lim and raw[pos - d + l] == raw[pos + l]:
                        l += 1
                    if l > best_len:
                        best_len, best_dist, best_mode = l, d, 0
        if pos + 3 <= n:
            last_pos[raw[pos:pos + 3]] = pos
        if best_len >= 3:
            tokens.append(("M", best_mode, best_dist, best_len))
            for k in range(1, best_len):
                if pos + k + 3 <= n:
                    last_pos[raw[pos + k:pos + k + 3]] = pos + k
            pos += best_len
        else:
            tokens.append(("L", raw[pos]))
            pos += 1

    stream = bytearray()
    f1_idx = 0
    f2_idx = 1
    stream.extend(b"\x00\x00")
    f1_val, f1_bit = 0, 0
    f2_val, f2_bit = 0, 0
    num_toks = len(tokens)
    for ti, tok in enumerate(tokens):
        if tok[0] == "L":
            stream.append(tok[1])
        else:
            f1_val |= (1 << f1_bit)
            _, mode, dist, length = tok
            if mode == 1:
                f2_val |= (1 << f2_bit)
                lv = length - 3
                dv = dist - 1
                b0 = ((lv >> 4) & 0xF0) | (dv & 0x0F)
                b1 = lv & 0xFF
            else:
                lv = length - 3
                dv = dist - 17
                b0 = ((dv >> 3) & 0xE0) | (lv & 0x1F)
                b1 = dv & 0xFF
            stream.append(b0)
            stream.append(b1)
            f2_bit += 1

        f1_bit += 1
        # The game's decoder (sub_0017D210) reloads a flag word as soon as the previous one
        # is used up, even after the last token, and counts that byte against the stream
        # length; it stops only when the count is exactly 0. So the trailing flag byte(s) must
        # be emitted even when no token follows, or the count goes to -1 and the decoder runs
        # through memory until it crashes (FOCUS_BADGING crash in car select, 2026-12-06).
        if f1_bit == 8:
            stream[f1_idx] = f1_val
            f1_val, f1_bit = 0, 0
            f1_idx = len(stream)
            stream.append(0)
        if f2_bit == 8:
            stream[f2_idx] = f2_val
            f2_val, f2_bit = 0, 0
            f2_idx = len(stream)
            stream.append(0)

    if f1_bit > 0:
        stream[f1_idx] = f1_val
    if f2_bit > 0:
        stream[f2_idx] = f2_val

    total_len = 16 + len(stream)
    hdr = b"JDLZ\x02\x10\x00\x00" + struct.pack("<II", n, total_len)
    res = hdr + bytes(stream)
    assert xbe_jdlz_exact(res) == raw, "JDLZ round-trip verification failed!"
    game_out, game_ok = jdlz_game_decode(res)
    assert game_ok and game_out == raw, "JDLZ stream would overrun the game's decoder!"
    return res

def jdlz_game_decode(data: bytes, max_ops: int = 50_000_000):
    """Model of the XBE's JDLZ decoder (sub_0017D210), including how it ends: it reloads
    flag words unconditionally and loops while the remaining count != 0. Returns
    (output, ok); ok=False means the game would run past the stream (crash)."""
    assert data[:4] == b"JDLZ" and data[4] == 2
    out_len, comp_len = struct.unpack_from("<II", data, 8)
    ecx = comp_len - 0x12
    f1 = data[16] | 0x100
    f2 = data[17] | 0x100
    pos = 18
    out = bytearray()
    if ecx == 0:
        return bytes(out), True
    ops = 0
    while True:
        ops += 1
        if ops > max_ops or ecx < 0 or pos > len(data):
            return bytes(out), False
        if f1 & 1:
            b0, b1 = data[pos], data[pos + 1]
            if f2 & 1:
                length = (((b0 & 0xF0) << 4) | b1) + 3
                dist = (b0 & 0x0F) + 1
            else:
                dist = (((b0 & 0xE0) << 3) | b1) + 17
                length = (b0 & 0x1F) + 3
            for _ in range(length):
                out.append(out[-dist])
            f2 >>= 1
            pos += 2
            ecx -= 2
        else:
            if len(out) < out_len:   # literals stop at the header size, matches do not
                out.append(data[pos])
                pos += 1
            ecx -= 1
        f1 >>= 1
        if f1 == 1:
            f1 = (data[pos] if pos < len(data) else 0) | 0x100
            pos += 1
            ecx -= 1
        if f2 == 1:
            f2 = (data[pos] if pos < len(data) else 0) | 0x100
            pos += 1
            ecx -= 1
        if ecx == 0:
            return bytes(out), True

def build_xbox_texture_entry(name: str, tex_hash: int, img: Image.Image, max_dim: int = 128) -> tuple[bytes, int]:
    w, h, mips, dxt_bytes = image_to_dxt1_mipmaps(img, max_dim=max_dim)
    if len(dxt_bytes) % 32 != 0:
        dxt_bytes += b"\x00" * (32 - (len(dxt_bytes) % 32))
    lvl0_size = (w // 4) * (h // 4) * 8

    # Exact Xbox DXT1 TextureInfo matching MIATA_TIRE byte-for-byte
    ti = bytearray(0xB8)
    name_b = name.encode("ascii")[:23]
    ti[0x0C:0x0C + len(name_b)] = name_b
    struct.pack_into("<I", ti, 0x24, tex_hash)
    struct.pack_into("<I", ti, 0x28, 0x1B81E7B0)  # DXT1 class hash
    struct.pack_into("<I", ti, 0x38, len(dxt_bytes))
    struct.pack_into("<I", ti, 0x40, lvl0_size)
    struct.pack_into("<HH", ti, 0x44, w, h)
    ti[0x48] = int(math.log2(w))
    ti[0x49] = int(math.log2(h))
    ti[0x4A] = 0x22  # DXT1 format code
    ti[0x4E] = mips
    ti[0x55] = 0x01
    ti[0x57] = 0x01
    ti[0x59] = 0x01
    ti[0x63] = 0x01
    ti[0x65] = 0x01
    struct.pack_into("<I", ti, 0x7C, 0)
    struct.pack_into("<I", ti, 0x80, 0x00000302)
    struct.pack_into("<I", ti, 0x84, 0x00000303)
    struct.pack_into("<I", ti, 0x88, 0x0000000C)  # D3DFMT_DXT1 at +0x88!

    raw_block = dxt_bytes + bytes(ti)
    comp = jdlz_compress_fast(raw_block)
    return comp, len(raw_block)

def load_glb(path: str):
    with open(path, "rb") as f:
        magic, ver, length = struct.unpack("<III", f.read(12))
        assert magic == 0x46546C67
        clen, ctype = struct.unpack("<II", f.read(8))
        j = json.loads(f.read(clen))
        blen, btype = struct.unpack("<II", f.read(8))
        bin_data = f.read(blen)

    def read_accessor(idx):
        acc = j["accessors"][idx]
        bv = j["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        count = acc["count"]
        comp_type = acc["componentType"]
        atype = acc["type"]
        ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[atype]
        fmt_ch = {5126: "f", 5123: "H", 5125: "I", 5121: "B"}[comp_type]
        stride = bv.get("byteStride", struct.calcsize(f"<{ncomp}{fmt_ch}"))
        return [struct.unpack_from(f"<{ncomp}{fmt_ch}", bin_data, off + i * stride) for i in range(count)]

    images = []
    for img_def in j.get("images", []):
        if "bufferView" in img_def:
            bv = j["bufferViews"][img_def["bufferView"]]
            off = bv.get("byteOffset", 0)
            images.append(Image.open(io.BytesIO(bin_data[off:off + bv["byteLength"]])))
        else:
            images.append(Image.new("RGBA", (64, 64), (255, 200, 220, 255)))

    mat_to_img = {}
    mats = j.get("materials", [])
    for mi, m in enumerate(mats):
        # Colour map: baseColorTexture; some exports (Sakura Bakushin O) carry it as emissiveTexture
        bct = m.get("pbrMetallicRoughness", {}).get("baseColorTexture") or m.get("emissiveTexture")
        mat_to_img[mi] = j["textures"][bct["index"]]["source"] if bct is not None else None
    # Untextured face pieces / brows (mayu) of a Cygames face: their UVs point into the face texture
    face_img = next((mat_to_img[mi] for mi, m in enumerate(mats)
                     if "face" in m.get("name", "").lower() and mat_to_img[mi] is not None), None)
    for mi, m in enumerate(mats):
        if mat_to_img[mi] is None:
            nm = m.get("name", "").lower()
            mat_to_img[mi] = face_img if face_img is not None and ("face" in nm or "mayu" in nm) else 0

    groups = {}
    all_pts = []
    for mesh in j.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if "indices" not in prim:
                continue
            pos = read_accessor(prim["attributes"]["POSITION"])
            nrm = read_accessor(prim["attributes"]["NORMAL"]) if "NORMAL" in prim["attributes"] else [(0, 1, 0)] * len(pos)
            uvs = read_accessor(prim["attributes"]["TEXCOORD_0"]) if "TEXCOORD_0" in prim["attributes"] else [(0, 0)] * len(pos)
            idxs = [x[0] for x in read_accessor(prim["indices"])]
            img_idx = mat_to_img.get(prim.get("material", 0), 0)
            if img_idx not in groups:
                groups[img_idx] = {"verts": [], "indices": [], "kind": []}
            g = groups[img_idx]
            # Cel shading flags of a Cygames face (uma_frames_<id>.h): 1 = no shadow tone
            # (face, eyes, brows), 2 = no outline hull (eyes, brows: dark rims round the eyes)
            mname = mats[prim["material"]].get("name", "").lower() if "material" in prim and mats else ""
            kind = 3 if ("_eye" in mname or "mayu" in mname) else 1 if "_face" in mname else 0
            g["kind"].extend([kind] * len(pos))
            base_v = len(g["verts"])
            for p, n, uv in zip(pos, nrm, uvs):
                nx_, ny_, nz_ = p[2], -p[0], p[1]
                nnx, nny, nnz = n[2], -n[0], n[1]
                all_pts.append((nx_, ny_, nz_))
                g["verts"].append((nx_, ny_, nz_, uv[0], uv[1], nnx, nny, nnz))
            for idx in idxs:
                g["indices"].append(base_v + idx)

    xs = [p[0] for p in all_pts]
    ys = [p[1] for p in all_pts]
    zs = [p[2] for p in all_pts]
    cx = (min(xs) + max(xs)) * 0.5
    cy = (min(ys) + max(ys)) * 0.5
    zmin, zmax = min(zs), max(zs)
    scale = 1.65 / max(0.01, zmax - zmin)

    for g in groups.values():
        g["verts"] = [
            ((x - cx) * scale, (y - cy) * scale, (z - zmin) * scale, u, v, nx, ny, nz)
            for (x, y, z, u, v, nx, ny, nz) in g["verts"]
        ]
    return images, groups

def make_chunk(cid: int, payload: bytes) -> bytes:
    return struct.pack("<II", cid, len(payload)) + payload

def make_aligned_chunk(cid: int, cur_file_off: int, align: int, payload: bytes) -> bytes:
    """Prepend 0x11 padding inside chunk payload so actual data lands on `align` boundary."""
    pay_start = cur_file_off + 8
    pad = (align - (pay_start % align)) % align
    return struct.pack("<II", cid, pad + len(payload)) + (b"\x11" * pad) + payload

def build_modded_miata(glb_path: str, src_dir: str, dst_dir: str):
    os.makedirs(dst_dir, exist_ok=True)
    images, groups = load_glb(glb_path)
    print(f"Loaded GLB: {len(images)} images, {len(groups)} material groups")

    # 1. Build TEXTURES.BIN
    with open(os.path.join(src_dir, "TEXTURES.BIN"), "rb") as f:
        t_orig = f.read()

    h1_data = t_orig[0x48 + 8 : 0x48 + 8 + 0x7C]
    h3_data = t_orig[0x334 + 8 : 0x334 + 8 + 0x720]
    m1_data = t_orig[0xA88 + 8 : 0xA88 + 8 + 0x18]
    pix_orig_chunk = t_orig[0xB00 + 8 : 0xB00 + 8 + 0x053CF8]

    blank_img = Image.new("RGBA", (16, 16), (255, 255, 255, 255))
    new_pix = bytearray(b"\x11" * 120)
    all_h3 = []
    for i in range(len(h3_data) // 24):
        th, off, csz, usz, f4, f5 = struct.unpack_from("<6I", h3_data, i * 24)
        if csz > 18000:
            blk, rlen = build_xbox_texture_entry(f"DUMMY_{i}", th, blank_img, max_dim=16)
        else:
            rel_orig = off - 0xB08
            blk = pix_orig_chunk[rel_orig:rel_orig + csz]
            rlen = usz
        rel_in_pix = len(new_pix)
        new_pix.extend(blk)
        while len(new_pix) % 64 != 0:
            new_pix.append(0x11)
        all_h3.append((th, rel_in_pix, len(blk), rlen, f4, f5))

    uma_tex_hashes = {}
    for img_idx in sorted(groups.keys()):
        tname = f"UMA_HARU_{img_idx}"
        th = bhash(tname)
        uma_tex_hashes[img_idx] = th
        jdlz_blk, raw_len = build_xbox_texture_entry(tname, th, images[img_idx], max_dim=128)
        rel_in_pix = len(new_pix)
        new_pix.extend(jdlz_blk)
        while len(new_pix) % 64 != 0:
            new_pix.append(0x11)
        all_h3.append((th, rel_in_pix, len(jdlz_blk), raw_len, 0x100, 0))

    total_tex_count = len(all_h3)
    b331_len = (8 + len(h1_data)) + (8 + total_tex_count * 8) + (8 + total_tex_count * 24)
    pre_pix_off = 8 + (8 + 0x30) + (8 + b331_len) + (8 + 0x1C) + 8 + (8 + len(m1_data)) + (8 + 0x50) + 8
    pad_between = (0x80 - (pre_pix_off % 0x80)) % 0x80
    pix_data_start = pre_pix_off + pad_between

    all_h3 = [(th, pix_data_start + rel, csz, usz, f4, f5) for (th, rel, csz, usz, f4, f5) in all_h3]
    all_h3.sort(key=lambda x: x[0])

    sorted_h2 = b"".join(struct.pack("<II", e[0], 0) for e in all_h3)
    sorted_h3 = b"".join(struct.pack("<6I", *e) for e in all_h3)

    b331_payload = make_chunk(0x33310001, h1_data) + make_chunk(0x33310002, sorted_h2) + make_chunk(0x33310003, sorted_h3)
    b332_payload = make_chunk(0x33320001, m1_data) + make_chunk(0x00000000, b"\x00" * 0x50) + make_chunk(0x33320002, bytes(new_pix))
    tpk_payload = (
        make_chunk(0x00000000, b"\x00" * 0x30) +
        make_chunk(0xB3310000, b331_payload) +
        make_chunk(0x00000000, b"\x00" * (0x1C + pad_between)) +
        make_chunk(0xB3320000, b332_payload)
    )
    tex_bin = make_chunk(0xB3300000, tpk_payload)
    with open(os.path.join(dst_dir, "TEXTURES.BIN"), "wb") as f:
        f.write(tex_bin)
    print(f"Wrote TEXTURES.BIN: {len(tex_bin)} bytes (orig={len(t_orig)}, sorted={total_tex_count} textures)")

    # 2. Build GEOMETRY.BIN with exact 0x10 / 0x80 alignment on every 0x00134Bxx subchunk
    with open(os.path.join(src_dir, "GEOMETRY.BIN"), "rb") as f:
        g_orig = f.read()

    root_id, root_size = struct.unpack("<II", g_orig[0:8])
    end = 8 + root_size

    uma_vb = bytearray()
    uma_ib = bytearray()
    uma_b02 = bytearray()
    uma_tex_list = bytearray()
    uma_shd_list = bytearray()

    sorted_imgs = sorted(groups.keys())
    all_verts = []
    for tex_slot, img_idx in enumerate(sorted_imgs):
        grp = groups[img_idx]
        v_base = len(all_verts)
        all_verts.extend(grp["verts"])
        idx_start = len(uma_ib) // 2
        for idx in grp["indices"]:
            uma_ib.extend(struct.pack("<H", v_base + idx))
        idx_count = len(grp["indices"])

        gxs = [v[0] for v in grp["verts"]]
        gys = [v[1] for v in grp["verts"]]
        gzs = [v[2] for v in grp["verts"]]
        b02_entry = bytearray(64)
        struct.pack_into("<6f", b02_entry, 0, min(gxs), min(gys), min(gzs), max(gxs), max(gys), max(gzs))
        struct.pack_into("<4I", b02_entry, 24, idx_count, tex_slot, 0x4080, idx_start)
        uma_b02.extend(b02_entry)
        uma_tex_list.extend(struct.pack("<II", uma_tex_hashes[img_idx], 0))
        uma_shd_list.extend(struct.pack("<II", 0x0D6D6080A, 0))

    if len(uma_ib) % 4 != 0:
        uma_ib.extend(b"\x00\x00")

    for v in all_verts:
        uma_vb.extend(struct.pack("<8f", *v))

    axs = [v[0] for v in all_verts]
    ays = [v[1] for v in all_verts]
    azs = [v[2] for v in all_verts]

    def rebuild_solid_obj_at(orig_chunk_data: bytes, mode: str, obj_file_off: int) -> bytes:
        sub = 0
        sub_end = len(orig_chunk_data)
        new_sub = bytearray()
        cur_p = obj_file_off + 8  # payload start of 0x80134010
        while sub + 8 <= sub_end:
            sid, ssize = struct.unpack("<II", orig_chunk_data[sub:sub + 8])
            sdata = orig_chunk_data[sub + 8:sub + 8 + ssize]
            if mode == "uma":
                if sid == 0x00134011:
                    hdr = bytearray(sdata)
                    struct.pack_into("<3f", hdr, 0x20, min(axs), min(ays), min(azs))
                    struct.pack_into("<3f", hdr, 0x30, max(axs), max(ays), max(azs))
                    chk = make_chunk(sid, bytes(hdr))
                    new_sub.extend(chk); cur_p += len(chk)
                elif sid == 0x00134012:
                    chk = make_chunk(sid, bytes(uma_tex_list))
                    new_sub.extend(chk); cur_p += len(chk)
                elif sid == 0x00134013:
                    chk = make_chunk(sid, bytes(uma_shd_list))
                    new_sub.extend(chk); cur_p += len(chk)
                elif sid == 0x80134100:
                    m_off = cur_p + 8
                    b00_raw = bytearray(52)
                    struct.pack_into("<3I", b00_raw, 0, 0x0F, (len(all_verts) << 16) | 0x4180, 0x00200000 | len(sorted_imgs))
                    c_b00 = make_aligned_chunk(0x00134B00, m_off, 0x10, bytes(b00_raw)); m_off += len(c_b00)
                    c_b01 = make_aligned_chunk(0x00134B01, m_off, 0x80, bytes(uma_vb)); m_off += len(c_b01)
                    c_b02 = make_aligned_chunk(0x00134B02, m_off, 0x10, bytes(uma_b02)); m_off += len(c_b02)
                    c_b03 = make_aligned_chunk(0x00134B03, m_off, 0x10, bytes(uma_ib)); m_off += len(c_b03)
                    chk = make_chunk(0x80134100, c_b00 + c_b01 + c_b02 + c_b03)
                    new_sub.extend(chk); cur_p += len(chk)
                elif sid in (0x00134017, 0x00134018, 0x00134019):
                    pass
                else:
                    chk = make_chunk(sid, sdata)
                    new_sub.extend(chk); cur_p += len(chk)
            elif mode == "hide":
                if sid == 0x80134100:
                    m_off = cur_p + 8
                    d_b00 = bytearray(52)
                    struct.pack_into("<3I", d_b00, 0, 0x0F, (3 << 16) | 0x4180, 0x00200001)
                    d_vb = struct.pack("<8f", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0) * 3
                    d_b02 = bytearray(64)
                    struct.pack_into("<4I", d_b02, 24, 3, 0, 0x4080, 0)
                    d_ib = struct.pack("<4H", 0, 0, 0, 0)
                    c_b00 = make_aligned_chunk(0x00134B00, m_off, 0x10, bytes(d_b00)); m_off += len(c_b00)
                    c_b01 = make_aligned_chunk(0x00134B01, m_off, 0x80, d_vb); m_off += len(c_b01)
                    c_b02 = make_aligned_chunk(0x00134B02, m_off, 0x10, bytes(d_b02)); m_off += len(c_b02)
                    c_b03 = make_aligned_chunk(0x00134B03, m_off, 0x10, d_ib); m_off += len(c_b03)
                    chk = make_chunk(0x80134100, c_b00 + c_b01 + c_b02 + c_b03)
                    new_sub.extend(chk); cur_p += len(chk)
                elif sid in (0x00134017, 0x00134018, 0x00134019):
                    pass
                else:
                    chk = make_chunk(sid, sdata)
                    new_sub.extend(chk); cur_p += len(chk)
            else:
                chk = make_chunk(sid, sdata)
                new_sub.extend(chk); cur_p += len(chk)
            sub += 8 + ssize
        return make_chunk(0x80134010, bytes(new_sub))

    hdr_chunk_01 = None
    raw_objs = []
    tail_chunks = g_orig[8 + root_size:]

    pos = 8
    while pos + 8 <= end:
        cid, csize = struct.unpack("<II", g_orig[pos:pos + 8])
        cdata = g_orig[pos + 8:pos + 8 + csize]
        if cid == 0x80134001:
            hdr_chunk_01 = cdata
        elif cid == 0x80134010:
            sub_id, sub_sz = struct.unpack("<II", cdata[0:8])
            s11 = cdata[8:8 + sub_sz]
            phash = struct.unpack("<I", s11[0x10:0x14])[0]
            pname = s11[164:].split(b"\x00", 1)[0].decode("ascii", errors="replace")
            if pname in ("MIATA_KIT00_BODY_A", "MIATA_KIT00_BODY_B", "MIATA_KIT00_BODY_C", "MIATA_KIT00_BODY_D"):
                raw_objs.append((phash, cdata, "uma"))
            elif pname.startswith(("MIATA_BASE_", "MIATA_KIT00_", "MIATA_DECAL_", "MIATA_KITW")):
                raw_objs.append((phash, cdata, "hide"))
            else:
                raw_objs.append((phash, cdata, "keep"))
        pos += 8 + csize

    start_of_objs = 8 + 8 + (8 + len(hdr_chunk_01))
    pad_after_hdr = (0x80 - ((start_of_objs + 8) % 0x80)) % 0x80
    cur_off = start_of_objs + 8 + pad_after_hdr

    new_s04_entries = []
    objs_stream = bytearray()
    for phash, cdata, mode in raw_objs:
        if len(objs_stream) > 0:
            pad_len = (0x80 - ((cur_off + 8) % 0x80)) % 0x80
            objs_stream.extend(make_chunk(0x00000000, b"\x00" * pad_len))
            cur_off += 8 + pad_len
        assert cur_off % 0x80 == 0, f"Object not 0x80 aligned: 0x{cur_off:X}"
        if mode == "keep":
            obj_bytes = make_chunk(0x80134010, cdata)
        else:
            obj_bytes = rebuild_solid_obj_at(cdata, mode, cur_off)
        new_s04_entries.append((phash, cur_off, len(obj_bytes), len(obj_bytes), 0, 0))
        objs_stream.extend(obj_bytes)
        cur_off += len(obj_bytes)

    new_s04_entries.sort(key=lambda x: x[0])
    new_s04 = b"".join(struct.pack("<6I", *e) for e in new_s04_entries)

    spos = 0
    new_01 = bytearray()
    s03_hashes = []
    while spos + 8 <= len(hdr_chunk_01):
        sid, ssize = struct.unpack("<II", hdr_chunk_01[spos:spos + 8])
        sdata = hdr_chunk_01[spos + 8:spos + 8 + ssize]
        if sid == 0x00134003:
            s03_hashes = [struct.unpack_from("<I", sdata, k * 8)[0] for k in range(ssize // 8)]
            new_01.extend(make_chunk(sid, sdata))
        elif sid == 0x00134004:
            new_01.extend(make_chunk(0x00134004, new_s04))
        else:
            new_01.extend(make_chunk(sid, sdata))
        spos += 8 + ssize

    assert s03_hashes == [e[0] for e in new_s04_entries], "s03/s04 hash mismatch!"

    # Also align tail_chunks to 0x80 just like original GEOMETRY.BIN!
    root_pay_pre = (
        make_chunk(0x00000000, b"") +
        make_chunk(0x80134001, bytes(new_01)) +
        make_chunk(0x00000000, b"\x00" * pad_after_hdr) +
        bytes(objs_stream)
    )
    # Extract 0x80034020 from tail_chunks and pad cleanly to 0x80
    idx_34020 = tail_chunks.find(struct.pack("<I", 0x80034020))
    chunk_34020 = tail_chunks[idx_34020:]
    after_root = 8 + len(root_pay_pre)
    pad_tail = (0x80 - ((after_root + 8) % 0x80)) % 0x80
    geom_bin = make_chunk(0x80134000, root_pay_pre) + make_chunk(0x00000000, b"\x00" * pad_tail) + chunk_34020

    with open(os.path.join(dst_dir, "GEOMETRY.BIN"), "wb") as f:
        f.write(geom_bin)
    print(f"Wrote GEOMETRY.BIN: {len(geom_bin)} bytes (orig={len(g_orig)})")

if __name__ == "__main__":
    build_modded_miata(
        r"NFS uma\Modelos_Opt\haru_urara_opt.glb",
        r"NFS uma\extracted\MIATA",
        r"NFS uma\modded\MIATA",
    )

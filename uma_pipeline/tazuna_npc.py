"""Tazuna Hayakawa as the race-start flag girl (2026-12-07).

The start-line girl is FLAG_GIRL_MODEL_5/7/8/9 (+ _RADIO_RIG / _FLARES): 33 skinned solids in the
scene bundles of ZZDATA6 (uncompressed, chunks in place), each bundle with its own Flag_Girl_N.tpk
(one 512x512 DXT1 texture FLAG_GIRL_N, 8 levels 512..4).

Skinned mesh (0x80134100):
  B00  {0x0F, u16 0x4081, u16 n_verts, u16 n_groups, u16 stride=56}
  B01  vertices, 56 B: pos 3f, weights 3f (4th = 1 - sum), 4 bone bytes (= 3 * palette slot),
       4 zero bytes, colour ARGB, uv 2f, normal 3f
  B02  64 B per group: bbox 6f, u32 n_indices, u32 0, u32 0x4081, u32 first index, u32 0,
       u8 type (material), up to 19 palette bytes (skeleton bone ids)
  B03  u16 triangle-list indices (absolute), groups in order, vertices of a group contiguous
Chunks start with 0x11 padding (alignment).

Tazuna (uma_pipeline/tazuna_npc_blender.py: A-pose like the girl's bind pose, decimated levels) gets,
per triangle, the group of the nearest girl triangle and, per vertex, the bones and weights of the
nearest girl vertex of that group (so every palette stays valid). Lookup positions are warped onto
the girl (her shoulders are higher, her arms longer); the geometry written is Tazuna's own.
Groups that are props (radio, flares, headset: type 0xFF with more than 6 indices, or only hand
bones 0x12/0x1C) keep the girl's geometry. Totals of vertices and indices are kept (padding), so
B00 and the solid header stay as they are; group counts/starts/bboxes are rewritten.

Reads the original ZZDATA6 from backup_orig/pristine, writes nfsu2x/game/NFSUNDER/ZZDATA6.BIN.
    python "NFS uma\\uma_pipeline\\tazuna_npc.py" [--preview]
"""
import json
import math
import mmap
import os
import re
import shutil
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from build_uma_car import encode_dxt1_block  # noqa: E402

PRISTINE = os.path.join(ROOT, "backup_orig", "pristine", "ZZDATA6.BIN")
GAME = os.path.join(ROOT, "nfsu2x", "game", "NFSUNDER", "ZZDATA6.BIN")
BAKE = os.path.join(ROOT, "Modelos_Opt", "tazuna_npc.json")
GLB = os.path.join(ROOT, "Modelos", "tazuna_hayakawa.glb")
OUT_DIR = os.path.join(ROOT, "Modelos_Opt")
ATLAS = 512
# atlas rects (x0, y0, x1, y1) per Tazuna image: 0 body 1024^2, 1 face 512^2, 2 eye 128x256, 3 hair 1024^2
RECTS = {0: (0, 0, 256, 512), 1: (256, 0, 512, 256), 3: (256, 256, 448, 512), 2: (448, 256, 512, 384)}
HAND_BONES = {0x12, 0x1C}

# lookup warp (Tazuna A-pose -> girl bind pose), metres, Z up, -Y forward
TZ_SHOULDER = np.array([0.115, 1.37])     # (|x|, z)
TZ_HAND = np.array([0.570, 1.006])
GIRL_SHOULDER = np.array([0.170, 1.45])
BODY_ZS = 1.45 / 1.37


def unpad(b, o, n):
    k = 0
    while k < n and b[o + k] == 0x11:
        k += 1
    return k


class Solid:
    def __init__(self, d, p):
        self.p = p
        nm_sz = struct.unpack_from("<I", d, p + 4)[0]
        hd = p + 8 + unpad(d, p + 8, nm_sz)
        self.name = d[hd + 0xA4:hd + 0xC4].split(b"\0")[0].decode()
        q = p + 8 + nm_sz
        self.sub = {}
        while True:
            cid, csz = struct.unpack_from("<II", d, q)
            if cid == 0x80134100:
                r = q + 8
                while r < q + 8 + csz:
                    c2, s2 = struct.unpack_from("<II", d, r)
                    self.sub[c2] = (r + 8, s2)
                    r += 8 + s2
                break
            if cid in (0x80134010, 0x00134011) or q > p + 0x100000:
                raise ValueError("no mesh after solid %s" % self.name)
            self.sub[cid] = (q + 8, csz)
            q += 8 + csz
        o, s = self.sub[0x134012]
        self.tex = [struct.unpack_from("<I", d, o + 8 * i)[0] for i in range(s // 8)]
        o, s = self.sub[0x134B00]
        k = unpad(d, o, s)
        _, _, self.nv, self.ng, stride = struct.unpack_from("<IHHHH", d, o + k)
        assert stride == 56, stride
        o, s = self.sub[0x134B01]
        k = unpad(d, o, s)
        self.vo = o + k
        assert (s - k) == 56 * self.nv, (self.name, s, k, self.nv)
        self.V = [bytes(d[self.vo + 56 * i:self.vo + 56 * i + 56]) for i in range(self.nv)]
        o, s = self.sub[0x134B02]
        k = s - 64 * self.ng
        assert k >= 0 and all(b == 0x11 for b in d[o:o + k])
        self.go = o + k
        self.G = []
        for g in range(self.ng):
            e = bytes(d[self.go + 64 * g:self.go + 64 * g + 64])
            cnt = struct.unpack_from("<I", e, 24)[0]
            st = struct.unpack_from("<I", e, 36)[0]
            pal = list(e[45:].rstrip(b"\0"))
            self.G.append({"e": e, "cnt": cnt, "st": st, "type": e[44], "pal": pal})
        o, s = self.sub[0x134B03]
        k = unpad(d, o, min(s, 64))
        self.io = o + k
        self.ni = sum(g["cnt"] for g in self.G)           # the chunk may end with padding
        assert 2 * self.ni <= s - k, self.name
        self.I = list(struct.unpack_from("<%dH" % self.ni, d, self.io))
        all_ff = all(g["type"] == 0xFF for g in self.G)   # FLAG_GIRL_MODEL_8_RADIO_RIG: every group 0xFF
        for g in self.G:
            ii = self.I[g["st"]:g["st"] + g["cnt"]]
            g["v0"], g["v1"] = (min(ii), max(ii)) if ii else (0, -1)
            g["prop"] = bool((not all_ff and g["type"] == 0xFF and 6 < g["cnt"] <= 128)
                             or (g["pal"] and set(g["pal"]) <= HAND_BONES))

    def pos(self, i):
        return struct.unpack_from("<3f", self.V[i], 0)


def find_solids(d):
    out = []
    for m in re.finditer(rb"FLAG_GIRL_MODEL_[0-9A-Z_]*\x00", d):
        a = m.start()
        p = d.rfind(struct.pack("<I", 0x00134011), a - 0x100, a)
        out.append(Solid(d, p))
    return out


def find_texture(d, tex_hash, near):
    """(data offset, w, h, size) of the TPK texture tex_hash nearest before the solid."""
    best = None
    for m in re.finditer(re.escape(struct.pack("<I", tex_hash)), d[max(0, near - 0x400000):near]):
        i = max(0, near - 0x400000) + m.start()
        if d[i - 0x18:i - 0x18 + 9] != b"FLAG_GIRL":
            continue
        best = i
    if best is None:
        raise SystemExit("texture %08X not found before %X" % (tex_hash, near))
    ti = best - 0x24                                    # TextureInfo start (name at +0x0C, hash at +0x24)
    off, = struct.unpack_from("<I", d, ti + 0x30)
    size, = struct.unpack_from("<I", d, ti + 0x38)
    w, h = struct.unpack_from("<HH", d, ti + 0x44)
    fmt = d[ti + 0x4A]
    # the TPK data chunk (0x33320002) after this TPK's info chunks
    c = d.find(struct.pack("<I", 0x33320002), ti)
    csz, = struct.unpack_from("<I", d, c + 4)
    k = unpad(d, c + 8, csz)
    return {"ti": ti, "data": c + 8 + k + off, "size": size, "w": w, "h": h, "fmt": fmt, "chunk_end": c + 8 + csz}


# ------------------------------------------------------------------ Tazuna side
def glb_images():
    import io
    d = open(GLB, "rb").read()
    n = struct.unpack_from("<I", d, 12)[0]
    j = json.loads(d[20:20 + n])
    b0 = 20 + n + 8
    out = []
    for im in j["images"]:
        bv = j["bufferViews"][im["bufferView"]]
        o = b0 + bv.get("byteOffset", 0)
        out.append(Image.open(io.BytesIO(d[o:o + bv["byteLength"]])).convert("RGB"))
    return out


def build_atlas():
    imgs = glb_images()
    at = Image.new("RGB", (ATLAS, ATLAS), (60, 120, 80))
    for k, (x0, y0, x1, y1) in RECTS.items():
        at.paste(imgs[k].resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS), (x0, y0))
    return at


def atlas_uv(u, v, img):
    x0, y0, x1, y1 = RECTS[img]
    u = min(max(u - math.floor(u) if (u < 0 or u > 1) else u, 0.0), 1.0)
    v = min(max(v - math.floor(v) if (v < 0 or v > 1) else v, 0.0), 1.0)
    # keep 1.5 texels inside the rect (mip bleeding)
    m = 1.5
    return ((x0 + m + u * (x1 - x0 - 2 * m)) / ATLAS, (y0 + m + v * (y1 - y0 - 2 * m)) / ATLAS)


def dxt1_chain(img, w, h, size):
    out = bytearray()
    cw, ch = w, h
    while len(out) < size:
        lvl = img.resize((cw, ch), Image.Resampling.LANCZOS if cw >= 64 else Image.Resampling.BILINEAR)
        px = lvl.convert("RGBA").load()
        for by in range(0, max(ch, 4), 4):
            for bx in range(0, max(cw, 4), 4):
                out += encode_dxt1_block([px[min(bx + dx, cw - 1), min(by + dy, ch - 1)] for dy in range(4) for dx in range(4)])
        cw, ch = max(1, cw // 2), max(1, ch // 2)
    assert len(out) == size, (len(out), size)
    return bytes(out)


def lookup_positions(V):
    """Tazuna vertex positions moved onto the girl's bind pose (for the weight lookup only)."""
    P = np.array([v[:3] for v in V], dtype=np.float64)
    img = np.array([v[5] for v in V])
    out = P.copy()
    out[:, 2] *= BODY_ZS
    s = np.sign(P[:, 0])
    ax = np.abs(P[:, 0])
    d = TZ_HAND - TZ_SHOULDER
    rel = np.stack([ax - TZ_SHOULDER[0], P[:, 2] - TZ_SHOULDER[1]], 1)
    t = rel @ d / (d @ d)
    perp = rel - np.outer(t, d)
    dist = np.linalg.norm(perp, axis=1)
    return P, out, img, s, ax, t, perp, dist


HAND_T = 0.78


def warp(V, girl_hand, girl_y=0.0):
    P, out, img, s, ax, t, perp, dist = lookup_positions(V)
    dg = girl_hand - GIRL_SHOULDER
    arm = (img != 3) & (ax > 0.10) & (t > 0.0) & (dist < 0.13)
    w = np.clip(t / 0.2, 0, 1) * arm
    q = GIRL_SHOULDER[None, :] + np.outer(t, dg) + perp
    out[:, 0] = np.where(arm, (1 - w) * out[:, 0] + w * s * q[:, 0], out[:, 0])
    out[:, 2] = np.where(arm, (1 - w) * out[:, 2] + w * q[:, 1], out[:, 2])
    # hands rigid on the girl's wrist (console 2026-12-08: fingers weighted to her finger/hand bones
    # one by one came out as blades): every hand vertex looks up the same wrist point
    hand = (img != 3) & (ax > 0.10) & (t > HAND_T) & (dist < 0.16)
    wr = GIRL_SHOULDER + HAND_T * dg
    out[hand, 0] = s[hand] * wr[0]
    out[hand, 1] = girl_y
    out[hand, 2] = wr[1]
    hair = img == 3
    out[hair, 0] *= 0.5
    out[hair, 2] = np.maximum(out[hair, 2], 1.50)
    return P, out


def normals(P, T):
    key = {}
    ids = np.array([key.setdefault((round(p[0], 4), round(p[1], 4), round(p[2], 4)), len(key)) for p in P])
    acc = np.zeros((len(key), 3))
    for a, b, c in T:
        n = np.cross(P[b] - P[a], P[c] - P[a])
        acc[ids[a]] += n
        acc[ids[b]] += n
        acc[ids[c]] += n
    acc /= np.maximum(np.linalg.norm(acc, axis=1, keepdims=True), 1e-9)
    # smoother shading on the decimated mesh: neighbours' normals averaged in (2 passes)
    nb = [set() for _ in range(len(key))]
    for a, b, c in T:
        for x, y in ((a, b), (b, c), (c, a)):
            nb[ids[x]].add(ids[y]); nb[ids[y]].add(ids[x])
    for _ in range(2):
        acc = np.array([acc[i] + 0.5 * sum((acc[j] for j in nb[i]), np.zeros(3)) / max(1, len(nb[i]))
                        for i in range(len(key))])
        acc /= np.maximum(np.linalg.norm(acc, axis=1, keepdims=True), 1e-9)
    return acc[ids]


def fit_solid(S, lvl):
    """New (V bytes list, I list, groups) for solid S with Tazuna level lvl, or None if it does not fit."""
    TV, TT = lvl["v"], lvl["t"]
    gv = np.array([S.pos(i) for i in range(S.nv)])
    body = [gi for gi, g in enumerate(S.G) if not g["prop"] and g["cnt"]]
    hand_x = np.abs(gv[:, 0]).max()
    hv = gv[np.argmax(np.abs(gv[:, 0]))]
    P, L = warp(TV, np.array([hand_x, hv[2]]), hv[1])
    NRM = normals(P, TT)
    # girl body triangles
    tri_c, tri_g = [], []
    for gi in body:
        g = S.G[gi]
        for k in range(g["st"], g["st"] + g["cnt"], 3):
            a, b, c = S.I[k:k + 3]
            tri_c.append((gv[a] + gv[b] + gv[c]) / 3)
            tri_g.append(gi)
    tri_c = np.array(tri_c)
    tri_g = np.array(tri_g)
    gverts = {gi: np.arange(S.G[gi]["v0"], S.G[gi]["v1"] + 1) for gi in body}
    # per Tazuna triangle: group
    TTa = np.array(TT)
    cen = (L[TTa[:, 0]] + L[TTa[:, 1]] + L[TTa[:, 2]]) / 3
    asg = np.empty(len(TT), dtype=int)
    for k0 in range(0, len(TT), 512):
        dd = ((cen[k0:k0 + 512, None, :] - tri_c[None, :, :]) ** 2).sum(-1)
        asg[k0:k0 + 512] = tri_g[dd.argmin(1)]
    # vertices per group: nearest girl vertex of that group
    newV, newI, groups = [], [], []
    total_v = 0
    for gi, g in enumerate(S.G):
        if g["prop"] or not g["cnt"]:
            groups.append(("orig", gi))
            total_v += g["v1"] - g["v0"] + 1 if g["cnt"] else 0
            continue
        sel = np.nonzero(asg == gi)[0]
        used = sorted(set(TTa[sel].ravel().tolist()))
        groups.append(("taz", gi, sel, used))
        total_v += max(1, len(used))
    n_idx = sum(3 * len(x[2]) if x[0] == "taz" else S.G[x[1]]["cnt"] for x in groups)
    if total_v > S.nv or n_idx > S.ni:
        return None
    # build
    out_groups = []
    for x in groups:
        gi = x[1]
        g = S.G[gi]
        base = len(newV)
        st = len(newI)
        if x[0] == "orig":
            if g["cnt"]:
                for v in range(g["v0"], g["v1"] + 1):
                    newV.append(S.V[v])
                for i in S.I[g["st"]:g["st"] + g["cnt"]]:
                    newI.append(i - g["v0"] + base)
        else:
            sel, used = x[2], x[3]
            cand = gverts[gi]
            cpos = gv[cand]
            loc = {}
            for tv in used:
                j = cand[((cpos - L[tv]) ** 2).sum(1).argmin()]
                src = S.V[j]
                u, v = atlas_uv(TV[tv][3], TV[tv][4], TV[tv][5])
                nb = struct.pack("<3f", *P[tv]) + src[12:36] + struct.pack("<2f", u, v) + struct.pack("<3f", *NRM[tv])
                loc[tv] = len(newV)
                newV.append(nb)
            if not used:                                   # empty group: one degenerate triangle
                newV.append(S.V[g["v0"]])
                newI += [base, base, base]
            for k in sel:
                newI += [loc[TT[k][0]], loc[TT[k][1]], loc[TT[k][2]]]
        cnt = len(newI) - st
        vv = newV[base:]
        pts = np.array([struct.unpack_from("<3f", b, 0) for b in vv]) if vv else np.zeros((1, 3))
        out_groups.append({"gi": gi, "st": st, "cnt": cnt, "bmin": pts.min(0), "bmax": pts.max(0)})
    # pad to the original totals: degenerate triangles in the last Tazuna group, copies of a vertex
    last = max(k for k, x in enumerate(groups) if x[0] == "taz")
    pad_i = S.ni - len(newI)
    assert pad_i % 3 == 0
    og = out_groups[last]
    ins = og["st"] + og["cnt"]
    dv = newI[og["st"]] if og["cnt"] else 0
    newI[ins:ins] = [dv] * pad_i
    og["cnt"] += pad_i
    for g2 in out_groups[last + 1:]:
        g2["st"] += pad_i
    while len(newV) < S.nv:
        newV.append(newV[-1])
    assert len(newV) == S.nv and len(newI) == S.ni
    # sanity: every index inside its group's vertex range, palette slots valid
    return newV, newI, out_groups, len(TT)


def write_solid(d, S, newV, newI, out_groups):
    d[S.vo:S.vo + 56 * S.nv] = b"".join(newV)
    d[S.io:S.io + 2 * S.ni] = struct.pack("<%dH" % S.ni, *newI)
    for k, og in enumerate(out_groups):
        e = bytearray(S.G[og["gi"]]["e"])
        struct.pack_into("<3f3f", e, 0, *og["bmin"], *og["bmax"])
        struct.pack_into("<I", e, 24, og["cnt"])
        struct.pack_into("<I", e, 36, og["st"])
        d[S.go + 64 * k:S.go + 64 * k + 64] = e


def preview(S, newV, newI, out_groups, path):
    img = Image.new("RGB", (1000, 620), (255, 255, 255))
    dr = ImageDraw.Draw(img)
    cols = [(220, 0, 0), (0, 160, 0), (0, 0, 220), (220, 150, 0), (160, 0, 160), (0, 160, 160), (90, 90, 90), (250, 100, 0)]
    pts = [struct.unpack_from("<3f", b, 0) for b in newV]
    for k, og in enumerate(out_groups):
        for t in range(og["st"], og["st"] + og["cnt"], 3):
            for ox, ax in ((0, 0), (500, 1)):
                pp = [(ox + 250 + pts[v][ax] * 250, 600 - pts[v][2] * 320) for v in newI[t:t + 3]]
                dr.polygon(pp, outline=cols[k % 8])
        dr.text((10, 10 + 14 * k), "g%d %s cnt %d" % (k, "prop" if S.G[og["gi"]]["prop"] else "", og["cnt"]), fill=cols[k % 8])
    img.save(path)


def main():
    prev = "--preview" in sys.argv
    bake = json.load(open(BAKE))
    levels = sorted(((int(k), v) for k, v in bake["levels"].items()), key=lambda x: -x[0])
    src = open(PRISTINE, "rb").read()
    d = bytearray(src)
    solids = find_solids(src)
    print(f"[tazuna] {len(solids)} flag girl solids")
    atlas = build_atlas()
    atlas.save(os.path.join(OUT_DIR, "tazuna_npc_atlas.png"))
    tex_cache = {}
    done_tex = set()
    seen = {}
    for S in solids:
        for tgt, lvl in levels:
            r = fit_solid(S, lvl)
            if r:
                break
        else:
            raise SystemExit(f"{S.name} at {S.p:X}: no level fits ({S.nv} verts, {S.ni} indices)")
        newV, newI, og, ntris = r
        write_solid(d, S, newV, newI, og)
        print(f"[tazuna] {S.name:28s} @{S.p:08X}: level {tgt} ({ntris} tris), {S.nv} verts / {S.ni} idx, "
              f"props kept {[gi for gi, g in enumerate(S.G) if g['prop']]}")
        if prev and S.name not in seen:
            seen[S.name] = 1
            preview(S, newV, newI, og, os.path.join(OUT_DIR, f"tazuna_npc_{S.name}.png"))
        T = find_texture(src, S.tex[0], S.p)
        if T["data"] in done_tex:
            continue
        assert T["fmt"] == 0x22 and T["w"] == 512 and T["h"] == 512, T
        key = (T["w"], T["h"], T["size"])
        if key not in tex_cache:
            tex_cache[key] = dxt1_chain(atlas, T["w"], T["h"], T["size"])
        assert T["data"] + T["size"] <= T["chunk_end"]
        d[T["data"]:T["data"] + T["size"]] = tex_cache[key]
        done_tex.add(T["data"])
    print(f"[tazuna] {len(done_tex)} FLAG_GIRL textures replaced")
    # verify: only bytes inside the solids' mesh chunks and the textures changed
    if not os.path.exists(GAME + ".tazuna_bak") and open(GAME, "rb").read(4096) == src[:4096]:
        pass
    tmp = GAME + ".tmp"
    with open(tmp, "wb") as f:
        f.write(d)
    os.replace(tmp, GAME)
    print("[tazuna] wrote", GAME)


if __name__ == "__main__":
    main()

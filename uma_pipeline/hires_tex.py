r"""High-resolution atlas of an Uma (step "tex" of uma_build.py), loaded by nv2a_gl.c instead of
the 128x128 atlas that lives in ZZDATA (e.g. MIATA_BADGING / FOCUS_BADGING).

The 128x128 atlas (patch_car.build_atlas_128x128) is a 3x2 grid of the model's textures; the UVs
point into that grid in normalised units. This builds the same grid at SIZE x SIZE (every tile edge
is the 128 one times SIZE/128, so the UV boxes are identical) and writes it as DXT1 with a full mip
chain.

The game uploads the 128 atlas as a 128x128 DXT1 texture. nv2a_gl.c hashes the 8192 bytes of every
such upload (FNV-1a 64) and, when the hash matches the `sig` stored in one of these files, uploads
the high-resolution one instead. The sig is taken from the atlas that is really in ZZDATA right now,
so this runs after the "patch" step.

Output: NFS uma\nfsu2x\uma_tex\<id>.utex  ->  sdmc:/switch/nfsu2x/uma_tex/<id>.utex
Format (little endian): "UMAT", u32 version=1, u64 sig, u32 width, u32 height,
u32 levels, then the DXT1 levels back to back (largest first).
Pixels: config "hires_source" (the original .glb, when Blender shrank the images of the baked one),
else the baked *_2400.glb.
"""
import io
import json
import os
import struct
import time

from PIL import Image

from common import H, NFS, UTEX_DIR, zdir_entry, zz_path, texture_table
from build_uma_car import load_glb, encode_dxt1_block, xbe_jdlz_exact

SIZE = 2048


def glb_images(path):
    d = open(path, "rb").read()
    n = struct.unpack_from("<I", d, 12)[0]
    j = json.loads(d[20:20 + n])
    bin0 = 20 + n + 8
    out = []
    for im in j["images"]:
        bv = j["bufferViews"][im["bufferView"]]
        o = bin0 + bv.get("byteOffset", 0)
        out.append(Image.open(io.BytesIO(d[o:o + bv["byteLength"]])).convert("RGBA"))
    return out


def fnv1a64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def build_atlas(images, used_img_idxs, size):
    """build_atlas_128x128 scaled by size/128 (same grid, same UV boxes)."""
    k = size // 128
    atlas = Image.new("RGBA", (size, size), (255, 200, 220, 255))
    xs = [(0, 42), (42, 84), (84, 128)]
    ys = [(0, 64), (64, 128)]
    for slot, img_idx in enumerate(used_img_idxs):
        x0, x1 = xs[slot % 3]
        y0, y1 = ys[slot // 3]
        tile = images[img_idx].convert("RGBA").resize(((x1 - x0) * k, (y1 - y0) * k), Image.Resampling.LANCZOS)
        atlas.paste(tile, (x0 * k, y0 * k))
    return atlas


def encode_dxt1(img):
    w, h = img.size
    px = img.load()
    out = bytearray()
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            out.extend(encode_dxt1_block([px[bx + dx, by + dy] for dy in range(4) for dx in range(4)]))
    return bytes(out)


def atlas128_level0(car, atlas_hash):
    """Level 0 (8192 B) of the 128x128 atlas as it is in ZZDATA now."""
    zz, sector, size = zdir_entry(car, "TEXTURES")
    with open(zz_path(zz), "rb") as f:
        f.seek(sector * 2048)
        tex = f.read(size)
    h3, n = texture_table(tex)
    for k in range(n):
        th, off, csz, usz, f4, f5 = struct.unpack_from("<6I", tex, h3 + k * 24)
        if th == atlas_hash:
            data = xbe_jdlz_exact(tex[off:off + csz])[:usz]
            return data[:128 * 128 // 2]
    raise SystemExit(f"atlas 0x{atlas_hash:08X} not found in {car} TEXTURES (run the patch step)")


def run(cfg):
    os.makedirs(UTEX_DIR, exist_ok=True)
    name = cfg["id"]
    t0 = time.time()
    level0 = atlas128_level0(cfg["car"], H(cfg["texture"]["hash"]))
    sig = fnv1a64(level0)
    images, groups = load_glb(cfg["out_glb"])
    if cfg.get("hires_source"):
        hi = glb_images(os.path.join(NFS, cfg["hires_source"]))
        assert len(hi) == len(images), (len(hi), len(images))
        for a, b in zip(images, hi):  # same image, same aspect
            assert abs(a.size[0] / a.size[1] - b.size[0] / b.size[1]) < 1e-6, (a.size, b.size)
        images = hi
    sorted_grps = sorted(groups.items(), key=lambda kv: len(kv[1]["indices"]), reverse=True)
    used = [img_idx for img_idx, _ in sorted_grps]
    atlas = build_atlas(images, used, SIZE)
    atlas.save(os.path.join(UTEX_DIR, f"{name}_preview.png"))
    levels = []
    dim = SIZE
    while dim >= 4:
        lvl = atlas if dim == SIZE else atlas.resize((dim, dim), Image.Resampling.BOX)
        levels.append(encode_dxt1(lvl))
        dim //= 2
    path = os.path.join(UTEX_DIR, f"{name}.utex")
    with open(path, "wb") as f:
        f.write(b"UMAT" + struct.pack("<IQIII", 1, sig, SIZE, SIZE, len(levels)))
        for lv in levels:
            f.write(lv)
    print(f"  {name}: sig=0x{sig:016X} {SIZE}x{SIZE} {len(levels)} mips -> {path} "
          f"({os.path.getsize(path)} B, {time.time() - t0:.1f} s)")

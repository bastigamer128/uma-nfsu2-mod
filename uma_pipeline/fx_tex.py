"""Crash sparks -> carrots (step "tex" of uma_build.py, shared by every Uma).

The game's spark sprite is XE_SPARKSA in Global\\InGameTextures.tpk: 128x64, a 4x2 flipbook of
32x32 frames, drawn additively (black = nothing). nv2a_gl.c recognises it by a hash of its
level 0 (SPARKS_SIG below, checked here against the disc) and uploads this RGBA file instead:
nfsu2x\\uma_tex\\sparks.rgba (128*64*4 bytes, RGBA, colour premultiplied on black).
"""
import math
import os
import struct

from PIL import Image

from common import NFS, UTEX_DIR, PRISTINE

SRC = os.path.join(NFS, "fx_src", "carrot.png")
OUT = os.path.join(UTEX_DIR, "sparks.rgba")
# Global\InGameTextures.tpk inside the ZZDATA2 file of ZDIR hash 0x36B86719 (sector 0x432A)
TPK_SECTOR, TPK_DATA, SPARKS_OFF, SPARKS_SIZE = 0x432A, 0xBC00, 0x5D400, 8192


def fnv1a(b):
    h = 0x811C9DC5
    for x in b:
        h = ((h ^ x) * 0x01000193) & 0xFFFFFFFF
    return h


def original_sig():
    with open(os.path.join(PRISTINE, "ZZDATA2.BIN"), "rb") as f:
        f.seek(TPK_SECTOR * 2048 + TPK_DATA + SPARKS_OFF)
        return fnv1a(f.read(SPARKS_SIZE))


def frame(carrot, k):
    """Frame k of 8: a carrot pops out (grows, spins) and fades; small ones fly off."""
    fr = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    t = k / 7.0
    size = int(14 + 14 * min(1.0, t * 2.5))
    fade = 1.0 if t < 0.55 else max(0.15, 1.0 - (t - 0.55) / 0.45)
    c = carrot.resize((size, size), Image.LANCZOS).rotate(-25 + 50 * t, resample=Image.BICUBIC, expand=False)
    fr.alpha_composite(c, ((32 - size) // 2, (32 - size) // 2))
    if k >= 2:   # two little ones flying out
        s = 9
        small = carrot.resize((s, s), Image.LANCZOS)
        d = 4 + 9 * t
        for ang in (40, 200):
            x = int(16 + d * math.cos(math.radians(ang)) - s / 2)
            y = int(16 + d * math.sin(math.radians(ang)) - s / 2)
            fr.alpha_composite(small, (max(0, min(32 - s, x)), max(0, min(32 - s, y))))
    px = fr.load()
    for y in range(32):
        for x in range(32):
            r, g, b, a = px[x, y]
            m = a / 255.0 * fade
            px[x, y] = (int(r * m), int(g * m), int(b * m), int(a * fade))
    return fr


def run():
    sig = original_sig()
    carrot = Image.open(SRC).convert("RGBA")
    carrot = carrot.crop(carrot.getbbox())
    w, h = carrot.size
    sq = Image.new("RGBA", (max(w, h),) * 2, (0, 0, 0, 0))
    sq.alpha_composite(carrot, ((sq.width - w) // 2, (sq.height - h) // 2))
    atlas = Image.new("RGBA", (128, 64), (0, 0, 0, 0))
    for k in range(8):
        atlas.alpha_composite(frame(sq, k), ((k % 4) * 32, (k // 4) * 32))
    os.makedirs(UTEX_DIR, exist_ok=True)
    data = struct.pack("<4sII", b"USPK", sig, 0) + atlas.tobytes()
    with open(OUT, "wb") as f:
        f.write(data)
    atlas.resize((512, 256), Image.NEAREST).save(os.path.join(NFS, "Modelos_Opt", "sparks_carrots_preview.png"))
    print(f"  sparks.rgba: XE_SPARKSA firma 0x{sig:08X}, {len(data)} B -> {OUT}")
    return sig


if __name__ == "__main__":
    run()

"""FINAL SPURT cut-in textures, one per Uma (ultimate, 2026-12-08; approved preview ultimate_preview.py).

python -I uma_pipeline/cutin_tex.py [id ...]
Reads Modelos_Opt/<id>_cutin.png (portrait_pose.py + cutin_post.py) and umas/<id>.json (name, logo colour)
and writes nfsu2x/uma_tex/cutin_<id>.rgba:
    "UCUT", u32 w, u32 h, u8 r, g, b, 0 (the band colour), u32 nitems,
    nitems x { u16 x, y, w, h; i16 ox, oy }, then w*h RGBA8 (straight alpha).
Items: 0 = portrait (870x435 like the preview; ox/oy 0), 1 = the texts "ULTIMATE / FINAL SPURT! / name"
(ox/oy = its top left relative to the text pen (tx, ty) of the preview: "FINAL SPURT!" baseline at ty),
2 = a white block for the shapes. uma_render.c (uma_rt_cutin_*) loads it into the HUD texture.
"""
import glob
import json
import os
import struct
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F = "C:/Windows/Fonts/"
f_big = ImageFont.truetype(F + "impact.ttf", 92)
f_name = ImageFont.truetype(F + "arialbi.ttf", 34)
f_tag = ImageFont.truetype(F + "ariblk.ttf", 20)
GOLD = (255, 204, 48, 255)
WHITE = (255, 255, 255, 255)
TW, TH = 1024, 640


def hexcol(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def texts(name):
    cv = Image.new("RGBA", (900, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(cv)
    tx, ty = 20, 160
    d.text((tx + 4, ty - 118 + 4), "ULTIMATE", font=f_tag, fill=(0, 0, 0, 160))
    d.text((tx, ty - 118), "ULTIMATE", font=f_tag, fill=GOLD)
    d.text((tx, ty), "FINAL SPURT!", font=f_big, fill=WHITE, anchor="ls", stroke_width=6, stroke_fill=(30, 10, 20, 255))
    d.text((tx, ty), "FINAL SPURT!", font=f_big, fill=GOLD, anchor="ls")
    d.text((tx + 6, ty + 42), name, font=f_name, fill=WHITE, anchor="ls", stroke_width=3, stroke_fill=(30, 10, 20, 255))
    l, t, r, b = cv.getbbox()
    return cv.crop((l, t, r, b)), l - tx, t - ty


def one(cfg):
    uid = cfg["id"]
    src = os.path.join(ROOT, "Modelos_Opt", uid + "_cutin.png")
    por = Image.open(src).convert("RGBA")
    s = 870.0 / por.width
    por = por.resize((870, int(round(por.height * s))), Image.LANCZOS)
    txt, ox, oy = texts(cfg["name"])
    col = hexcol(cfg.get("logo", {}).get("colors", ["#D62434"])[-1])
    tex = Image.new("RGBA", (TW, TH), (0, 0, 0, 0))
    tex.paste(por, (0, 0))
    ty0 = por.height + 8
    assert txt.width <= TW - 24 and ty0 + txt.height <= TH, (txt.size, ty0)
    tex.paste(txt, (0, ty0))
    tex.paste(Image.new("RGBA", (8, 8), WHITE), (TW - 12, ty0))
    items = [(0, 0, por.width, por.height, 0, 0),
             (0, ty0, txt.width, txt.height, ox, oy),
             (TW - 12, ty0, 8, 8, 0, 0)]
    out = os.path.join(ROOT, "nfsu2x", "uma_tex", "cutin_%s.rgba" % uid)
    with open(out, "wb") as f:
        f.write(b"UCUT" + struct.pack("<II4BI", TW, TH, col[0], col[1], col[2], 0, len(items)))
        for it in items:
            f.write(struct.pack("<4H2h", *it))
        f.write(tex.tobytes())
    print("[cutin] %-16s colour %s text %dx%d at (%d, %d) -> %s" % (uid, col, txt.width, txt.height, ox, oy, out))


def main():
    cfgs = [json.load(open(p, encoding="utf-8")) for p in glob.glob(os.path.join(ROOT, "umas", "*.json"))]
    cfgs.sort(key=lambda c: c["index"])
    want = set(sys.argv[1:])
    for c in cfgs:
        if not want or c["id"] in want:
            one(c)


if __name__ == "__main__":
    main()

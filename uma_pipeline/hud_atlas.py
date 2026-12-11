"""Uma HUD: the glyph atlas of the PACE panel (approved mockup, hud_mockup.py).

Writes nfsu2-sw/xboxrecomp/src/nv2a_gl/uma_hud_atlas.h: an alpha atlas (one byte a
texel), a solid white block for the shapes, the big italic digits (with their pen
offsets and advance) and the panel's fixed words already placed in 1280x720 picture
pixels, exactly where the mockup put them. uma_render.c (uma_rt_hud_build) lays out
the rest. Run: python uma_pipeline\\hud_atlas.py [--preview out.png]
"""
import os
import sys
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "..", "nfsu2-sw", "xboxrecomp", "src", "nv2a_gl",
                                    "uma_hud_atlas.h"))
PORTRAITS_DIR = os.path.normpath(os.path.join(HERE, "..", "Modelos_Opt"))
F = "C:/Windows/Fonts/"
BIG = ImageFont.truetype(F + "arialbi.ttf", 52)
MID = ImageFont.truetype(F + "arialbi.ttf", 17)
SMALL = ImageFont.truetype(F + "arialbi.ttf", 13)
HDR = ImageFont.truetype(F + "arialbd.ttf", 13)

# panel, as in hud_mockup.py
X0, Y0, X1, Y1 = 945, 570, 1250, 676
PX0, PY0 = 1098, 538          # the "R3 FINAL SPURT!" pill above the panel (ultimate_preview.py)
WORDS = [  # name, text, font, (x, y), anchor
    ("PACE", "PACE", SMALL, (X0 + 118, Y0 + 5), "la"),
    ("KMH", "km/h", SMALL, (X1 - 80, Y0 + 56), "ls"),
    ("RUN", "RUN", MID, (X0 + 120, Y0 + 71), "lm"),
    ("SPRINT", "SPRINT", MID, (X0 + 120, Y0 + 71), "lm"),
    ("SPURT", "FINAL SPURT", SMALL, (X0 + 26, Y0 + 92), "lm"),
    ("FRONT", "FRONT RUNNER", HDR, (X0 + 178, Y0 - 11), "mm"),
    ("PACEC", "PACE CHASER",  HDR, (X0 + 178, Y0 - 11), "mm"),
    ("LATE",  "LATE SURGER",  HDR, (X0 + 178, Y0 - 11), "mm"),
    ("END",   "END CLOSER",   HDR, (X0 + 178, Y0 - 11), "mm"),
    # FINAL SPURT (ultimate, 2026-12-08): state label during the sprint, the R3 prompt pill
    ("SPURTS", "SPURT!", MID, (X0 + 120, Y0 + 71), "lm"),
    ("PROMPT", "FINAL SPURT!", SMALL, (PX0 + 30, PY0 + 12), "lm"),
]
# Exact g_uma_defs[0..13] order from uma_frames.h
PORTRAITS = [
    "haru_urara_portrait.png",
    "agnes_tachyon_portrait.png",
    "gold_ship_portrait.png",
    "tokai_teio_portrait.png",
    "maruzensky_portrait.png",
    "silence_suzuka_portrait.png",
    "sakura_bakushin_portrait.png",
    "kitasan_black_portrait.png",
    "tm_opera_o_portrait.png",
    "meisho_doto_portrait.png",
    "maruzensky_race_portrait.png",
    "rice_shower_portrait.png",
    "fukukitaru_portrait.png",
    "tannhauser_portrait.png",
]
PORTRAIT_SZ = 64
AW, AH = 512, 256
PAD = 2


def glyph(text, font, anchor, at=(0, 0)):
    """RGBA bitmap of white text with alpha drawn at `at` with `anchor`, and its box."""
    l, t, r, b = font.getbbox(text, anchor=anchor)
    l, t = int(l) - 1, int(t) - 1
    r, b = int(r) + 2, int(b) + 2
    alpha = Image.new("L", (r - l, b - t), 0)
    ImageDraw.Draw(alpha).text((-l, -t), text, font=font, fill=255, anchor=anchor)
    im = Image.new("RGBA", alpha.size, (255, 255, 255, 0))
    im.putalpha(alpha)
    return im, (at[0] + l, at[1] + t)


def portrait_badge(path, sz=PORTRAIT_SZ):
    """Circular Uma portrait badge with dark backing and lime-green ring."""
    src = Image.open(path).convert("RGBA")
    w, h = src.size
    side = min(w, h)
    # Center-crop upper square (face/ears)
    left = (w - side) // 2
    top = 0 if h > w else (h - side) // 2
    src = src.crop((left, top, left + side, top + side)).resize((sz, sz), Image.LANCZOS)

    # Supersampled circular mask & lime ring
    S = 4
    mask = Image.new("L", (sz * S, sz * S), 0)
    ImageDraw.Draw(mask).ellipse((2 * S, 2 * S, (sz - 2) * S - 1, (sz - 2) * S - 1), fill=255)
    mask = mask.resize((sz, sz), Image.LANCZOS)

    bg = Image.new("RGBA", (sz, sz), (24, 36, 30, 255))
    bg.alpha_composite(src)

    ring = Image.new("RGBA", (sz * S, sz * S), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse((1 * S, 1 * S, (sz - 1) * S - 1, (sz - 1) * S - 1),
                                 outline=(157, 247, 60, 255), width=3 * S)
    ring = ring.resize((sz, sz), Image.LANCZOS)

    out = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    out.paste(bg, (0, 0), mask)
    out = Image.alpha_composite(out, ring)
    return out


def main():
    atlas = Image.new("RGBA", (AW, AH), (0, 0, 0, 0))
    x, y, row_h = PAD, PAD, 0
    items = []

    def place(name, im, dst, extra=""):
        nonlocal x, y, row_h
        w, h = im.size
        if x + w + PAD > AW:
            x, y, row_h = PAD, y + row_h + PAD, 0
        assert y + h + PAD <= AH, f"atlas full at {name} ({y + h + PAD} > {AH})"
        atlas.paste(im, (x, y))
        items.append((name, x, y, w, h, dst[0], dst[1], extra))
        x += w + PAD
        row_h = max(row_h, h)

    place("SOLID", Image.new("RGBA", (8, 8), (255, 255, 255, 255)), (0, 0))
    for d in "0123456789":
        im, off = glyph(d, BIG, "ls")                 # pen at the baseline, (0, 0)
        adv = BIG.getlength(d)
        place("D" + d, im, off, adv)
    for name, text, font, at, anchor in WORDS:
        im, off = glyph(text, font, anchor, at)
        place(name, im, off)
    # the R3 button of the prompt: white disc, dark "R3"
    S = 4
    btn = Image.new("RGBA", (18 * S, 18 * S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(btn)
    bd.ellipse((0, 0, 18 * S - 1, 18 * S - 1), fill=(255, 255, 255, 255))
    bd.text((9 * S, 9 * S), "R3", font=ImageFont.truetype(F + "arialbi.ttf", 13 * S), fill=(20, 20, 20, 255), anchor="mm")
    place("R3", btn.resize((18, 18), Image.LANCZOS), (PX0 + 5, PY0 + 3))
    # Start portraits on a clean row
    x, y, row_h = PAD, y + row_h + PAD, 0
    for idx, fname in enumerate(PORTRAITS):
        im = portrait_badge(os.path.join(PORTRAITS_DIR, fname))
        place("PORTRAIT%d" % idx, im, (0, 0))

    px = atlas.tobytes()
    with open(OUT, "w", newline="\n") as f:
        f.write("/* GENERATED by NFS uma\\uma_pipeline\\hud_atlas.py -- do not edit.\n"
                " * Uma HUD RGBA8 atlas (4 bytes/texel) and its items: atlas rect,\n"
                " * and dx/dy = the item's top left in 1280x720 picture pixels (words) or\n"
                " * relative to the pen on the baseline (digits, adv = advance). */\n")
        f.write("#pragma once\n#include <stdint.h>\n\n")
        f.write("#define UMA_HUD_AW %d\n#define UMA_HUD_AH %d\n" % (AW, AH))
        f.write("#define UMA_HUD_X0 %d\n#define UMA_HUD_Y0 %d\n#define UMA_HUD_X1 %d\n#define UMA_HUD_Y1 %d\n\n"
                % (X0, Y0, X1, Y1))
        f.write("typedef struct { uint16_t x, y, w, h; float dx, dy, adv; } UmaHudItem;\n\n")
        f.write("enum { UMA_HUD_SOLID, UMA_HUD_D0, UMA_HUD_PACE = UMA_HUD_D0 + 10, UMA_HUD_KMH,\n"
                "       UMA_HUD_RUN, UMA_HUD_SPRINT, UMA_HUD_SPURT, UMA_HUD_FRONT,\n"
                "       UMA_HUD_PACEC, UMA_HUD_LATE, UMA_HUD_END,\n"
                "       UMA_HUD_SPURTS, UMA_HUD_PROMPT, UMA_HUD_R3,\n"
                "       UMA_HUD_PORTRAIT0, UMA_HUD_ITEMS = UMA_HUD_PORTRAIT0 + %d };\n\n" % len(PORTRAITS))
        f.write("static const UmaHudItem g_uma_hud_items[UMA_HUD_ITEMS] = {\n")
        for name, ax, ay, w, h, dx, dy, adv in items:
            f.write("    { %3d, %3d, %3d, %3d, %7.1ff, %7.1ff, %6.2ff },  /* %s */\n"
                    % (ax, ay, w, h, dx, dy, adv or 0.0, name))
        f.write("};\n\n")
        f.write("static const uint8_t g_uma_hud_atlas[UMA_HUD_AW * UMA_HUD_AH * 4] = {\n")
        for i in range(0, len(px), 32):
            f.write("    " + ",".join(str(v) for v in px[i:i + 32]) + ",\n")
        f.write("};\n")
    print("wrote", OUT, len(items), "items")
    if len(sys.argv) > 2 and sys.argv[1] == "--preview":
        atlas.save(sys.argv[2])


if __name__ == "__main__":
    main()

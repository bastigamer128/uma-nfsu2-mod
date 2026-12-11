"""Preview of the Uma "ultimate" (FINAL SPURT skill) over the approved HUD mockup.

python -I uma_pipeline/ultimate_preview.py [portrait.png] [name] [r,g,b]
-> ultimate_preview.gif, ultimate_preview_cutin.png, ultimate_preview_sprint.png (in NFS uma/)

Timeline (25 fps): the FINAL SPURT bar fills and turns gold ("PRESS R3"), white flash, cut-in
(slanted band in the Uma's colour, portrait slides in, speed lines, "FINAL SPURT!"), then the
sprint: speed lines from the edges, gold vignette, speed going up, bar draining over the 5 s.
"""
import math
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
portrait = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "Modelos_Opt", "maruzensky_race_portrait.png")
uname = sys.argv[2] if len(sys.argv) > 2 else "Maruzensky"
ucol = tuple(int(v) for v in sys.argv[3].split(",")) if len(sys.argv) > 3 else (214, 36, 52)

base = Image.open(os.path.join(ROOT, "hud_mockup.jpg")).convert("RGBA")
W, H = base.size
# the mockup already has the PACE panel: cover it with the road to its left (feathered), the
# panel is drawn fresh on every frame (no ghost when the frame is zoomed)
_src = base.crop((700, 556, 940, 694))
_m = Image.new("L", _src.size, 0)
ImageDraw.Draw(_m).rectangle([10, 10, _src.size[0] - 10, _src.size[1] - 10], fill=255)
_m = _m.filter(ImageFilter.GaussianBlur(6))
base.paste(_src, (935, 556), _m)
base.paste(_src, (1110, 556), _m)
base.paste(_src, (1160, 556), _m)
por = Image.open(portrait).convert("RGBA")

F = "C:/Windows/Fonts/"
f_big = ImageFont.truetype(F + "impact.ttf", 92)
f_name = ImageFont.truetype(F + "arialbi.ttf", 34)
f_tag = ImageFont.truetype(F + "ariblk.ttf", 20)
f_num = ImageFont.truetype(F + "arialbi.ttf", 52)
f_mid = ImageFont.truetype(F + "arialbi.ttf", 17)
f_small = ImageFont.truetype(F + "arialbi.ttf", 13)

GREEN = (176, 236, 60, 255)
CYAN = (40, 190, 230, 255)
GOLD = (255, 204, 48, 255)
WHITE = (255, 255, 255, 255)

FPS = 25
T_FILL, T_FLASH, T_OUT, T_END = 24, 25, 62, 118
random.seed(7)


def ease_out(t):
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


def panel(d, speed, state, state_col, bar, bar_col, prompt, t):
    x0, y0, x1, y1 = 945, 570, 1250, 676
    sl = 14
    d.polygon([(x0 + sl, y0), (x1, y0), (x1 - sl, y1), (x0, y1)], fill=(10, 14, 12, 238))
    edge = GOLD if state_col == GOLD else GREEN
    d.line([(x0 + sl, y0), (x1, y0)], fill=edge, width=3)
    d.line([(x0, y1), (x1 - sl, y1)], fill=edge, width=3)
    for k, (a, b) in enumerate(((26, 92), (20, 76), (14, 58))):
        yy = y0 + 24 + k * 12
        d.line([(x0 + a, yy), (x0 + b, yy)], fill=edge, width=3)
    d.text((x0 + 118, y0 + 5), "PACE", font=f_small, fill=WHITE)
    d.text((x1 - 86, y0 + 58), "%d" % speed, font=f_num, fill=edge, anchor="rs")
    d.text((x1 - 80, y0 + 56), "km/h", font=f_small, fill=WHITE, anchor="ls")
    d.polygon([(x0 + 112, y0 + 63), (x1 - 34, y0 + 63), (x1 - 38, y0 + 79), (x0 + 108, y0 + 79)], fill=(0, 0, 0, 235))
    d.text((x0 + 120, y0 + 71), state, font=f_mid, fill=state_col, anchor="lm")
    d.text((x0 + 26, y0 + 92), "FINAL SPURT", font=f_small, fill=WHITE, anchor="lm")
    bx0, by0, bx1, by1 = x0 + 126, y0 + 88, x1 - 30, y0 + 96
    d.rectangle([bx0, by0, bx1, by1], fill=(30, 40, 45, 230))
    if bar > 0:
        d.rectangle([bx0, by0, bx0 + int((bx1 - bx0) * bar), by1], fill=bar_col)
        if bar_col == GOLD:     # shimmer running along the full bar
            sx = bx0 + int(((t * 9) % 60) / 60 * (bx1 - bx0))
            d.rectangle([sx, by0, min(sx + 14, bx1), by1], fill=(255, 250, 210, 255))
    if prompt:
        px0, py0, px1, py1 = 1098, 538, 1240, 562
        d.rounded_rectangle([px0, py0, px1, py1], 11, fill=(10, 14, 12, 230), outline=GOLD, width=2)
        d.ellipse([px0 + 5, py0 + 3, px0 + 23, py0 + 21], fill=WHITE)
        d.text((px0 + 14, py0 + 12), "R3", font=f_small, fill=(20, 20, 20, 255), anchor="mm")
        d.text((px0 + 30, py0 + 12), "FINAL SPURT!", font=f_small, fill=GOLD, anchor="lm")


def zoomed(im, z, cx=640, cy=520):
    if z <= 1.0:
        return im.copy()
    w, h = int(W / z), int(H / z)
    l, tp = int(cx - w * cx / W), int(cy - h * cy / H)
    return im.crop((l, tp, l + w, tp + h)).resize((W, H), Image.BILINEAR)


def edge_lines(d, n, t, col):
    cx, cy = 640, 470
    rnd = random.Random(t)
    for _ in range(n):
        a = rnd.uniform(0, 2 * math.pi)
        r0 = rnd.uniform(330, 520)
        r1 = r0 + rnd.uniform(140, 380)
        w = rnd.choice((2, 2, 3, 4))
        p0 = (cx + math.cos(a) * r0 * 1.5, cy + math.sin(a) * r0)
        p1 = (cx + math.cos(a) * r1 * 1.5, cy + math.sin(a) * r1)
        d.line([p0, p1], fill=col, width=w)


def vignette(strength):
    v = Image.new("L", (W // 4, H // 4), 0)
    vd = ImageDraw.Draw(v)
    vd.ellipse([-W // 16, -H // 16, W // 4 + W // 16, H // 4 + H // 16], fill=255)
    v = v.filter(ImageFilter.GaussianBlur(14)).resize((W, H), Image.BILINEAR)
    a = v.point(lambda p: int((255 - p) * strength))
    lay = Image.new("RGBA", (W, H), (255, 190, 40, 0))
    lay.putalpha(a)
    return lay


VIG = vignette(0.2)        # Basti: 0.55 was too much


def cutin(im, t):
    """Cut-in band; t = frames since the flash."""
    k_in = ease_out(t / 8.0)
    k_out = 1.0 - ease_out((t - (T_OUT - T_FLASH - 4)) / 4.0) if t > T_OUT - T_FLASH - 4 else 1.0
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.rectangle([0, 0, W, H], fill=(0, 0, 0, int(110 * k_in * k_out)))
    hh = 150 * k_in * k_out           # half height of the band
    cy, sk = 360, 90                  # band centre, slant
    band = [(0, cy - hh + sk * 0.5), (W, cy - hh - sk * 0.5), (W, cy + hh - sk * 0.5), (0, cy + hh + sk * 0.5)]
    # band: the Uma's colour, darker at the left
    grad = Image.new("RGBA", (W, H))
    gd = ImageDraw.Draw(grad)
    for x in range(0, W, 4):
        f = 0.45 + 0.55 * (x / W)
        gd.rectangle([x, 0, x + 4, H], fill=(int(ucol[0] * f), int(ucol[1] * f), int(ucol[2] * f), 255))
    gd2 = ImageDraw.Draw(grad)
    rnd = random.Random(1000 + t)
    for _ in range(26):               # speed lines running left
        y = rnd.uniform(cy - 200, cy + 200)
        x = rnd.uniform(-200, W)
        ln = rnd.uniform(120, 420)
        gd2.line([(x, y), (x + ln, y)], fill=(255, 255, 255, rnd.choice((60, 90, 140))), width=rnd.choice((2, 3, 5)))
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(band, fill=255)
    # portrait, sliding in from the right and drifting
    s = 870.0 / por.width
    p = por.resize((int(por.width * s), int(por.height * s)), Image.LANCZOS)
    px = int(W - p.width + 60 + (1 - k_in) * 700 - t * 1.6)
    py = int(cy - p.height * 0.52)
    pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pl.alpha_composite(p, (max(px, -p.width), py)) if px > -p.width else None
    grad.alpha_composite(pl)
    grad.putalpha(mask)
    lay.alpha_composite(grad)
    # white edges of the band
    d = ImageDraw.Draw(lay)
    if hh > 2:
        d.line([band[0], band[1]], fill=WHITE, width=5)
        d.line([band[3], band[2]], fill=WHITE, width=5)
        # texts slide in from the left
        tx = int(70 - (1 - ease_out((t - 2) / 8.0)) * 800)
        ty = cy + 20
        d.text((tx + 4, ty - 118 + 4), "ULTIMATE", font=f_tag, fill=(0, 0, 0, 160))
        d.text((tx, ty - 118), "ULTIMATE", font=f_tag, fill=GOLD)
        d.text((tx, ty), "FINAL SPURT!", font=f_big, fill=WHITE, anchor="ls", stroke_width=6, stroke_fill=(30, 10, 20, 255))
        d.text((tx, ty), "FINAL SPURT!", font=f_big, fill=GOLD, anchor="ls")
        d.text((tx + 6, ty + 42), uname, font=f_name, fill=WHITE, anchor="ls", stroke_width=3, stroke_fill=(30, 10, 20, 255))
    im.alpha_composite(lay)


frames = []
key = {}
for t in range(T_END):
    if t < T_FLASH:                                   # charging
        bar = min(1.0, 0.55 + 0.45 * t / 16.0)
        full = bar >= 1.0
        im = base.copy()
        d = ImageDraw.Draw(im)
        panel(d, 150 + t // 6, "SPRINT", GREEN, bar, GOLD if full else CYAN,
              full and (t // 3) % 2 == 0, t)
    elif t < T_OUT:                                   # flash + cut-in
        k = t - T_FLASH
        im = zoomed(base, 1.0 + 0.03 * ease_out(k / 6.0))
        d = ImageDraw.Draw(im)
        panel(d, 154, "SPURT!", GOLD, 1.0, GOLD, False, t)
        cutin(im, k)
        if k < 4:
            im.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, (255, 200, 120, 50)[k])))
        if k == 16:
            key["cutin"] = im.copy()
    else:                                             # sprint
        k = t - T_OUT
        z = 1.03 + 0.012 * math.sin(k * 0.9)          # pulsing push-in
        im = zoomed(base, z)
        im.alpha_composite(VIG)
        d = ImageDraw.Draw(im, "RGBA")
        edge_lines(d, 34, t, (255, 255, 255, 150))
        edge_lines(d, 10, t + 500, (255, 214, 90, 170))
        spd = int(154 + 34 * ease_out(k / 20.0))
        bar = max(0.0, 1.0 - k / float(T_END - T_OUT - 6))
        panel(d, spd, "SPURT!", GOLD, bar, GOLD, False, t)
        if k == 22:
            key["sprint"] = im.copy()
    frames.append(im.convert("RGB"))

out = os.path.join(ROOT, "ultimate_preview.gif")
os.makedirs(os.path.join(ROOT, "ultimate_frames"), exist_ok=True)
for i, f in enumerate(frames):
    f.save(os.path.join(ROOT, "ultimate_frames", "f%03d.png" % i))
small = [f.resize((640, 360), Image.LANCZOS).quantize(colors=96, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
         for f in frames]
dur = [1000 // FPS] * len(small)
dur[-1] = 900
small[0].save(out, save_all=True, append_images=small[1:], duration=dur, loop=0, optimize=True)
for n, im in key.items():
    im.convert("RGB").save(os.path.join(ROOT, "ultimate_preview_%s.png" % n))
print(out, len(frames), "frames", os.path.getsize(out) // 1024, "KB")

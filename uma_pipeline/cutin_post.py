"""Paint the wink on the cut-in portrait rendered by portrait_pose.py (2026-12-08).

python -I cutin_post.py <render.png> <out.png>
Reads <render>_nohair.png and <render>.json ({"eye": [x0, y0, x1, y1]} = her left eye's iris box, image
right). The eye is covered with cheek skin and a closed-eye arc is drawn; hair that is in front of the
eye (pixels where the render and the no-hair render differ) is put back on top.
"""
import json
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter

src, out = sys.argv[1], sys.argv[2]
A = Image.open(src).convert("RGBA")
B = Image.open(src.replace(".png", "_nohair.png")).convert("RGBA")
info = json.load(open(src.replace(".png", ".json")))
if "eye" not in info:                    # no eye mesh found: no wink
    A.save(out)
    print("[cutin] no eye box, saved as is ->", out)
    sys.exit(0)
x0, y0, x1, y1 = info["eye"]
cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
ew, eh = (x1 - x0) * 2.15, (y1 - y0) * 1.7

# cheek skin under the eye (median of a small patch)
px = [B.getpixel((int(cx - ew * 0.15 + i), int(cy + eh * 0.85 + j))) for i in range(-4, 5) for j in range(-3, 4)]
skin = tuple(sorted(p[k] for p in px)[len(px) // 2] for k in range(3)) + (255,)
# lash colour: the darkest opaque pixel around the eye's top edge
lash = min((B.getpixel((int(x), int(y0 - (y1 - y0) * 0.1)))
            for x in range(int(x0), int(x1))), key=lambda p: sum(p[:3]))
lash = (72, 36, 40, 255)     # dark brown like the drawn lashes (the sampled one is kept for the log)

P = B.copy()
m = Image.new("L", P.size, 0)
ImageDraw.Draw(m).ellipse([cx - ew / 2, cy - eh / 2, cx + ew / 2, cy + eh / 2], fill=255)
m = m.filter(ImageFilter.GaussianBlur(eh * 0.08))
P.paste(Image.new("RGBA", P.size, skin), (0, 0), m)

# closed eye: an arc bulging upward (happy wink), thicker in the middle, plus a lash at the outer corner
d = ImageDraw.Draw(P)
th = max(3, int(eh * 0.13))
aw, ah = ew * 0.7, eh * 0.47
box = [cx - aw / 2, cy - ah * 0.35, cx + aw / 2, cy - ah * 0.35 + ah * 1.4]
d.arc(box, 200, 340, fill=lash, width=th)
ox, oy = cx + aw * 0.47, cy + ah * 0.1           # outer corner (her left = image right)
d.line([(ox - th * 0.5, oy - th * 0.2), (ox + eh * 0.24, oy - eh * 0.2)], fill=lash, width=max(2, th - 1))

# mouth: several models show their mouth's inside parts through the lips in Blender (teeth, the
# open-mouth shapes); the mouth box gets cheek skin and a small closed smile
if "mouth" in info:
    mx0, my0, mx1, my1 = info["mouth"]
    mcx, mcy = (mx0 + mx1) / 2, (my0 + my1) / 2
    mw, mh = max(mx1 - mx0, 8.0) * 1.15, max(my1 - my0, 6.0) * 1.3
    m2 = Image.new("L", P.size, 0)
    mpx = [B.getpixel((int(mcx + i), int(mcy + mh * 0.9 + j))) for i in range(-3, 4) for j in range(-2, 3)]
    mskin = tuple(sorted(p[k] for p in mpx)[len(mpx) // 2] for k in range(3)) + (255,)
    if mpx[0][3] < 200:
        mskin = skin
    # the inside parts often reach past the box (lip corners): every clearly redder/darker pixel of
    # the face around it is covered too (the box is widened; clothes start lower than y1 + 0.35 h)
    W, Hh = P.size
    rx0, rx1 = int(max(0, mcx - mw * 1.1)), int(min(W - 1, mcx + mw * 1.1))
    ry0, ry1 = int(max(0, my0 - (my1 - my0) * 0.6)), int(min(Hh - 1, my1 + (my1 - my0) * 0.35))
    sk = mskin[0] - mskin[1]
    for yy in range(ry0, ry1 + 1):
        for xx in range(rx0, rx1 + 1):
            r, g, b, a = B.getpixel((xx, yy))
            inbox = mx0 - 4 <= xx <= mx1 + 4 and my0 - 4 <= yy <= my1 + 4
            far = abs(r - mskin[0]) + abs(g - mskin[1]) + abs(b - mskin[2]) > 90
            if a > 200 and (r - g > sk + 40 or (inbox and far)):
                m2.putpixel((xx, yy), 255)
    m2 = m2.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(1.2))
    P.paste(Image.new("RGBA", P.size, mskin), (0, 0), m2)
    sw, sh = mw * 0.42, mh * 0.5
    d.arc([mcx - sw / 2, mcy - sh * 0.75, mcx + sw / 2, mcy + sh * 0.35], 25, 155,
          fill=(150, 66, 70, 255), width=max(2, int(mh * 0.09)))

# hair in front of the eye comes back from the full render
diff = ImageChops.difference(A, B).convert("L").point(lambda v: 255 if v > 18 else 0)
diff = diff.filter(ImageFilter.MaxFilter(3))
if "mouth" in info:                      # no hair in front of the mouth: keep the painted smile clean
    diff = ImageChops.subtract(diff, m2.point(lambda v: 255 if v > 8 else 0))
res = P.copy()
res.paste(A, (0, 0), diff)
res.save(out)
print("[cutin] wink painted at", (round(cx), round(cy)), "skin", skin[:3], "lash", lash[:3], "->", out)

import sys
from PIL import Image, ImageDraw, ImageFont

src, out = sys.argv[1], sys.argv[2]
im = Image.open(src).convert("RGBA")
W, H = im.size  # 1280x720
ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
d = ImageDraw.Draw(ov)

F = "C:/Windows/Fonts/"
big = ImageFont.truetype(F + "arialbi.ttf", 64)
mid = ImageFont.truetype(F + "arialbi.ttf", 20)
small = ImageFont.truetype(F + "arialbi.ttf", 15)
name = ImageFont.truetype(F + "arial.ttf", 19)

GREEN = (176, 236, 60, 255)
CYAN = (40, 190, 230, 255)

# 1. hide the original tachometer: road copied from its left, feathered edges
from PIL import ImageFilter
tach = (975, 465, 1185, 675)
src_box = (760, 465, 970, 675)
patch = im.crop(src_box)
mask = Image.new("L", patch.size, 0)
ImageDraw.Draw(mask).rectangle([12, 12, patch.size[0] - 12, patch.size[1] - 12], fill=255)
mask = mask.filter(ImageFilter.GaussianBlur(8))
im.paste(patch, tach[:2], mask)

# 2. PACE panel (bottom right), slanted like the reference
big = ImageFont.truetype(F + "arialbi.ttf", 52)
mid = ImageFont.truetype(F + "arialbi.ttf", 17)
small = ImageFont.truetype(F + "arialbi.ttf", 13)
x0, y0, x1, y1 = 945, 570, 1250, 676
sl = 14
d.polygon([(x0 + sl, y0), (x1, y0), (x1 - sl, y1), (x0, y1)], fill=(10, 14, 12, 205))
d.line([(x0 + sl, y0), (x1, y0)], fill=GREEN, width=3)
d.line([(x0, y1), (x1 - sl, y1)], fill=GREEN, width=3)
for k, (a, b) in enumerate(((26, 92), (20, 76), (14, 58))):          # speed lines
    yy = y0 + 24 + k * 12
    d.line([(x0 + a, yy), (x0 + b, yy)], fill=GREEN, width=3)
d.text((x0 + 118, y0 + 5), "PACE", font=small, fill=(255, 255, 255, 255))
d.text((x1 - 86, y0 + 58), "150", font=big, fill=GREEN, anchor="rs")
d.text((x1 - 80, y0 + 56), "km/h", font=small, fill=(255, 255, 255, 255), anchor="ls")
# state strip
d.polygon([(x0 + 112, y0 + 63), (x1 - 34, y0 + 63), (x1 - 38, y0 + 79), (x0 + 108, y0 + 79)], fill=(0, 0, 0, 230))
d.text((x0 + 120, y0 + 71), "SPRINT", font=mid, fill=GREEN, anchor="lm")
# FINAL SPURT bar (nitro)
d.text((x0 + 26, y0 + 92), "FINAL SPURT", font=small, fill=(255, 255, 255, 255), anchor="lm")
bx0, by0, bx1, by1 = x0 + 126, y0 + 88, x1 - 30, y0 + 96
d.rectangle([bx0, by0, bx1, by1], fill=(30, 40, 45, 230))
d.rectangle([bx0, by0, bx0 + int((bx1 - bx0) * 0.8), by1], fill=CYAN)
# 3. standings: rival Umas' names instead of racer names
names = ["Gold Ship", "Tokai Teio", "Rice Shower", "Haru Urara"]
for k, n in enumerate(names):
    yy = 184 + k * 28
    d.rectangle([1050, yy - 11, 1172, yy + 11], fill=(28, 28, 30, 235))
    d.text((1170, yy), n, font=name, fill=(170, 230, 90, 255) if n == "Tokai Teio" else (235, 235, 235, 255), anchor="rm")

im = Image.alpha_composite(im, ov).convert("RGB")
im.save(out, quality=92)

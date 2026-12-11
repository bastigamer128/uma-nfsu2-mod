"""Car select screen: the Uma's name and portrait instead of the car's logos (uma_build.py step "logo").

The front end (FRONTEND\\FRONTB.LZC, a JDLZ'd TPK) holds per car SECONDARY_LOGO_<CAR> (256x64 DXT3, the
"Mazda Miata MX-5" lettering) and per make CARSELECT_MANUFACTURER_<MAKE> (128x64 DXT3, the brand in the
left box). Nothing on disc changes: nv2a_gl.c recognises those textures by the FNV-1a 32 of their bytes
when they are uploaded and, for a car that is an Uma, binds our images instead (the name in place of the
model lettering, the portrait in place of the brand, which is shared by several cars, so it follows the
last model lettering drawn).

Output nfsu2x\\uma_tex\\logos.ulog:
  "ULOG", u32 version 1, u32 n_sig, u32 n_img
  n_sig x {u32 fnv1a32, u16 w, u16 h, i32 tag}   tag >= 0: Uma index (its car's lettering),
                                                -1: a brand logo, -2: lettering of a car that is no Uma
  n_img x {i32 uma, u32 kind (0 name, 1 portrait), u32 w, u32 h, RGBA w*h*4}
"""
import os
import struct
import subprocess

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

import common as C

TPK_CACHE = os.path.join(C.EXTRACTED, "FRONTEND", "FRONTB.bin")
ULOG = os.path.join(C.UTEX_DIR, "logos.ulog")
PORTRAIT_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "portrait.py")
FONT = r"C:\Windows\Fonts\ARLRDBD.TTF"     # Arial Rounded MT Bold
NAME_W, NAME_H = 512, 128                  # 2x the 256x64 lettering it replaces
PORT_W, PORT_H = 256, 128                  # 2x the 128x64 brand logo
ALIASES = {"MIATA": ["MX5"], "350Z": ["FAIRLADY"]}   # other regions' lettering of the same car


def fnv1a32(b):
    h = 0x811C9DC5
    for x in b:
        h = ((h ^ x) * 0x01000193) & 0xFFFFFFFF
    return h


# ------------------------------------------------------------------ the front end's logos
def frontb():
    if not os.path.exists(TPK_CACHE):
        from build_uma_car import xbe_jdlz_exact
        zz, sector, size = None, None, None
        z = open(C.ZDIR_ORIG, "rb").read()
        h = C.bin_hash("FRONTEND\\FRONTB.LZC")
        for i in range(0, len(z) - 23, 24):
            e = struct.unpack_from("<6I", z, i)
            if e[0] == h:
                zz, sector, size = e[1], e[2], e[4]
        assert zz is not None, "FRONTEND\\FRONTB.LZC not in ZDIR"
        with open(os.path.join(C.PRISTINE, f"ZZDATA{zz}.BIN"), "rb") as f:
            f.seek(sector * 2048)
            data = xbe_jdlz_exact(f.read(size))
        os.makedirs(os.path.dirname(TPK_CACHE), exist_ok=True)
        open(TPK_CACHE, "wb").write(data)
        print(f"  extracted FRONTEND\\FRONTB.LZC from pristine ZZDATA{zz} ({len(data)} B unpacked)")
    return open(TPK_CACHE, "rb").read()


def tpk_textures(d):
    """[(name, hash, data, w, h)] of the TPK's 0x33310004 infos (0x7C each) / 0x33320002 data."""
    infos, data_at = [], None

    def walk(off, end):
        nonlocal data_at
        while off + 8 <= end:
            cid, sz = struct.unpack_from("<II", d, off)
            if cid == 0x33310004:
                infos.append((off + 8, sz))
            if cid == 0x33320002:
                data_at = (off + 8 + 0x7F) & ~0x7F          # pixels start 128-aligned
            if cid & 0x80000000:
                walk(off + 8, off + 8 + sz)
            off += 8 + sz

    walk(0, len(d))
    assert len(infos) == 1 and data_at, "FRONTB: TPK layout not as expected"
    t0, tsz = infos[0]
    out = []
    for k in range(tsz // 0x7C):
        t = t0 + k * 0x7C
        name = d[t + 0x0C:t + 0x24].split(b"\0")[0].decode("ascii", "replace")
        h, = struct.unpack_from("<I", d, t + 0x24)
        off, = struct.unpack_from("<I", d, t + 0x30)
        size, = struct.unpack_from("<I", d, t + 0x38)
        w, hh = struct.unpack_from("<HH", d, t + 0x44)
        out.append((name, h, d[data_at + off:data_at + off + size], w, hh))
    return out


def signatures(cfgs):
    tex = tpk_textures(frontb())
    car_of = {}
    for c in cfgs:
        for car in [c["car"]] + ALIASES.get(c["car"], []):
            car_of[car] = c["index"]
    sigs = []
    for name, h, data, w, hh in tex:
        if name.startswith("SECONDARY_LOGO_"):
            assert (w, hh, len(data)) == (256, 64, 16384), (name, w, hh, len(data))
            car = name[len("SECONDARY_LOGO_"):]
            tag = car_of.get(car, -2)
            # only the US lettering is the car itself; SKYLINE_ / MIATA_RO are region variants of it
            if tag == -2:
                for k, v in car_of.items():
                    if car.startswith(k + "_"):
                        tag = v
            sigs.append((fnv1a32(data), w, hh, tag, name))
        elif name.startswith("CARSELECT_MANUFACTURER"):
            assert (w, hh, len(data)) == (128, 64, 8192), (name, w, hh, len(data))
            sigs.append((fnv1a32(data), w, hh, -1, f"{name}{h:08X}"))
    assert len({s[0] for s in sigs}) == len(sigs), "two logos with the same signature"
    for c in cfgs:
        assert any(s[3] == c["index"] for s in sigs), f"no SECONDARY_LOGO_{c['car']} in FRONTB"
    return sigs


# ------------------------------------------------------------------ images
def _rgb(hx):
    hx = hx.lstrip("#")
    return tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4))


def _fit_font(text, max_w, max_h):
    size = max_h
    while size > 10:
        f = ImageFont.truetype(FONT, size)
        l, t, r, b = f.getbbox(text)
        if r - l <= max_w and b - t <= max_h:
            return f
        size -= 2
    return ImageFont.truetype(FONT, 10)


def name_image(cfg, scale=4):
    """Italic rounded lettering: two-colour gradient, white rim, dark outline, soft shadow."""
    W, H = NAME_W * scale, NAME_H * scale
    st = cfg.get("logo", {})
    top, bot = [_rgb(c) for c in st.get("colors", ["#FFFFFF", "#C0C0C0"])]
    dark = _rgb(st.get("outline", "#202020"))
    text = cfg["name"]
    o1, o2 = 5 * scale, 11 * scale             # white rim, dark outline (px of the 512 image x scale)
    pad = o2 + 4 * scale
    shear = 0.22
    font = _fit_font(text, int((W - 2 * pad) / (1 + shear * 0.5)) - int(H * shear), H - 2 * pad - 6 * scale)
    l, t, r, b = font.getbbox(text)
    tw, th = r - l, b - t
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).text(((W - tw) / 2 - l, (H - th) / 2 - t), text, font=font, fill=255)
    # italic: shear around the middle row
    mask = mask.transform((W, H), Image.AFFINE, (1, shear, -shear * H / 2, 0, 1, 0), Image.BICUBIC)

    def grow(m, r_):
        return m.filter(ImageFilter.MaxFilter(r_ * 2 + 1)) if r_ < 12 else \
            m.filter(ImageFilter.GaussianBlur(r_ / 2)).point(lambda v: 255 if v > 24 else int(v * 255 / 24))

    rim = grow(mask, o1)
    outl = grow(rim, o2 - o1)
    shadow = outl.filter(ImageFilter.GaussianBlur(4 * scale))

    grad = Image.new("RGB", (1, H))
    for y in range(H):
        k = min(1.0, max(0.0, (y - H * 0.18) / (H * 0.6)))
        grad.putpixel((0, y), tuple(int(a + (b_ - a) * k) for a, b_ in zip(top, bot)))
    grad = grad.resize((W, H))
    # glossy band on the upper half
    gloss = Image.new("L", (W, H), 0)
    ImageDraw.Draw(gloss).rectangle((0, 0, W, int(H * 0.47)), fill=70)

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # coloured halo in the Uma's main colour around the dark outline
    halo = outl.filter(ImageFilter.GaussianBlur(7 * scale))
    hl = Image.new("RGBA", (W, H), bot + (255,))
    hl.putalpha(halo.point(lambda v: min(255, v * 2) * 200 // 255))
    img.alpha_composite(hl)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    sh.putalpha(shadow.point(lambda v: v * 110 // 255))
    img.alpha_composite(sh, (3 * scale, 4 * scale))
    img = Image.composite(Image.new("RGBA", (W, H), dark + (255,)), img, outl)
    img = Image.composite(Image.new("RGBA", (W, H), (255, 255, 255, 255)), img, rim)
    fill = Image.composite(Image.new("RGB", (W, H), (255, 255, 255)), grad, ImageChops.multiply(gloss, mask))
    img = Image.composite(fill.convert("RGBA"), img, mask)
    return img.resize((NAME_W, NAME_H), Image.LANCZOS)


def portrait_render(cfg, force=False):
    out = os.path.join(C.OPT_DIR, f"{cfg['stem']}_portrait.png")
    if force or not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(cfg["_path"]):
        env = dict(os.environ, UMA_BAKE_CONFIG=cfg["_path"], UMA_PORTRAIT_OUT=out)
        env.pop("UMA_PORTRAIT_DIRS", None)
        r = subprocess.run([C.BLENDER, "-b", "-P", PORTRAIT_PY], env=env, capture_output=True, text=True)
        if r.returncode or not os.path.exists(out):
            print(r.stdout[-3000:], r.stderr[-3000:])
            raise SystemExit(f"portrait render failed for {cfg['id']}")
        print(f"  portrait {os.path.basename(out)}")
    return out


def portrait_image(cfg, force=False):
    im = Image.open(portrait_render(cfg, force)).convert("RGBA").resize((PORT_W, PORT_H), Image.LANCZOS)
    # fade out the shoulders (the GLB's T-pose arms) and soften the sides
    a = Image.new("L", (PORT_W, PORT_H), 255)
    px = a.load()
    for y in range(PORT_H):
        for x in range(PORT_W):
            ky = min(1.0, max(0.0, (PORT_H - 1 - y) / (PORT_H * 0.14)))
            kx = min(1.0, x / (PORT_W * 0.12), (PORT_W - 1 - x) / (PORT_W * 0.12))
            px[x, y] = int(255 * ky * min(1.0, kx))
    im.putalpha(ImageChops.multiply(im.getchannel("A"), a))
    return im


# ------------------------------------------------------------------ build
def build(cfgs, force=False, preview=None):
    sigs = signatures(cfgs)
    imgs = []
    for c in cfgs:
        imgs.append((c["index"], 0, name_image(c)))
        imgs.append((c["index"], 1, portrait_image(c, force)))
    os.makedirs(C.UTEX_DIR, exist_ok=True)
    blob = bytearray(b"ULOG" + struct.pack("<III", 1, len(sigs), len(imgs)))
    for s, w, h, tag, _ in sigs:
        blob += struct.pack("<IHHi", s, w, h, tag)
    for uma, kind, im in imgs:
        blob += struct.pack("<iIII", uma, kind, im.width, im.height) + im.tobytes()
    old = open(ULOG, "rb").read() if os.path.exists(ULOG) else None
    if old != bytes(blob):
        open(ULOG, "wb").write(blob)
    n_uma = sum(1 for s in sigs if s[3] >= 0)
    print(f"  logos.ulog: {len(sigs)} signatures ({n_uma} Uma letterings, "
          f"{sum(1 for s in sigs if s[3] == -1)} brands), {len(imgs)} images, {len(blob) // 1024} KB"
          + ("" if old != bytes(blob) else " (unchanged)"))
    if preview:
        sheet(cfgs, imgs, preview)
    return ULOG


def sheet(cfgs, imgs, path):
    """All Umas as the car select bar would show them (portrait box + lettering)."""
    rows = len(cfgs)
    W, RH = 900, 150
    out = Image.new("RGBA", (W, RH * rows), (34, 34, 38, 255))
    d = ImageDraw.Draw(out)
    by = {(u, k): im for u, k, im in imgs}
    for i, c in enumerate(cfgs):
        y = i * RH
        d.rounded_rectangle((10, y + 8, W - 10, y + RH - 8), 12, fill=(118, 118, 120, 255))
        d.rounded_rectangle((60, y + 14, 60 + 256 + 20, y + RH - 14), 10, fill=(52, 52, 56, 255))
        out.alpha_composite(by[(c["index"], 1)], (70, y + 11))
        out.alpha_composite(by[(c["index"], 0)].resize((480, 120), Image.LANCZOS), (360, y + 15))
    out.save(path)
    print(f"  preview {path}")

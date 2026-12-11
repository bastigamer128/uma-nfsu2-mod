"""Shared pieces of the Uma pipeline (uma_build.py): paths, the per-Uma configs
(umas/<id>.json), ZDIR lookups and the car files of the game.

Every path here is absolute, so the scripts work from any current directory.
"""
import json
import os
import shutil
import struct
import sys
import time

NFS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # ...\NFS uma
ROOT = os.path.dirname(NFS)                                         # ...\Magia switch
SW = os.environ.get("NFSU2_SW_DIR") or os.path.join(ROOT, "nfsu2-sw")   # nfsu2-sw checkout (with patches/nfsu2-sw-uma.patch)
NV2A_DIR = os.path.join(SW, "xboxrecomp", "src", "nv2a_gl")

UMAS_DIR = os.path.join(NFS, "umas")
GAME_DIR = os.path.join(NFS, "nfsu2x", "game", "NFSUNDER")
PRISTINE = os.path.join(NFS, "backup_orig", "pristine")
ZDIR_ORIG = os.path.join(NFS, "backup_orig", "ZDIR.BIN")
EXTRACTED = os.path.join(NFS, "extracted")
OPT_DIR = os.path.join(NFS, "Modelos_Opt")
SFX_DIR = os.path.join(NFS, "nfsu2x", "uma_sfx")
UTEX_DIR = os.path.join(NFS, "nfsu2x", "uma_tex")
REGION_BACKUPS = os.path.join(NFS, "backup_orig", "zz_regions")
ANIM_PATH = os.path.join(NFS, "uma_anim_pkg", "Umamusume_Running anim.anim")

BLENDER = os.environ.get("BLENDER") or r"D:\SteamLibrary\steamapps\common\Blender\blender.exe"
MSYS_BASH = os.environ.get("MSYS_BASH") or r"C:\devkitPro\msys2\usr\bin\bash.exe"

sys.path.insert(0, NFS)   # build_uma_car.py (load_glb, DXT1, JDLZ, chunks)


def H(v):
    """Config numbers may be written as "0x..." strings."""
    return int(v, 16) if isinstance(v, str) else int(v)


# ------------------------------------------------------------------ configs
def load_config(uma_id):
    path = os.path.join(UMAS_DIR, f"{uma_id}.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    assert cfg["id"] == uma_id, f"{path}: id {cfg['id']!r} != file name"
    cfg["_path"] = path
    stem = cfg["stem"]
    cfg["out_glb"] = os.path.join(OPT_DIR, f"{stem}_2400.glb")
    cfg["out_frames"] = os.path.join(OPT_DIR, f"{stem}_run_frames.json")
    cfg["out_preview"] = os.path.join(OPT_DIR, f"{stem}_run.png")
    cfg["header"] = os.path.join(NV2A_DIR, f"uma_frames_{uma_id}.h")
    return cfg


def all_ids():
    return sorted(f[:-5] for f in os.listdir(UMAS_DIR) if f.endswith(".json") and not f.startswith("_"))


def load_all():
    """Every config, sorted by index; the indexes must be 0..n-1 (they are the Uma id in C)."""
    cfgs = sorted((load_config(i) for i in all_ids()), key=lambda c: c["index"])
    for k, c in enumerate(cfgs):
        assert c["index"] == k, f"umas/*.json: indexes must be 0..{len(cfgs) - 1} without gaps ({c['id']} has {c['index']})"
    cars = [c["car"] for c in cfgs]
    assert len(set(cars)) == len(cars), f"two Umas on the same car: {cars}"
    return cfgs


# ------------------------------------------------------------------ ZDIR / car files
def bin_hash(s):
    h = 0xFFFFFFFF
    for c in s.upper().encode("ascii"):
        h = (h * 33 + c) & 0xFFFFFFFF
    return h


def zdir_entry(car, what):
    """(zz index, sector, size) of CARS\\<car>\\<what>.BIN in the original ZDIR."""
    z = open(ZDIR_ORIG, "rb").read()
    h = bin_hash(f"CARS\\{car}\\{what}.BIN")
    for i in range(0, len(z) - 23, 24):
        e = struct.unpack_from("<6I", z, i)
        if e[0] == h:
            return e[1], e[2], e[4]
    raise SystemExit(f"CARS\\{car}\\{what}.BIN is not in ZDIR.BIN")


def zz_path(zz_index):
    return os.path.join(GAME_DIR, f"ZZDATA{zz_index}.BIN")


def car_file(car, what):
    """Original GEOMETRY/TEXTURES of a car (extracted\\<car>\\, extracted from pristine\\ if missing)."""
    zz, sector, size = zdir_entry(car, what)
    path = os.path.join(EXTRACTED, car, f"{what}.BIN")
    if not os.path.exists(path):
        src = os.path.join(PRISTINE, f"ZZDATA{zz}.BIN")
        if not os.path.exists(src):
            raise SystemExit(f"{path} missing and no pristine ZZDATA{zz}.BIN to extract it from")
        with open(src, "rb") as f:
            f.seek(sector * 2048)
            data = f.read(size)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        print(f"  extracted {car}\\{what}.BIN from pristine ZZDATA{zz} (sector 0x{sector:X}, {size} B)")
    data = open(path, "rb").read()
    # (extracted\FOCUS\GEOMETRY.BIN is the chunk tree only, shorter than the ZDIR entry)
    assert len(data) <= size, f"{path}: {len(data)} B but ZDIR says {size}"
    return data


def texture_table(tex):
    """(offset of the 24-byte entries, entry count) of the 0x33310003 hash table of a TEXTURES.BIN."""
    found = []

    def walk(off, end):
        while off + 8 <= end:
            cid, sz = struct.unpack_from("<II", tex, off)
            if cid == 0x33310003:
                found.append((off + 8, sz // 24))
            if cid & 0x80000000:
                walk(off + 8, off + 8 + sz)
            off += 8 + sz

    walk(0, len(tex))
    assert len(found) == 1, f"TEXTURES.BIN: {len(found)} hash tables"
    return found[0]


def backup_region(zz_index, sector, size, tag):
    """Keep the bytes about to be overwritten in ZZDATA (backup_orig\\zz_regions\\)."""
    os.makedirs(REGION_BACKUPS, exist_ok=True)
    with open(zz_path(zz_index), "rb") as f:
        f.seek(sector * 2048)
        data = f.read(size)
    name = f"{time.strftime('%Y%m%d_%H%M%S')}_ZZDATA{zz_index}_{sector:X}_{tag}.bin"
    with open(os.path.join(REGION_BACKUPS, name), "wb") as f:
        f.write(data)
    return name


def copy_if_changed(src, dst):
    if os.path.exists(dst) and open(src, "rb").read() == open(dst, "rb").read():
        return False
    shutil.copy2(src, dst)
    return True

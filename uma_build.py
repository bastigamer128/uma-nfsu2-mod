r"""The single Uma pipeline: one config per Uma (umas/<id>.json) -> game.

Usage (from any folder):
    python uma_build.py haru                      # audio + patch + tex + logo + gen + build + deploy (no bake)
    python uma_build.py haru agnes --steps bake,patch,tex
    python uma_build.py --all --steps patch,tex,gen
    python uma_build.py --steps gen,build         # C only (every Uma)

Steps (in this order; --steps picks which):
  audio  converts the missing voices (ffmpeg -> nfsu2x\uma_sfx\*.wav, 24 kHz mono s16)
  bake   Blender: uma_pipeline\bake_<rig>.py -> Modelos_Opt\<stem>_2400.glb + <stem>_run_frames.json + PNGs
         (PREVIEW_ONLY=1 in the environment -> previews only). Always check the PNGs.
  patch  puts the Uma into her car's GEOMETRY/TEXTURES inside ZZDATA (previous bytes backed up in
         backup_orig\zz_regions\, checked against a model of the game's JDLZ decoder) and writes
         nfsu2-sw\...\nv2a_gl\uma_frames_<id>.h
  tex    HD atlas nfsu2x\uma_tex\<id>.utex (signature taken from the atlas already in ZZDATA)
  logo   car select: name + portrait (Blender) of every Uma -> nfsu2x\uma_tex\logos.ulog (all Umas;
         preview Modelos_Opt\car_select_logos.png)
  gen    uma_table.h + uma_frames.h (table of ALL Umas for nv2a_gl.c, nv2a_vk.c, uma_audio.c, recomp_manual.c)
  build  build_switch_vk_win.sh -> build_switch_vk\nfsu2_recomp.nro
  deploy copies nothing: lists the files to take to the SD (and, if F: is mounted, which ones differ)
Default: audio,patch,tex,logo,gen,build,deploy (bake only when asked: it is slow and changes the result).
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "uma_pipeline"))
import common  # noqa: E402
from common import NFS, ANIM_PATH, BLENDER, MSYS_BASH, SFX_DIR, UTEX_DIR, load_config, load_all, all_ids, \
    zdir_entry, zz_path  # noqa: E402

STEPS = ["audio", "bake", "patch", "tex", "logo", "gen", "build", "deploy"]
DEFAULT = ["audio", "patch", "tex", "logo", "gen", "build", "deploy"]
PER_UMA = {"audio", "bake", "patch", "tex"}


def step_audio(cfg):
    for kind, v in cfg.get("voices", {}).items():
        os.makedirs(SFX_DIR, exist_ok=True)
        wav = os.path.join(SFX_DIR, v["wav"])
        if os.path.exists(wav):
            continue
        src = os.path.join(NFS, v["src"])
        cmd = ["ffmpeg", "-y", "-i", src] + v.get("ffmpeg", []) + ["-ac", "1", "-ar", "24000", "-sample_fmt", "s16", wav]
        print("  " + " ".join(cmd))
        subprocess.run(cmd, check=True, capture_output=True)
    gallop = os.path.join(SFX_DIR, "gallop.wav")
    if not os.path.exists(gallop):
        src = os.path.join(NFS, "sound assets", "gallop.wav")
        if os.path.exists(src):
            shutil.copyfile(src, gallop)
        else:
            print("  WARNING: uma_sfx\\gallop.wav is missing (shared by every Uma)")


def step_bake(cfg):
    script = os.path.join(NFS, "uma_pipeline", f"bake_{cfg['rig']}.py")
    assert os.path.exists(script), f"unknown rig {cfg['rig']!r} ({script} does not exist)"
    bake_cfg = {"anim": ANIM_PATH, "model": os.path.join(NFS, cfg["model"]), "out_glb": cfg["out_glb"],
                "out_frames": cfg["out_frames"], "out_preview": cfg["out_preview"],
                "params": cfg.get("bake_params", {})}
    fd, tmp = tempfile.mkstemp(suffix=".json", prefix=f"uma_bake_{cfg['id']}_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(bake_cfg, f)
    env = dict(os.environ, UMA_BAKE_CONFIG=tmp)
    t0 = time.time()
    try:
        r = subprocess.run([BLENDER, "-b", "-P", script], env=env, cwd=common.ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
    finally:
        os.remove(tmp)
    log = os.path.join(NFS, "Modelos_Opt", f"{cfg['stem']}_bake.log")
    with open(log, "w", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr)
    tail = [ln for ln in r.stdout.splitlines() if ln.startswith("[bake")]
    for ln in tail[-3:]:
        print("  " + ln)
    if r.returncode != 0 or (os.environ.get("PREVIEW_ONLY") != "1" and not os.path.exists(cfg["out_frames"])):
        raise SystemExit(f"Blender failed ({r.returncode}); log: {log}")
    print(f"  baked in {time.time() - t0:.0f} s; previews {os.path.basename(cfg['out_preview'])[:-4]}_*.png; log {log}")


def step_build():
    env = dict(os.environ, CHERE_INVOKING="1")
    t0 = time.time()
    r = subprocess.run([MSYS_BASH, "-lc", "./build_switch_vk_win.sh"], cwd=NFS, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    log = os.path.join(NFS, "build_switch_vk", "uma_build.log")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "w", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr)
    if r.returncode != 0:
        print("\n".join((r.stdout + r.stderr).splitlines()[-30:]))
        raise SystemExit(f"build failed; full log: {log}")
    print(f"  NRO built in {time.time() - t0:.0f} s: {os.path.join(NFS, 'build_switch_vk', 'nfsu2_recomp.nro')}")


def sha(path, offset=0, size=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(offset)
        left = size if size is not None else os.path.getsize(path) - offset
        while left > 0:
            b = f.read(min(left, 1 << 20))
            if not b:
                break
            h.update(b)
            left -= len(b)
    return h.hexdigest()


def step_deploy(cfgs, drive="F:"):
    sd = os.path.join(drive + "\\", "switch", "nfsu2x")
    mounted = os.path.isdir(sd)
    items = [(os.path.join(NFS, "build_switch_vk", "nfsu2_recomp.nro"), "nfsu2x-vulkan.nro", None)]
    for f in sorted(os.listdir(SFX_DIR)):
        if f.endswith(".wav"):
            items.append((os.path.join(SFX_DIR, f), f"uma_sfx\\{f}", None))
    for c in cfgs:
        items.append((os.path.join(UTEX_DIR, f"{c['id']}.utex"), f"uma_tex\\{c['id']}.utex", None))
    items.append((os.path.join(UTEX_DIR, "sparks.rgba"), "uma_tex\\sparks.rgba", None))
    items.append((os.path.join(UTEX_DIR, "logos.ulog"), "uma_tex\\logos.ulog", None))
    zz_regions = {}
    for c in cfgs:   # ZZDATA: only the Umas' regions are compared (fast on the SD)
        for what in ("GEOMETRY", "TEXTURES"):
            zz, sec, size = zdir_entry(c["car"], what)
            zz_regions.setdefault(zz, []).append((sec * 2048, size, f"{c['car']}\\{what}"))
    for zz, regs in sorted(zz_regions.items()):
        items.append((zz_path(zz), f"game\\NFSUNDER\\ZZDATA{zz}.BIN", regs))
    print(f"  SD {'mounted at ' + sd if mounted else 'NOT mounted (' + sd + ')'}")
    need = []
    for src, rel, regs in items:
        if not os.path.exists(src):
            print(f"  MISSING locally: {src}")
            continue
        dst = os.path.join(sd, rel)
        state = "?"
        if mounted:
            if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
                state = "DIFFERS"
            elif regs:
                state = "same" if all(sha(src, o, s) == sha(dst, o, s) for o, s, _ in regs) else "DIFFERS"
            else:
                state = "same" if sha(src) == sha(dst) else "DIFFERS"
        if state != "same":
            need.append(rel)
        print(f"  {state:8s} {rel}")
    if mounted:
        print(f"  {len(need)} file(s) to copy." if need else "  The SD is up to date.")
    print('  Copy: powershell -File deploy_vk.ps1  (-Data for ZZDATA). Then EJECT the SD safely.')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("umas", nargs="*", help=f"ids from umas/*.json ({', '.join(all_ids())})")
    ap.add_argument("--all", action="store_true", help="every Uma")
    ap.add_argument("--steps", default=",".join(DEFAULT), help=f"comma-separated steps: {','.join(STEPS)}")
    ap.add_argument("--drive", default="F:")
    a = ap.parse_args()
    steps = [s.strip() for s in a.steps.split(",") if s.strip()]
    bad = [s for s in steps if s not in STEPS]
    if bad:
        ap.error(f"unknown steps: {bad}")
    ids = all_ids() if a.all else a.umas
    for i in ids:
        if i not in all_ids():
            ap.error(f"umas/{i}.json does not exist")
    if PER_UMA & set(steps) and not ids:
        ap.error(f"steps {sorted(PER_UMA & set(steps))} need Umas (ids or --all)")
    cfgs_all = load_all()
    cfgs = [load_config(i) for i in ids]
    for step in STEPS:
        if step not in steps:
            continue
        print(f"== {step}")
        if step in PER_UMA:
            for c in cfgs:
                print(f" - {c['id']} ({c['name']}, {c['car']})")
                if step == "audio":
                    step_audio(c)
                elif step == "bake":
                    step_bake(c)
                elif step == "patch":
                    import patch_car
                    patch_car.run(c)
                elif step == "tex":
                    import hires_tex
                    hires_tex.run(c)
            if step == "tex":
                import fx_tex   # crash sparks -> carrots (shared by all)
                fx_tex.run()
        elif step == "logo":
            import logo_tex   # name + portrait in the car select (all Umas)
            logo_tex.build(cfgs_all, preview=os.path.join(NFS, "Modelos_Opt", "car_select_logos.png"))
        elif step == "gen":
            import gen_c
            gen_c.run(cfgs_all)
        elif step == "build":
            step_build()
        elif step == "deploy":
            step_deploy(cfgs_all, a.drive)
    print("OK")


if __name__ == "__main__":
    main()

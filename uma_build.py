r"""Pipeline unico de las Umas: una configuracion por Uma (umas/<id>.json) -> juego.

Uso (desde cualquier carpeta):
    python "NFS uma\uma_build.py" haru                      # patch + tex + gen + build + deploy (sin hornear)
    python "NFS uma\uma_build.py" haru agnes --steps bake,patch,tex
    python "NFS uma\uma_build.py" --all --steps patch,tex,gen
    python "NFS uma\uma_build.py" --steps gen,build         # solo C (todas las Umas)

Pasos (en este orden; --steps elige cuales):
  audio  convierte las voces que falten (ffmpeg -> uma_sfx\*.wav, 24 kHz mono s16)
  bake   Blender: uma_pipeline\bake_<rig>.py -> Modelos_Opt\<stem>_2400.glb + <stem>_run_frames.json + PNGs
         (PREVIEW_ONLY=1 en el entorno -> solo previews). Revisa siempre los PNG.
  patch  la Uma en GEOMETRY/TEXTURES de su auto dentro de ZZDATA (respaldo de los bytes previos en
         backup_orig\zz_regions\, verificacion con el modelo del decodificador JDLZ del juego) y
         nfsu2-sw\...\nv2a_gl\uma_frames_<id>.h
  tex    atlas HD nfsu2x\uma_tex\<id>.utex (firma tomada del atlas que ya esta en ZZDATA)
  logo   selector de autos: nombre + retrato (Blender) de cada Uma -> nfsu2x\uma_tex\logos.ulog (todas las
         Umas; preview Modelos_Opt\car_select_logos.png)
  gen    uma_table.h + uma_frames.h (tabla de TODAS las Umas para nv2a_gl.c, uma_audio.c, recomp_manual.c)
  build  build_switch_win.sh -> build_switch\nfsu2_recomp.nro
  deploy no copia nada: lista que archivos hay que llevar a la SD (y si F: esta montada, cuales difieren)
Por defecto: audio,patch,tex,logo,gen,build,deploy (bake solo si se pide: tarda y cambia el resultado).
"""
import argparse
import hashlib
import json
import os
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
        wav = os.path.join(SFX_DIR, v["wav"])
        if os.path.exists(wav):
            continue
        src = os.path.join(NFS, v["src"])
        cmd = ["ffmpeg", "-y", "-i", src] + v.get("ffmpeg", []) + ["-ac", "1", "-ar", "24000", "-sample_fmt", "s16", wav]
        print("  " + " ".join(cmd))
        subprocess.run(cmd, check=True, capture_output=True)
    gallop = os.path.join(SFX_DIR, "gallop.wav")
    if not os.path.exists(gallop):
        print("  AVISO: falta uma_sfx\\gallop.wav (comun a todas las Umas)")


def step_bake(cfg):
    script = os.path.join(NFS, "uma_pipeline", f"bake_{cfg['rig']}.py")
    assert os.path.exists(script), f"rig desconocido {cfg['rig']!r} (no existe {script})"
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
        raise SystemExit(f"Blender fallo ({r.returncode}); log: {log}")
    print(f"  horneado en {time.time() - t0:.0f} s; previews {os.path.basename(cfg['out_preview'])[:-4]}_*.png; log {log}")


def step_build():
    env = dict(os.environ, CHERE_INVOKING="1")
    t0 = time.time()
    r = subprocess.run([MSYS_BASH, "-lc", "./build_switch_win.sh"], cwd=NFS, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    log = os.path.join(NFS, "build_switch", "uma_build.log")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "w", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr)
    if r.returncode != 0:
        print("\n".join((r.stdout + r.stderr).splitlines()[-30:]))
        raise SystemExit(f"build fallo; log completo: {log}")
    print(f"  NRO compilado en {time.time() - t0:.0f} s: {os.path.join(NFS, 'build_switch', 'nfsu2_recomp.nro')}")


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
    items = [(os.path.join(NFS, "build_switch", "nfsu2_recomp.nro"), "nfsu2x.nro", None)]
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
    print(f"  SD {'montada en ' + sd if mounted else 'NO montada (' + sd + ')'}")
    need = []
    for src, rel, regs in items:
        if not os.path.exists(src):
            print(f"  FALTA local: {src}")
            continue
        dst = os.path.join(sd, rel)
        state = "?"
        if mounted:
            if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
                state = "DIFIERE"
            elif regs:
                state = "igual" if all(sha(src, o, s) == sha(dst, o, s) for o, s, _ in regs) else "DIFIERE"
            else:
                state = "igual" if sha(src) == sha(dst) else "DIFIERE"
        if state != "igual":
            need.append(rel)
        print(f"  {state:8s} {rel}")
    if mounted:
        print(f"  {len(need)} archivo(s) por copiar." if need else "  La SD ya esta al dia.")
    print('  Copiar: powershell -File "NFS uma\\deploy_to_switch.ps1"  (-Data para ZZDATA). '
          "ZZDATA4/5 (frenos/matriculas) se copian a mano. Luego EXPULSA la SD de forma segura.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("umas", nargs="*", help=f"ids de umas/*.json ({', '.join(all_ids())})")
    ap.add_argument("--all", action="store_true", help="todas las Umas")
    ap.add_argument("--steps", default=",".join(DEFAULT), help=f"pasos separados por coma: {','.join(STEPS)}")
    ap.add_argument("--drive", default="F:")
    a = ap.parse_args()
    steps = [s.strip() for s in a.steps.split(",") if s.strip()]
    bad = [s for s in steps if s not in STEPS]
    if bad:
        ap.error(f"pasos desconocidos: {bad}")
    ids = all_ids() if a.all else a.umas
    for i in ids:
        if i not in all_ids():
            ap.error(f"no existe umas/{i}.json")
    if PER_UMA & set(steps) and not ids:
        ap.error(f"los pasos {sorted(PER_UMA & set(steps))} necesitan Umas (ids o --all)")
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
                import fx_tex   # chispas -> zanahorias (comun a todas)
                fx_tex.run()
        elif step == "logo":
            import logo_tex   # nombre + retrato en el selector de autos (todas las Umas)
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

<div align="center">

# Uma Musume × Need for Speed: Underground 2

### A Uma Musume mod for the native Nintendo Switch port of NFS Underground 2

Every car becomes a horse girl who actually **runs**: trotting and sprinting driven by real speed,
hoofbeats and voice lines, cel shading, a Uma Musume style HUD, **FINAL SPURT** and a victory lap.

![Switch](https://img.shields.io/badge/Nintendo%20Switch-homebrew-E60012?logo=nintendoswitch&logoColor=white)
![Vulkan](https://img.shields.io/badge/Vulkan-NVK-AC162C?logo=vulkan&logoColor=white)
![Umas](https://img.shields.io/badge/Umas-14-ff6fb5)

<img src="docs/screenshots/race.gif" alt="Umas racing through Bayview" width="720">

</div>

---

> [!IMPORTANT]
> **No game files are included.** You need your own copy of the Xbox disc (extracted). This repo has
> code, scripts, patches and the Uma assets: 3D models (`Modelos/`), voice lines and hoofbeats
> (`sound assets/`) and the running animation (`uma_anim_pkg/`).

## 📸 Screenshots

| | |
|---|---|
| ![Race start](docs/screenshots/race_start.jpg) | ![The pack](docs/screenshots/race_pack.jpg) |
| **Race start**: the Umas wait on the grid and break into a run at the green light | **The pack**: each rival runs with her own speed and stride |
| ![FINAL SPURT](docs/screenshots/final_spurt.jpg) | ![Sprint](docs/screenshots/spurt_run.jpg) |
| **FINAL SPURT** cut-in (fill the gauge, press R3) | Speed lines and the PACE panel while sprinting |
| ![Gold Ship in the garage](docs/screenshots/garage_goldship.jpg) | ![Kitasan Black in the garage](docs/screenshots/garage_kitasan.jpg) |
| **Car select** with each Uma's name and portrait | Idle animation in the garage |

## ✨ Features

- 🏃 **Running animation** baked per Uma: idle, trot and sprint, blended by the real speed of each runner
  (stopped = idle, slow = trot, fast = sprint), with swinging arms, hair, tail and clothes
- 🔊 **Hoofbeats in step with her stride** and voice lines (greeting, while running, FINAL SPURT, victory)
- 🎨 **Cel shading** with a custom Vulkan shader and outlines
- 📊 **Uma Musume style HUD**: PACE panel, running style (Front Runner, Pace Chaser, Late Surger,
  End Closer), round portrait, standings with the Umas' names
- ⚡ **FINAL SPURT**: a gauge that fills while running (faster when overtaking or near other Umas);
  press **R3** for a 5 second burst with a cut-in
- 🏆 **Victory lap** when you win: she trots on, waving, while the camera films her from the front
- 🕹️ **Runner physics**: small hitbox, no drifting, bounces off other Umas with a *boing*;
  the right stick orbits the camera around her
- 🥕 Carrots instead of crash sparks; no tyre smoke, skid marks, wheels or headlights
- 👥 Quick Race with up to 5 rivals, picked from the other Umas without repeats
- 🚩 Tazuna Hayakawa replaces the flag girl

## 🐴 The Umas

| # | Uma | Replaces |
|---|---|---|
| 0 | Haru Urara | Mazda Miata |
| 1 | Agnes Tachyon | Ford Focus |
| 2 | Gold Ship | Nissan 240SX |
| 3 | Tokai Teio | Honda Civic |
| 4 | Maruzensky (summer) | Nissan Skyline |
| 5 | Silence Suzuka | Toyota Supra |
| 6 | Sakura Bakushin O | Toyota Celica |
| 7 | Kitasan Black | VW Golf |
| 8 | T.M. Opera O | Nissan 350Z |
| 9 | Meisho Doto | Mitsubishi Eclipse |
| 10 | Maruzensky (racing outfit) | Mazda RX-8 |
| 11 | Rice Shower | Infiniti G35 |
| 12 | Matikanefukukitaru | Toyota Corolla |
| 13 | Matikanetannhauser | Nissan Sentra |

## 📁 What's in the repo

```
patches/nfsu2-sw-uma.patch   changes to the port (the mod's engine: animation, Vulkan/GL rendering,
                             audio, HUD, physics), against nfsu2-sw commit d3bbc30
patches/gen_manual.patch     hooks in the C lifted from your default.xbe (gen/recomp_*.c)
Modelos/*.glb                3D models of the 14 Umas and Tazuna (Cygames, see Credits)
sound assets/                voice lines of each Uma (Cygames) and the gallop sound
uma_anim_pkg/                the Uma Musume running animation (Unity clip) the bake starts from
umas/<id>.json               one config per Uma: car, parts, texture, hitbox, camera, physics, voices
uma_build.py                 the pipeline: audio, bake, patch, tex, logo, gen, build, deploy
uma_pipeline/                Blender and Python scripts used by uma_build.py
build_uma_car.py             helpers: GLB reader, DXT1, JDLZ, NFSU2 chunks
build_switch_vk_win.sh       builds the Vulkan NRO with devkitPro (MSYS2 on Windows)
deploy_vk.ps1                copies the NRO and data to the SD (F:)
docs/screenshots/            the pictures above
```

## 🧰 Requirements

* Your own copy of **NFS Underground 2 for the original Xbox (NTSC-U)**, extracted (`default.xbe`, `NFSUNDER\`, ...).
* A Switch with CFW. The port runs with **title takeover**: hold **R** while launching any game.
* Windows 10/11 with:
  * [devkitPro](https://devkitpro.org/) (devkitA64, switch-sdl2, switch-mesa) and its MSYS2.
  * The Vulkan toolchain for Switch: NVK SDK and glslang built for Switch (see `VULKAN_NOTES.md` in nfsu2-sw).
  * Python 3 with `Pillow`, `numpy` and `capstone`.
  * Blender 4.3 (set the `BLENDER` environment variable to `blender.exe`).
  * ffmpeg on the PATH.

## 🔧 Installation (manual for now)

An installer that does all of this for you is in the works. Until then:

1. **Port.** Clone nfsu2-sw next to this repo, in a folder named `nfsu2-sw`, and apply the patch:
   ```
   git clone https://github.com/antoxa2584x/nfsu2-sw.git
   cd nfsu2-sw
   git checkout d3bbc30
   git apply ../uma-nfsu2-mod/patches/nfsu2-sw-uma.patch
   ```
   (Elsewhere: set `NFSU2_SW_DIR`.)
2. **Game.** Copy the extracted disc to `nfsu2x\game\` inside this repo. Keep a copy of the original
   `ZDIR.BIN` in `backup_orig\`, and of `ZDIR.BIN` + `ZZDATA2..6.BIN` in `backup_orig\pristine\`: the pipeline
   reads the cars from there and never touches `ZDIR.BIN` or `GLOBALB.LZC`.
3. **Lifted C.** Lift your `default.xbe` to C into `gen\` with the port's toolkit (nfsu2-sw `tools/regen.sh`,
   with `NFSU2_XBE` and `NFSU2_GEN_DIR`), then apply the mod's hooks from the root of this repo:
   ```
   git apply --ignore-whitespace patches/gen_manual.patch
   ```
4. **Umas.** Everything they need is already in the repo:
   ```
   python uma_build.py --all --steps audio,bake,patch,tex,logo,gen
   blender -b --python uma_pipeline/tazuna_npc_blender.py
   python uma_pipeline/tazuna_npc.py
   ```
   This patches the copies of `ZZDATA2..6.BIN` in `nfsu2x\game\NFSUNDER\`, writes the HD textures to
   `nfsu2x\uma_tex\` and generates the C tables (`uma_table.h`, `uma_frames_*.h`, `uma_hud_atlas.h`) inside nfsu2-sw.
5. **Build** (devkitPro's MSYS2, from the root of this repo):
   ```
   ./build_switch_vk_win.sh
   ```
   The result is `build_switch_vk\nfsu2_recomp.nro`. Vulkan toolchain elsewhere: set `TOOLCHAIN_VK`.
6. **SD.** With the SD mounted as `F:` (for example with Hekate UMS):
   ```
   powershell -File deploy_vk.ps1 -Data
   ```
   It copies `nfsu2x-vulkan.nro`, `uma_tex\`, `uma_sfx\` and `ZZDATA2..6.BIN` to `sdmc:/switch/nfsu2x/`.
   Eject the SD safely.

## ⚙️ Options

Set in `sdmc:/switch/nfsu2x/nfsu2x_env.txt` (one `KEY=value` per line). Some of them:

| Key | Effect |
|---|---|
| `NFSU2_UMA_HUD=0` | the game's original HUD |
| `NFSU2_UMA_STYLE=0` | no cel shader on the Umas |
| `NFSU2_UMA_VICTORY=0` | no victory lap |
| `NFSU2_UMA_ULT=0` | no FINAL SPURT (R3) |
| `NFSU2_UMA_CONTROL=0` / `NFSU2_UMA_STEER=0` | original physics and steering |
| `NFSU2_UMA_ORBIT=0` | the right stick doesn't orbit the camera |
| `NFSU2_UMA_BOING=0` | no bounce sound on collisions |
| `NFSU2_UMA_CARROTS=<%>` | how many carrots a crash throws (default 30) |

## 🐞 Known issues

* T.M. Opera O shows up incomplete in the Quick Race menu preview.
* Only tested with the Vulkan NRO; the OpenGL build is no longer maintained.

## 🙏 Credits

* **Anton** ([antoxa2584x](https://github.com/antoxa2584x)): author of [nfsu2-sw](https://github.com/antoxa2584x/nfsu2-sw),
  the native NFSU2 port to Switch this mod runs on. Thanks for allowing it to be published.
* [xboxrecomp](https://github.com/sp00nznet/xboxrecomp): the static recompilation toolkit the port is built with.
* **Basti** ([bastigamer128](https://github.com/bastigamer128)): the mod.
* *Need for Speed: Underground 2* belongs to Electronic Arts. *Uma Musume Pretty Derby* and its characters, models,
  voices and animation belong to Cygames. The files in `Modelos/`, `sound assets/` and `uma_anim_pkg/` are
  included only for this fan mod; they will be removed if Cygames asks. This is a non-commercial fan project, not affiliated with either company.

## 📄 License

The original code in this repository is under the MIT license (see `LICENSE`). The patches to nfsu2-sw are
published with the permission of nfsu2-sw's author and remain under its terms. The license covers nothing from EA or Cygames
(including the files in `Modelos/`, `sound assets/` and `uma_anim_pkg/`).

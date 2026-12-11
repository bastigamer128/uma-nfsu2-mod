# Uma Musume en NFS Underground 2 (Nintendo Switch)

Mod para el port nativo de **Need for Speed: Underground 2** (Xbox original, NTSC-U) a Nintendo Switch
de [nfsu2-sw](https://github.com/antoxa2584x/nfsu2-sw). Cambia los autos por **caballos-chica de Uma Musume**
que corren de verdad: animación de trote y carrera según la velocidad, galope y voces, cel shading,
HUD estilo Uma Musume (panel PACE, FINAL SPURT), vuelta de victoria y física de "corredora".

> [!IMPORTANT]
> **Este repositorio no trae ningún archivo del juego.** Necesitas tu propia copia del disco de Xbox
> (extraída). Aquí hay código, scripts, parches y los modelos 3D de las Umas (`Modelos/`). Las voces no
> están incluidas.

## Umas incluidas

| # | Uma | Auto que reemplaza |
|---|---|---|
| 0 | Haru Urara | Mazda Miata |
| 1 | Agnes Tachyon | Ford Focus |
| 2 | Gold Ship | Nissan 240SX |
| 3 | Tokai Teio | Honda Civic |
| 4 | Maruzensky (verano) | Nissan Skyline |
| 5 | Silence Suzuka | Toyota Supra |
| 6 | Sakura Bakushin O | Toyota Celica |
| 7 | Kitasan Black | VW Golf |
| 8 | T.M. Opera O | Nissan 350Z |
| 9 | Meisho Doto | Mitsubishi Eclipse |
| 10 | Maruzensky (carrera) | Mazda RX-8 |
| 11 | Rice Shower | Infiniti G35 |
| 12 | Matikanefukukitaru | Toyota Corolla |
| 13 | Matikanetannhauser | Nissan Sentra |

Además, Tazuna Hayakawa reemplaza a la chica de la bandera.

## Qué hay en el repo

```
patches/nfsu2-sw-uma.patch   cambios al port (motor del mod: animación, render Vulkan/GL, audio, HUD, física)
                             contra nfsu2-sw commit d3bbc30
patches/gen_manual.patch     ganchos en el C generado desde tu default.xbe (gen/recomp_*.c)
Modelos/*.glb                modelos 3D de las 14 Umas y de Tazuna (de Cygames, ver Créditos)
umas/<id>.json               una ficha por Uma: auto, piezas, textura, hitbox, cámara, física, voces
uma_build.py                 pipeline: audio, bake, patch, tex, logo, gen, build, deploy
uma_pipeline/                scripts (Blender y Python) que usa uma_build.py
build_uma_car.py             utilidades: lector GLB, DXT1, JDLZ, chunks de NFSU2
build_switch_vk_win.sh       compila el NRO Vulkan con devkitPro (MSYS2 en Windows)
deploy_vk.ps1                copia el NRO y los datos a la SD (F:)
```

## Requisitos

* Tu copia de **NFS Underground 2 de Xbox (NTSC-U)**, extraída (`default.xbe`, `NFSUNDER\`, ...).
* Una Switch con CFW (el port se abre con *title takeover*: mantén **R** al abrir un juego).
* Windows 10/11 con:
  * [devkitPro](https://devkitpro.org/) (devkitA64, switch-sdl2, switch-mesa) con su MSYS2.
  * Toolchain Vulkan para Switch: NVK SDK y glslang compilados para Switch (ver `VULKAN_NOTES.md` de nfsu2-sw).
  * Python 3 con `Pillow`, `numpy` y `capstone`.
  * Blender 4.3 (variable de entorno `BLENDER` con la ruta a `blender.exe`).
  * ffmpeg en el PATH.
* Las **voces** de cada Uma (`sound assets\`, rutas en `umas\<id>.json`, clave `voices`), un sonido de galope
  y la animación `uma_anim_pkg\Umamusume_Running anim.anim`. No se distribuyen aquí. Los modelos `.glb` ya vienen
  en `Modelos\`.

## Instalación (manual, por ahora)

Se está preparando un instalador que haga todo esto solo. Mientras tanto:

1. **Port.** Clona nfsu2-sw al lado de este repo, en una carpeta llamada `nfsu2-sw`, y aplica el parche:
   ```
   git clone https://github.com/antoxa2584x/nfsu2-sw.git
   cd nfsu2-sw
   git checkout d3bbc30
   git apply ../uma-nfsu2-mod/patches/nfsu2-sw-uma.patch
   ```
   (Otra ubicación: variable `NFSU2_SW_DIR`.)
2. **Juego.** Copia el disco extraído a `nfsu2x\game\` dentro de este repo. Guarda una copia de los originales
   `ZDIR.BIN` en `backup_orig\` y `ZDIR.BIN` + `ZZDATA2..6.BIN` en `backup_orig\pristine\`: el pipeline lee los
   autos de ahí y nunca toca `ZDIR.BIN` ni `GLOBALB.LZC`.
3. **C generado.** Traduce tu `default.xbe` a C en `gen\` con el kit del port (`tools/regen.sh` de nfsu2-sw, con
   `NFSU2_XBE` y `NFSU2_GEN_DIR`), y aplica los ganchos del mod desde la raíz de este repo:
   ```
   git apply --ignore-whitespace patches/gen_manual.patch
   ```
4. **Umas.** Con las voces y la animación en su sitio:
   ```
   python uma_build.py --all --steps audio,bake,patch,tex,logo,gen
   python uma_pipeline/tazuna_npc.py
   ```
   Esto parchea las copias de `ZZDATA2..6.BIN` de `nfsu2x\game\NFSUNDER\`, escribe las texturas HD en
   `nfsu2x\uma_tex\` y genera las tablas en C (`uma_table.h`, `uma_frames_*.h`, `uma_hud_atlas.h`) dentro de nfsu2-sw.
   (Tazuna necesita antes `blender -b --python uma_pipeline/tazuna_npc_blender.py`.)
5. **Compilar** (MSYS2 de devkitPro, desde la raíz de este repo):
   ```
   ./build_switch_vk_win.sh
   ```
   Sale `build_switch_vk\nfsu2_recomp.nro`. Toolchain Vulkan en otra carpeta: variable `TOOLCHAIN_VK`.
6. **SD.** Con la SD montada como `F:` (por ejemplo con Hekate UMS):
   ```
   powershell -File deploy_vk.ps1 -Data
   ```
   Copia `nfsu2x-vulkan.nro`, `uma_tex\` y `ZZDATA2..5.BIN`. Copia también las voces (`nfsu2x\uma_sfx\*.wav`
   a `sdmc:/switch/nfsu2x/uma_sfx/`) y `ZZDATA6.BIN` si hiciste a Tazuna. Expulsa la SD de forma segura.

## Opciones

Se ajustan en `sdmc:/switch/nfsu2x/nfsu2x_env.txt` (una línea `CLAVE=valor`). Algunas:

| Clave | Efecto |
|---|---|
| `NFSU2_UMA_HUD=0` | HUD original del juego |
| `NFSU2_UMA_STYLE=0` | sin el shader cel de las Umas |
| `NFSU2_UMA_VICTORY=0` | sin vuelta de victoria |
| `NFSU2_UMA_ULT=0` | sin FINAL SPURT (R3) |
| `NFSU2_UMA_CONTROL=0` / `NFSU2_UMA_STEER=0` | física y dirección originales |
| `NFSU2_UMA_ORBIT=0` | el stick derecho no gira la cámara |
| `NFSU2_UMA_BOING=0` | sin sonido de rebote en los choques |
| `NFSU2_UMA_CARROTS=<%>` | cuántas zanahorias salen en los choques (def. 30) |

## Problemas conocidos

* T.M. Opera O sale incompleta en la vista previa del menú de Quick Race.
* Probado solo con el NRO Vulkan; la versión OpenGL quedó sin mantener.

## Créditos

* **Anton** ([antoxa2584x](https://github.com/antoxa2584x)): autor de [nfsu2-sw](https://github.com/antoxa2584x/nfsu2-sw),
  el port nativo de NFSU2 a Switch sobre el que corre este mod. Gracias por permitir publicarlo.
* [xboxrecomp](https://github.com/sp00nznet/xboxrecomp): el kit de recompilación estática que usa el port.
* **Basti** ([bastigamer128](https://github.com/bastigamer128)): el mod.
* *Need for Speed: Underground 2* es de Electronic Arts. *Uma Musume Pretty Derby* y sus personajes, modelos y voces
  son de Cygames. Los modelos de `Modelos/` son de Cygames y se incluyen solo para este mod de fans; si
  Cygames lo pide, se retiran. Este es un proyecto de fans, sin fines de lucro y sin relación con ninguna de las dos.

## Licencia

El código propio de este repositorio está bajo licencia MIT (ver `LICENSE`). Los parches sobre nfsu2-sw se publican
con permiso de su autor y siguen sujetos a sus condiciones. La licencia no cubre nada de EA ni de Cygames (incluidos los modelos de `Modelos/`).

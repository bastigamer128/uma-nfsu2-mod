#!/usr/bin/env bash
export DEVKITPRO=/opt/devkitpro
export PATH="/opt/devkitpro/tools/bin:/opt/devkitpro/devkitA64/bin:/usr/bin:/bin:$PATH"
set -euo pipefail
echo "=== Configuring Switch NRO ==="

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="${NFSU2_SW_DIR:-$HERE/../nfsu2-sw}"
GEN="${NFSU2_GEN_DIR:-$HERE/gen}"
BUILD="$HERE/build_switch_vk"
TKV="${TOOLCHAIN_VK:-$HERE/../toolchain_vk}"

/usr/bin/cmake -S "$REPO" -B "$BUILD" -G Ninja \
    -DCMAKE_TOOLCHAIN_FILE="$DEVKITPRO/cmake/Switch.cmake" \
    -DCMAKE_BUILD_TYPE=Release \
    -DXBOXRECOMP_DIR="$REPO/xboxrecomp" \
    -DNFSU2_GEN_DIR="$GEN" \
    -DNFSU2_SWITCH_ICON="$REPO/assets/icon.jpg" \
    -DNFSU2_VULKAN=ON -DNVK_SDK="$TKV/nvk/portlibs/switch" -Dglslang_DIR="$TKV/glslang-switch/lib/cmake/glslang" \
    -DNFSU2_FFMPEG_DIR= \
    -DNFSU2_LTO=OFF -DNFSU2_SWITCH_APP_NAME="NFS U2 Uma (VULKAN)"

echo "=== Building Switch NRO (Vulkan) ==="
/usr/bin/ninja -C "$BUILD" -j6
ls -lh "$BUILD/nfsu2_recomp.nro"

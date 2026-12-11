# Copia a la SD (Hekate UMS, F:) solo lo de Vulkan: nfsu2x-vulkan.nro, uma_tex\*.utex/.ulog y ZZDATA2-5.
# NO toca nfsu2x.nro (OpenGL congelado de respaldo desde 2026-12-08).
#   powershell -File "NFS uma\deploy_vk.ps1"          (NRO + texturas)
#   powershell -File "NFS uma\deploy_vk.ps1" -Data    (+ ZZDATA2-5, ~1 GB)
param([switch]$Data)
$root = $PSScriptRoot
$dst = "F:\switch\nfsu2x"
if (-not (Test-Path $dst)) { Write-Error "No encuentro $dst (monta la SD con Hekate UMS)"; exit 1 }
Copy-Item (Join-Path $root "build_switch_vk\nfsu2_recomp.nro") (Join-Path $dst "nfsu2x-vulkan.nro") -Force
New-Item -ItemType Directory -Force (Join-Path $dst "uma_tex") | Out-Null
Copy-Item (Join-Path $root "nfsu2x\uma_tex\*") (Join-Path $dst "uma_tex") -Force
if ($Data) {
    foreach ($zz in "ZZDATA2.BIN", "ZZDATA3.BIN", "ZZDATA4.BIN", "ZZDATA5.BIN") {
        Write-Host "copiando $zz ..."
        Copy-Item (Join-Path $root "nfsu2x\game\NFSUNDER\$zz") (Join-Path $dst "game\NFSUNDER\$zz") -Force
    }
}
Get-Item (Join-Path $dst "nfsu2x-vulkan.nro") | Select-Object Name, Length, LastWriteTime
if ($Data) { Get-Item (Join-Path $dst "game\NFSUNDER\ZZDATA[2-5].BIN") | Select-Object Name, Length, LastWriteTime }
Write-Host "Listo. Expulsa F: de forma segura."

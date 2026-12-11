# Copies the Vulkan build to the SD (Hekate UMS, F:): nfsu2x-vulkan.nro, uma_tex\*.utex/.ulog, uma_sfx\*.wav and ZZDATA2-6.
#   powershell -File deploy_vk.ps1          (NRO + textures + voices)
#   powershell -File deploy_vk.ps1 -Data    (+ ZZDATA2-6, ~1 GB)
param([switch]$Data, [string]$Drive = "F:")
$root = $PSScriptRoot
$dst = "$Drive\switch\nfsu2x"
if (-not (Test-Path $dst)) { Write-Error "$dst not found (mount the SD with Hekate UMS)"; exit 1 }
Copy-Item (Join-Path $root "build_switch_vk\nfsu2_recomp.nro") (Join-Path $dst "nfsu2x-vulkan.nro") -Force
New-Item -ItemType Directory -Force (Join-Path $dst "uma_tex") | Out-Null
Copy-Item (Join-Path $root "nfsu2x\uma_tex\*") (Join-Path $dst "uma_tex") -Force
New-Item -ItemType Directory -Force (Join-Path $dst "uma_sfx") | Out-Null
Copy-Item (Join-Path $root "nfsu2x\uma_sfx\*.wav") (Join-Path $dst "uma_sfx") -Force
if ($Data) {
    foreach ($zz in "ZZDATA2.BIN", "ZZDATA3.BIN", "ZZDATA4.BIN", "ZZDATA5.BIN", "ZZDATA6.BIN") {
        Write-Host "copying $zz ..."
        Copy-Item (Join-Path $root "nfsu2x\game\NFSUNDER\$zz") (Join-Path $dst "game\NFSUNDER\$zz") -Force
    }
}
Get-Item (Join-Path $dst "nfsu2x-vulkan.nro") | Select-Object Name, Length, LastWriteTime
Write-Host "Done. Eject $Drive safely."

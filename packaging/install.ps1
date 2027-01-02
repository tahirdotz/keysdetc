# Per-user install, no admin rights needed. Run from the folder that contains keysdetc-keys.exe.
#   powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = "Stop"
$src  = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA "Programs\KeySDetc"
$data = Join-Path $env:LOCALAPPDATA "KeySDetc"

Get-Process keysdetc-agent -ErrorAction SilentlyContinue | Stop-Process -Force
$runningSupervisor = Join-Path $dest "keysdetc-keys.exe"
if (Test-Path $runningSupervisor) { & $runningSupervisor --stop 2>$null }
Get-Process keysdetc-keys -ErrorAction SilentlyContinue | Stop-Process -Force
New-Item -ItemType Directory -Force -Path $dest, $data | Out-Null
# Keep an existing agent.yaml (server address, enrollment code) while updating
# every other packaged file.
Get-ChildItem -LiteralPath $src -Force |
    Where-Object { $_.Name -ne "agent.yaml" } |
    Copy-Item -Destination $dest -Recurse -Force
if (-not (Test-Path (Join-Path $dest "agent.yaml")) -and (Test-Path (Join-Path $src "agent.yaml"))) {
    Copy-Item (Join-Path $src "agent.yaml") $dest
}
# One visible background exe owns the hook/tray, V3 keylogger, and embedded
# Python V1/V2 work. There is no Python child process.
Set-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "KeySDetc" `
    -Value ('"{0}" --supervisor' -f (Join-Path $dest "keysdetc-keys.exe"))
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "KeySDetcKeys" -ErrorAction SilentlyContinue
Start-Process (Join-Path $dest "keysdetc-keys.exe") -ArgumentList "--supervisor" -WindowStyle Hidden
Write-Host "Installed to $dest. The consent window opens now; nothing is recorded until you agree."

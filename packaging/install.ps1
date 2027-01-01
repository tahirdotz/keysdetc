# Per-user install, no admin rights needed. Run from the folder that contains keysdetc-agent.exe.
#   powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = "Stop"
$src  = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA "Programs\KeySDetc"
$data = Join-Path $env:LOCALAPPDATA "KeySDetc"

Get-Process keysdetc-agent -ErrorAction SilentlyContinue | Stop-Process -Force
Get-Process keysdetc-keys -ErrorAction SilentlyContinue | Stop-Process -Force
New-Item -ItemType Directory -Force -Path $dest, $data | Out-Null
Copy-Item -Path (Join-Path $src "*") -Destination $dest -Recurse -Force
# keep an existing agent.yaml (server address, enrollment code)
if (-not (Test-Path (Join-Path $dest "agent.yaml")) -and (Test-Path (Join-Path $src "agent.yaml"))) {
    Copy-Item (Join-Path $src "agent.yaml") $dest
}
# One background exe starts the Python agent child for V1/V2 and owns the
# C# hook/tray for V3. The child has no tray in supervisor mode.
Set-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "KeySDetc" `
    -Value ('"{0}" --supervisor' -f (Join-Path $dest "keysdetc-keys.exe"))
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "KeySDetcKeys" -ErrorAction SilentlyContinue
Start-Process (Join-Path $dest "keysdetc-keys.exe") -ArgumentList "--supervisor" -WindowStyle Hidden
Write-Host "Installed to $dest. The consent window opens now; nothing is recorded until you agree."

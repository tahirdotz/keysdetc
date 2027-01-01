# Removes the agent. By default also deletes all collected data (local + server copy).
#   powershell -ExecutionPolicy Bypass -File uninstall.ps1 [-KeepData]
param([switch]$KeepData)
$dest = Join-Path $env:LOCALAPPDATA "Programs\KeySDetc"
$data = Join-Path $env:LOCALAPPDATA "KeySDetc"

Get-Process keysdetc-agent -ErrorAction SilentlyContinue | Stop-Process -Force
Get-Process keysdetc-keys -ErrorAction SilentlyContinue | Stop-Process -Force
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "KeySDetcKeys" -ErrorAction SilentlyContinue
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "KeySDetc" -ErrorAction SilentlyContinue
if (-not $KeepData) {
    $cli = Join-Path $dest "keysdetc-agentc.exe"
    if (Test-Path $cli) { & $cli delete-data }
    Remove-Item -Recurse -Force $data -ErrorAction SilentlyContinue
}
Set-Location $env:TEMP
Remove-Item -Recurse -Force $dest -ErrorAction SilentlyContinue
Write-Host "KeySDetc removed."

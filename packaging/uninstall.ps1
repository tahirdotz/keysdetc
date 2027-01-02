# Removes the agent. By default also deletes all collected data (local + server copy).
#   powershell -ExecutionPolicy Bypass -File uninstall.ps1 [-KeepData]
param([switch]$KeepData)
$dest = Join-Path $env:LOCALAPPDATA "Programs\KeySDetc"
$data = Join-Path $env:LOCALAPPDATA "KeySDetc"
$supervisor = Join-Path $dest "keysdetc-keys.exe"

Get-Process keysdetc-agent -ErrorAction SilentlyContinue | Stop-Process -Force
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "KeySDetcKeys" -ErrorAction SilentlyContinue
Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "KeySDetc" -ErrorAction SilentlyContinue
if (-not $KeepData) {
    # Ask the running supervisor to delete local and server data before stopping it.
    # The request is acknowledged only after the embedded Python delete path finishes.
    $deleteExit = 1
    if (Test-Path $supervisor) {
        & $supervisor --delete-data
        $deleteExit = $LASTEXITCODE
    }
    if ($deleteExit -ne 0) {
        Write-Warning "The supervisor was not running or did not confirm server-side deletion."
    }
}
if (Test-Path $supervisor) { & $supervisor --stop 2>$null }
Get-Process keysdetc-keys -ErrorAction SilentlyContinue | Stop-Process -Force
if (-not $KeepData) {
    Remove-Item -Recurse -Force $data -ErrorAction SilentlyContinue
}
Set-Location $env:TEMP
Remove-Item -Recurse -Force $dest -ErrorAction SilentlyContinue
Write-Host "KeySDetc removed."

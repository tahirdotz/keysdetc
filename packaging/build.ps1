# Build the single C# supervisor plus its embedded Python runtime. Run from the project folder on Windows.
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1
#   ... -SkipTests                 skip the self-test (only if it fails for a reason you understand)
#   ... -CertThumbprint <sha1>     sign with a code-signing certificate from your certificate store
param([string]$CertThumbprint = "", [string]$TimestampUrl = "http://timestamp.digicert.com", [switch]$SkipTests)

# Pick an installed Python 3.11+ (older, well-tested versions first). Probed via cmd so a missing
# version does not raise a PowerShell error.
$pyver = $null
foreach ($v in "3.11") {
    cmd /c "py -$v -c pass >nul 2>&1"
    if ($LASTEXITCODE -eq 0) { $pyver = $v; break }
}
if (-not $pyver) {
    Write-Host "Python 3.11 or newer was not found. Install it from python.org (tick 'Add python.exe to PATH'), then run this again." -ForegroundColor Red
    exit 1
}
Write-Host "Using Python $pyver"
$ErrorActionPreference = "Stop"
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed - send the lines above to the developer" } }

if (-not (Test-Path .venv-win\Scripts\python.exe) -or
    (& .\.venv-win\Scripts\python.exe -c "import sys; print(sys.version_info[:2] == (3,11))").Trim() -ne "True") {
    if (Test-Path .venv-win) { Remove-Item -Recurse -Force .venv-win }   # left over from a failed run
    py "-$pyver" -m venv .venv-win; Check "creating the Python environment"
}
.\.venv-win\Scripts\python -m pip install -q --upgrade pip; Check "updating pip"
.\.venv-win\Scripts\python -m pip install -q -e ".[agent,build,dev]"; Check "installing the libraries"
if (-not $SkipTests) {
    # agent tests only: the server tests need PostgreSQL-side libraries that are not part of the agent
    .\.venv-win\Scripts\python -m pytest -q tests\agent
    if ($LASTEXITCODE -ne 0) { throw "self-test failed - not building (re-run with -SkipTests to build anyway)" }
}
New-Item -ItemType Directory -Force -Path dist\KeySDetc | Out-Null
Remove-Item -LiteralPath "dist\KeySDetc\keysdetc-agent.exe" -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath "dist\KeySDetc\keysdetc-agentc.exe" -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath "dist\KeySDetc\_internal" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item src\keysdetc\agent\agent.example.yaml dist\KeySDetc\agent.example.yaml
Copy-Item src\keysdetc\agent\categories.yaml   dist\KeySDetc\categories.yaml
Copy-Item packaging\install.ps1, packaging\uninstall.ps1, packaging\install.cmd, packaging\uninstall.cmd dist\KeySDetc\
# ready-made settings for the office pilot server (server address and its certificate)
if (Test-Path deploy\hr-server\for-laptops\agent.yaml) {
    Copy-Item deploy\hr-server\for-laptops\agent.yaml, deploy\hr-server\for-laptops\cert.pem dist\KeySDetc\
    Write-Host "Included agent.yaml + cert.pem for the company server."
} else {
    Write-Host "No deploy\hr-server\for-laptops\agent.yaml - the agent will run local-only until you add one."
}

# --- visible V3 keylogger and embedded-agent supervisor (C#, in-box compiler) ---
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe" }
if (-not (Test-Path $csc)) { throw "csc.exe not found - .NET Framework 4 is part of Windows, is it disabled?" }
& $csc /nologo /unsafe /target:exe /optimize+ /platform:anycpu /r:System.Windows.Forms.dll /r:System.Drawing.dll /out:dist\KeySDetc\keysdetc-keys.exe native\keyslog\KeysLog.cs native\keyslog\PythonRuntime.cs
Check "compiling the keystroke log"

# Portable Python 3.11 runtime for the C# process. Copy the installed base
# runtime, stdlib and venv site-packages; source package is copied into
# site-packages so the embedded process has no editable .pth dependency.
$runtime = "dist\KeySDetc\python-runtime"
New-Item -ItemType Directory -Force -Path $runtime\Lib\site-packages | Out-Null
$base = (& py "-3.11" -c "import sys; print(sys.base_prefix)").Trim()
foreach ($dll in "python311.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll") {
    $src = Join-Path $base $dll
    if (-not (Test-Path $src)) { throw "required Python runtime DLL missing: $dll" }
    Copy-Item $src $runtime
}
Copy-Item (Join-Path $base "Lib") $runtime -Recurse -Force
Copy-Item (Join-Path $base "DLLs") $runtime -Recurse -Force
Remove-Item -Recurse -Force (Join-Path $runtime "Lib\test") -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force (Join-Path $runtime "Lib\site-packages") -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $runtime\Lib\site-packages | Out-Null
Copy-Item ".venv-win\Lib\site-packages\*" $runtime\Lib\site-packages -Recurse -Force
Copy-Item "src\keysdetc" $runtime\Lib\site-packages\keysdetc -Recurse -Force
Check "building the portable embedded Python runtime"

New-Item -ItemType Directory -Force -Path build\keyslog | Out-Null
& $csc /nologo /target:exe /platform:anycpu /out:build\keyslog\PythonRuntimeInitTest.exe native\keyslog\PythonRuntimeInitTest.cs
Check "compiling the portable Python init smoke test"
& build\keyslog\PythonRuntimeInitTest.exe
Check "portable Python init smoke test"

if ($CertThumbprint) {
    $signtool = (Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" | Sort-Object FullName | Select-Object -Last 1).FullName
    if (-not $signtool) { throw "signtool.exe not found - install the Windows SDK" }
    foreach ($exe in "dist\KeySDetc\keysdetc-keys.exe") {
        & $signtool sign /sha1 $CertThumbprint /fd SHA256 /tr $TimestampUrl /td SHA256 $exe
        if ($LASTEXITCODE -ne 0) { throw "signing failed: $exe" }
    }
    Write-Host "Signed."
} else {
    Write-Host "Not signed (fine for the pilot: each laptop's owner allows it once)."
}
Write-Host "Done: dist\KeySDetc"

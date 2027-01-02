# Test V1, V2 and V3 on one Windows machine. Run from the project folder:
#   powershell -ExecutionPolicy Bypass -File scripts\test-windows.ps1
#   ... -Cmu          also run the legacy fixed-prompt public benchmark (needs build\cmu\cmu.csv)
# Nothing here reads your keyboard, installs the agent or contacts a server outside this PC.
# Logs go to build\windows-test\<time>\. Exit code 0 means every step passed.
param([switch]$Cmu)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$out = Join-Path $root "build\windows-test\$stamp"
New-Item -ItemType Directory -Force -Path $out | Out-Null
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONIOENCODING = "utf-8"
$results = [System.Collections.Generic.List[object]]::new()

function Invoke-Step([string]$Name, [scriptblock]$Block) {
    Write-Host "`n=== $Name" -ForegroundColor Cyan
    $log = Join-Path $out (($Name -replace '[^A-Za-z0-9]+', '-').Trim('-') + ".log")
    $global:LASTEXITCODE = 0
    $t0 = Get-Date
    # Windows PowerShell 5.1 wraps each stderr line of a program in an ErrorRecord; print its text.
    # Logs are written as UTF-8 (Tee-Object in 5.1 would write UTF-16).
    $lines = & $Block 2>&1 | ForEach-Object {
        $text = if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { "$_" }
        Write-Host $text
        $text
    }
    $lines | Out-File -FilePath $log -Encoding utf8
    $ok = ($LASTEXITCODE -eq 0)
    $secs = [int]((Get-Date) - $t0).TotalSeconds
    $results.Add([pscustomobject]@{ Step = $Name; Result = $(if ($ok) { "PASS" } else { "FAIL" }); Seconds = $secs })
    Write-Host ("--- {0}: {1} ({2}s, log {3})" -f $Name, $(if ($ok) { "PASS" } else { "FAIL" }), $secs, $log) `
        -ForegroundColor $(if ($ok) { "Green" } else { "Red" })
}

# ------------------------------------------------------------ Python 3.11+
$py = Join-Path $root ".venv-win\Scripts\python.exe"
if (-not (Test-Path $py)) {
    $made = $false
    foreach ($v in "3.11", "3.12", "3.13") {
        cmd /c "py -$v -c pass >nul 2>&1"
        if ($LASTEXITCODE -eq 0) { py "-$v" -m venv .venv-win; $made = $true; break }
    }
    if (-not $made -and (Get-Command uv -ErrorAction SilentlyContinue)) {
        uv venv --seed --python 3.11 .venv-win; $made = ($LASTEXITCODE -eq 0)
    }
    if (-not $made) { Write-Host "Install Python 3.11 from python.org (or uv), then run this again." -ForegroundColor Red; exit 1 }
}
Write-Host "Python: $(& $py --version)"
Invoke-Step "Install dependencies" {
    & $py -m pip install -q --upgrade pip
    & $py -m pip install -q -e ".[agent,server,dev,analysis,build]" playwright
}

# ------------------------------------------------------------ all versions
Invoke-Step "Python test suite (agent, server, analysis, V3 study)" { & $py -m pytest -q -p no:cacheprovider }
if (Get-Command node -ErrorAction SilentlyContinue) {
    Invoke-Step "Node tests (volunteer exercise pages)" { node --test tests/typing-exercises.test.cjs }
} else { Write-Host "Node.js not found: skipping the two page tests." -ForegroundColor Yellow }

# ------------------------------------------------------------ V1 agent on Windows
Invoke-Step "V1 Windows layer smoke test (hook, DPAPI, UI Automation)" { & $py scripts\windows_smoke.py }

# ------------------------------------------------------------ V1 + V2 end to end
Invoke-Step "V1 and V2 end to end (agent -> server -> analysis)" {
    & $py scripts\e2e_v1_v2.py --keep (Join-Path $out "e2e")
}

# ------------------------------------------------------------ V3
Invoke-Step "Legacy fixed-prompt parity tests" { & $py research\test_cmu_study.py -v }
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (Test-Path $csc) {
    Invoke-Step "Legacy PromptLab build and tests (C#)" {
        New-Item -ItemType Directory -Force -Path build | Out-Null
        & $csc /nologo /target:winexe /out:build\PromptLab.exe research\PromptLab.cs research\TimingFeatures.cs
        if ($LASTEXITCODE -eq 0) {
            & $csc /nologo /main:PromptLabTests /out:build\PromptLabTests.exe research\PromptLab.cs research\TimingFeatures.cs research\PromptLabTests.cs
        }
        if ($LASTEXITCODE -eq 0) { & .\build\PromptLabTests.exe }
    }
} else { Write-Host ".NET Framework C# compiler not found: skipping PromptLab." -ForegroundColor Yellow }
Invoke-Step "V3 keylogger feed / Python summarize" {
    New-Item -ItemType Directory -Force -Path build\keyslog | Out-Null
    & $csc /nologo /target:exe /optimize+ /platform:anycpu /r:System.Windows.Forms.dll /r:System.Drawing.dll /out:build\keyslog\keysdetc-keys.exe native\keyslog\KeysLog.cs native\keyslog\PythonRuntime.cs
    if ($LASTEXITCODE -ne 0) { throw "keylogger compile failed" }
    $feed = Join-Path $out "study-feed.txt"
    $ticks = 0
    $targets = @(0x50,0x4C,0x41,0x59,0x20,0x4D,0x55,0x53,0x49,0x43)
    $lines = [System.Collections.Generic.List[string]]::new()
    for ($row=0; $row -lt 5; $row++) {
        foreach ($vk in $targets) {
            $ticks += 100000; $lines.Add("down $vk $ticks")
            $ticks += 50000; $lines.Add("up $vk $ticks")
        }
    }
    Set-Content -Path $feed -Value $lines -Encoding ascii
    & .\build\keyslog\keysdetc-keys.exe --feed $feed
    if ($LASTEXITCODE -ne 0) { throw "keylogger feed failed" }
    & $py -c "from pathlib import Path; from keysdetc.agent.study import read_block; p=max(Path.home().joinpath('AppData','Local','KeySDetc','study-spool').glob('study-block-*.json'), key=lambda x:x.stat().st_mtime); q=read_block(p); print('legacy block:',len(q['zones']),len(q['positions']))"
}

if ($Cmu) {
    if (Test-Path build\cmu\cmu.csv) {
        Invoke-Step "Legacy CMU benchmark: zones vs positions" { & $py research\cmu_study.py build\cmu\cmu.csv }
        Invoke-Step "Legacy CMU benchmark: 19 vs 36 features" { & $py research\cmu_study.py build\cmu\cmu.csv --rich }
        Invoke-Step "Legacy CMU benchmark: all 11 models" { & $py research\paired.py build\cmu\cmu.csv }
    } else {
        Write-Host "build\cmu\cmu.csv is missing. See docs\WINDOWS_TESTING.md, section 'Legacy fixed-prompt public benchmark'." -ForegroundColor Red
        $results.Add([pscustomobject]@{ Step = "V3 CMU benchmark"; Result = "FAIL"; Seconds = 0 })
    }
}

Write-Host "`n=== Summary" -ForegroundColor Cyan
$table = $results | Format-Table -AutoSize | Out-String
$table | Out-File -FilePath (Join-Path $out "summary.txt") -Encoding utf8
Write-Host $table
Write-Host "Logs: $out"
if ($results | Where-Object { $_.Result -ne "PASS" }) { exit 1 }
exit 0

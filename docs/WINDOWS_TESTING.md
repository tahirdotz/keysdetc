# Testing V1, V2 and V3 on Windows

This guide sets up the project on one Windows 10/11 PC and tests all three versions.
None of these tests read your keyboard, install the agent or send anything off the PC.

| Version | What it is | Where it lives |
|---|---|---|
| **V1** | The workstation agent records **shuffled keyboard-zone timings**. The server scores them with **scaled Manhattan distance**. | `src/keysdetc/agent`, `server`, `common/manhattan.py` (`ManhattanModel`) |
| **V2** | The same zone data, scored with **log-scaled Manhattan**: each feature's scaled distance becomes `log(1 + d)` before averaging. Scoring only, so no workstation update. | `common/manhattan.py` (`LogManhattanModel`), `keysdetc-analyze compare` |
| **V3** | The normal, voluntary **plaintext keylogger** in the visible C# supervisor. It writes the translated text and foreground process name to the local `keystrokes.log`; it is not uploaded by V1. | `native/keyslog/KeysLog.cs`, `packaging/`, consent text |

The fixed-prompt service, browser pages, PromptLab and CMU scripts remain legacy research
compatibility code. They are not the normal V3 collection path.

In `individual-keys.html` and `docs/v2-volunteer-preview.html`, "V1" and "V2" instead mean
*zones* versus *individual keys*. That demo page is a legacy fixed-prompt reference, not the
current V3 keylogger.

## 1. Install once

| Tool | Needed for | How |
|---|---|---|
| Python 3.11 (3.12/3.13 also work) | everything | [python.org](https://www.python.org/downloads/windows/) with "Add to PATH" ticked, or `uv python install 3.11` |
| Node.js 20+ | two page tests | [nodejs.org](https://nodejs.org) |
| .NET Framework C# compiler | build the supervisor and legacy C# tests | already in Windows: `%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe` |
| Docker Desktop | only the PostgreSQL server deployment | [docker.com](https://www.docker.com/products/docker-desktop/) (none of the tests below need it) |

## 2. Run every test with one command

```powershell
powershell -ExecutionPolicy Bypass -File scripts\test-windows.ps1
```

The script creates `.venv-win` if it is missing and installs the libraries. It then runs the steps
below and prints a PASS/FAIL table. Logs go to `build\windows-test\<time>\`.

| Step | Version | What it proves |
|---|---|---|
| Python test suite | all | agent pipeline and privacy, server API and migrations, features, analysis and legacy study service |
| Node tests | legacy pages | The two volunteer pages compute their reference scores correctly |
| `scripts\windows_smoke.py` | V1 | DPAPI, encrypted buffer, foreground/password probe and the low-level keyboard hook. It injects F24 and counts only that key. |
| `scripts\e2e_v1_v2.py` | V1, V2 | Six synthetic typists over five days: real agent pipeline → live local server (SQLite) → `takeover`, `summary`, `baseline`, `compare`, then "Delete my data" |
| `research\test_cmu_study.py` | legacy | C# scorer matches an independent Python implementation |
| PromptLab build and tests | legacy | The old fixed-prompt C# exercise compiles and passes its logic tests |
| `keysdetc-keys.exe --feed` + Python `read_block` | legacy | The old feed block remains deterministic without a browser |
| installed supervisor checklist | V3 | Consent, local plaintext log, pause/resume, delete, restart and tray lifecycle |
| `-Cmu` switch | legacy | The public benchmark, once `build\cmu\cmu.csv` exists (section 5) |

## 3. Results on this PC (1 January 2027)

Windows 10 Pro 19045, Python 3.11.17, Node 24, Chrome, branch `claude/project-setup-methodology-test-f44a31`.

| Check | Result |
|---|---|
| Python tests | 194 passed (176 before this branch + 18 new) |
| Node tests | 2 passed |
| Windows layer smoke test | 11/11. First run of the agent's Windows code on Windows. Hook callback averages 12 µs with a 26 µs maximum; Windows drops a hook at about 300 ms. |
| Embedded build (`packaging\build.ps1`) | `dist\KeySDetc\keysdetc-keys.exe` plus `python-runtime\` are built; no PyInstaller agent executables are produced |
| V1/V2 end to end | below |
| Legacy parity tests, PromptLab, feed | compatibility checks; not the normal V3 experiment |
| V3 keylogger | requires the manual installed-supervisor checklist below |

End-to-end run on synthetic typists (`scripts\e2e_v1_v2.py`, seed 7). **These are not research
results**: simulated people differ only in average speed, so they are far easier to tell apart
than real people. The run checks that every step works and that V1 and V2 see the same windows.

| Records per window | Owner tests | Other tests | V1 EER | V2 EER |
|---:|---:|---:|---:|---:|
| 50 | 362 | 1810 | 6.08% | 6.63% |
| 100 | 177 | 885 | 3.45% | 4.07% |
| 200 | 87 | 435 | 2.30% | 2.18% |

The recorded impostor session (SIM2 typing on SIM1's laptop) was caught at every window size
after 1,050 to 1,400 keystrokes. "Delete my data" left 0 keys on the server.

Legacy fixed-prompt results on the public CMU data (51 typists; enrol on sessions 1-4, calibrate on
5-6, test on 7-8).
HTER is held-out half total error; lower is better. Full tables are in `research\paired_results.txt`.

| Holds per window | zones (V1 method) | zones_log (V2 method) | compact19 (positions) | sides22 | fusion |
|---:|---:|---:|---:|---:|---:|
| 50 | 17.23% | 18.88% | 13.24% | 13.65% | 13.95% |
| 100 | 16.53% | 17.41% | 12.51% | 12.73% | 13.20% |
| 200 | 13.25% | 15.34% | 13.40% | 12.77% | 12.36% |

Individual positions beat zones by about 4 points at 50 and 100 holds (paired intervals exclude
zero). At 200 holds the gap is +0.15 points, with an interval of −2.59 to +3.25, so a tie cannot be
ruled out. The log score (V2) had higher error than plain scaled distance in every matched
comparison but one (compact19 at 200 holds, 0.12 points lower, well within noise). Adding more
features (36 instead of 19) made results worse.

## 4. Each version by hand

```powershell
.\.venv-win\Scripts\python -m pytest -q
.\.venv-win\Scripts\python scripts\windows_smoke.py
.\.venv-win\Scripts\python scripts\e2e_v1_v2.py --keep build\e2e
```

**V1 with a real server on this PC, no Docker.** This uses SQLite and plain HTTP on localhost only.

```powershell
$env:KEYSDETC_DATABASE_URL = "sqlite:///build/server.db"
$env:KEYSDETC_ADMIN_KEY = "a-long-local-admin-key"
.\.venv-win\Scripts\keysdetc-server serve --host 127.0.0.1 --port 8443
```

With Docker Desktop running, `docker compose up -d --build` starts the PostgreSQL version from the README.

**Installed supervisor on your own typing.** This is opt-in and local only. Leave `server_url` empty
in `agent.yaml`. `diagnose` stores nothing. Build first, then start the single tray process:

```powershell
.\.venv-win\Scripts\python -m keysdetc.agent diagnose
.\packaging\build.ps1
Start-Process .\dist\KeySDetc\keysdetc-keys.exe -ArgumentList '--supervisor'
.\dist\KeySDetc\keysdetc-keys.exe --status
```

The consent window must be accepted before collection starts. V1 stores shuffled zone timings in
`%LOCALAPPDATA%\KeySDetc\buffer.db`; V3 writes the explicitly disclosed plaintext log to
`%LOCALAPPDATA%\KeySDetc\keystrokes.log`.

Test the tray in this order:

1. Accept consent and type a harmless sentence in Notepad. Confirm the V3 log contains it and that
   V1 counters/buffer activity change.
2. Choose **Pause / resume**. Type again and confirm neither V1 nor the V3 log changes. Resume.
3. Stop and restart the supervisor. Confirm a paused state remains paused.
4. Choose **Delete my data** and confirm. Verify the plaintext log, V1 outbox, V2 reports and study
   spool are gone, and that the process remains paused.
5. Configure `server_url` only for an approved local test server and verify retry/offline behavior.

**V2** needs a database with real or simulated typing:

```powershell
$env:KEYSDETC_DATABASE_URL = "sqlite:///build/e2e/server.db"
.\.venv-win\Scripts\keysdetc-analyze compare --out build\comparisons
```

**Legacy fixed-prompt study service on this PC (optional):**

```powershell
.\.venv-win\Scripts\python -m keysdetc.study --db build\study.db invite P001 train
.\.venv-win\Scripts\python -m keysdetc.study --db build\study.db serve
```

Open `http://127.0.0.1:8765` followed by the printed `/#...` path. After ten blocks, issue
`calibrate`, then `genuine`, then `impostor`. Get results with `report` and `summary`.

## 5. Legacy fixed-prompt public benchmark

The benchmark uses the CMU keystroke dataset (Killourhy and Maxion, 2009), about 4.5 MB of CSV.
The scripts check its SHA-256 before use.

```powershell
New-Item -ItemType Directory -Force -Path build\cmu
curl.exe -fsSL https://www.cs.cmu.edu/~keystroke/DSL-StrongPasswordData.csv -o build\cmu\cmu.csv
powershell -ExecutionPolicy Bypass -File scripts\test-windows.ps1 -Cmu
```

Compare the output with `research\cmu_results.txt`, `cmu_rich_results.txt` and `paired_results.txt`.

## 6. Problems seen on this PC, and the fixes

| Problem | Fix |
|---|---|
| Only Python 3.12/3.13 installed | `uv python install 3.11`, then `uv venv --seed --python 3.11 .venv-win` |
| `packaging\build.ps1` fails with "No module named pip" | The venv came from `uv venv` without `--seed`. Run `uv pip install --python .venv-win\Scripts\python.exe pip`. |
| `docker compose` cannot reach the engine | Start Docker Desktop first. None of the tests need Docker. |
| Windows Defender or SmartScreen warns about `keysdetc-keys.exe` | Expected for an unsigned program with a global keyboard hook. Sign it (`build.ps1 -CertThumbprint`) and have IT allow-list the hash. See `docs\METHODS_AND_RESEARCH.md` §7. |

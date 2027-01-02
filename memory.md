# KeySDetc whole-context memory

This file records the work done in this chat/repository so a future session can
continue without re-discovering the project state.

## Current repository state

- Repository: `tahirdotz/keysdetc`
- Local repo: `C:\Users\SinhaWiz\Downloads\keysdetc-1`
- Current HEAD at the last check: `b582db7cf5a63d961d6e9e1f0def29507ae94392`
- Current HEAD subject: `P3-19: add explicit feed config path`
- Worktree at the last check: clean
- Current `dist\KeySDetc` output contains:
  - `keysdetc-keys.exe`
  - `python-runtime\`
  - `agent.example.yaml`
  - `categories.yaml`
  - `install.cmd`
  - `install.ps1`
  - `uninstall.cmd`
  - `uninstall.ps1`
- Current `dist\KeySDetc` no longer contains `keysdetc-agent.exe`,
  `keysdetc-agentc.exe`, or `_internal`.
- Last process check showed no `keysdetc-keys` and no `keysdetc-agent`.

## Original request

The user wanted the existing keylogger to become the one background EXE that
can own V1, V2 and V3 testing instead of the browser-based V3 exercise.

The exact target was:

- one C# EXE process only
- C# owns V1 capture and V3 capture
- embedded CPython 3.11 owns V1 processing/storage/upload
- embedded Python owns V2 background compare/scoring
- C# V3 fixed-prompt collection writes block JSON
- Python submits V3 block summaries
- no Python child process
- no PyInstaller
- no pythonnet
- no new NuGet/pip package
- C# 5 only
- Python C API only
- exactly two normal Python exports: `embedded.push` and
  `embedded.submit_block`

The final implementation also added `embedded.stop()` and
`embedded.delete_data()` because P0-2/P0-5 required lifecycle/delete
operations. The user resolved the exact-export conflict by allowing a third
export `embedded.stop()`. `delete_data()` was later added for exact tray
Delete Data.

## Current exact architecture

### C# exact process

`native\keyslog\KeysLog.cs` is the exact process entry point.

It:

- installs one low-level `WH_KEYBOARD_LL` hook
- owns the main message pump
- owns tray icon
- owns `--status`, `--stop`, `--feed`, `--study`, `--supervisor`,
  `--no-tray`
- reads raw VK, scan, flags and timestamp
- queues raw events to a `ConcurrentQueue<RawEvent>`
- drains them on the flusher thread
- sends raw V1 events to embedded Python through `PythonRuntime.Push`
- processes plaintext text logging off the hook thread
- processes V3 fixed-prompt down/up collection off the hook thread
- writes V3 block JSON to `%LOCALAPPDATA%\KeySDetc\study-spool`
- creates a GUID idempotency key per block
- registers Ctrl+Shift+B to arm a V3 block
- tray has Arm block
- tray has Pause / resume
- tray has Delete my data
- tray has Stop
- tray has Open log and Status
- rehooks on the supervisor timer
- normal main-thread cleanup on WM_APP_STOP
- calls embedded Python stop before `Py_Finalize`

The exact process does not launch `keysdetc-agent.exe`.

### Embedded Python

`native\keyslog\PythonRuntime.cs` P/Invokes Python 3.11 C API.

It:

- loads `python311.dll` from `python-runtime`
- sets Python home/path
- initializes Python
- calls `PyEval_SaveThread`
- ensures GIL for Python calls
- starts `keysdetc.agent.embedded`
- retrieves `push`, `submit_block`, `stop`, `delete_data`
- calls Python through tuple args and `PyObject_Call`
- finalizes Python

`src\keysdetc\agent\embedded.py`:

- loads `AgentConfig`
- creates `Store`
- asks consent if consent version changed
- creates `AgentCore`
- starts V1 worker
- creates uploader
- starts uploader thread
- starts pause event listener
- starts V2 background compare service
- retries V3 spool on startup
- exposes `push`
- exposes `submit_block`
- exposes `stop`
- exposes `delete_data`

### V1

V1 capture:

- C# hook captures raw down/up
- C# queues raw event
- flusher thread sends raw event to embedded Python
- embedded Python `AgentCore.push`
- existing `KeystrokeProcessor` converts VK/scan to zones
- existing privacy filters/context provider apply
- existing encrypted `Store` buffers data
- existing uploader sends V1 data

V1 is not captured by a separate Python child hook.

V1 status/dump:

- exact C# EXE does not expose V1 status/dump
- use Python CLI:

```powershell
& .\.venv-win\Scripts\python.exe -m keysdetc.agent status
& .\.venv-win\Scripts\python.exe -m keysdetc.agent dump
```

### V2

V2 is scoring-time `LogManhattanModel`.

It is not live per-keystroke capture.

The exact process embedded Python starts `analysis.service.start`:

- if `v2_database_url` is configured, background compare runs
- otherwise environment `KEYSDETC_DATABASE_URL` is fallback
- reports go to `%LOCALAPPDATA%\KeySDetc\v2-reports`

Meaningful V2 results need enough V1 records and a database.

Manual CLI compare:

```powershell
& .\.venv-win\Scripts\keysdetc-analyze.exe compare --out build\comparisons
```

### V3

V3 collection moved from browser to C# keylogger.

Current fixed prompt:

```text
play music
```

Five repetitions per block.

C# state machine:

- `_studyArmed` must be true
- tray Arm block sets it true
- Ctrl+Shift+B sets it true
- `--study` sets it true
- `--feed` sets it true
- target sequence is P L A Y Space M U S I C
- wrong key resets current repetition
- repeated key down ignored
- foreground-window change resets current repetition
- key-up without matching down ignored
- completed row rejected if any hold/press interval is outside 0–120 seconds
- five completed rows create block JSON
- `_studyArmed` becomes false after one block

Block JSON:

```json
{
  "target": "play music",
  "idempotency_key": "<guid>",
  "rows": [
    [19 holds/press interval values]
  ],
  "clock_ticks_per_second": 10000000
}
```

Python `study.py summarize()`:

- exact Python port of `src\keysdetc\study\exercise.js` summarize
- returns 39 positions + 125 zones
- parity test compares C# block rows through Python summarize against
  exercise.js summarize

Python `study-submit`:

- reads block JSON
- reads idempotency key
- sends `Idempotency-Key`
- posts to `/block/0`
- determines next step
- posts `/block/{step}`

Browser `exercise.js` remains legacy/reference. Current collection path is C#
keylogger.

## Exact process start/stop/status

Start exact process with tray:

```powershell
cd C:\Users\SinhaWiz\Downloads\keysdetc-1\dist\KeySDetc
Start-Process .\keysdetc-keys.exe -ArgumentList "--supervisor"
```

Start exact process without tray:

```powershell
Start-Process .\keysdetc-keys.exe -ArgumentList "--supervisor","--no-tray"
```

Status:

```powershell
& .\keysdetc-keys.exe --status
```

Stop:

```powershell
& .\keysdetc-keys.exe --stop
```

Current exact stop behavior:

- `--stop` sets named stop event
- polls singleton mutex for up to 5 seconds
- exits 0 when mutex disappears
- exits 1 if process remains

Exact process normal stop:

- WM_APP_STOP posted to main thread
- main loop breaks
- unhook
- set quit
- flusher joins
- tray dispose
- hotkey unregister
- embedded Python stop
- Py_Finalize
- mutex released
- Main returns normally

## Tray behavior

Current exact tray items:

- Open log
- Status
- Arm block
- Pause / resume
- Delete my data
- Stop

Pause / resume:

- `_paused` toggles
- sets `Local\KeySDetcAgentPause`
- Python embedded pause event toggles V1 core pause
- text logger `OnKey` skipped while `_paused`
- V3 `OnStudyDown/OnStudyUp` still runs
- V1 raw events still sent to Python
- Python V1 processor pause is controlled by event

Important:

- Pause / resume does not stop V3 collection.
- Pause / resume does not stop all collection.
- No one-switch “all collection off” exists.
- Tray icon remains application icon; no green/grey color change.

Delete my data:

- exact tray calls `PythonRuntime.DeleteData`
- embedded `delete_data` calls existing Python `_delete_everything`
- existing delete path:
  - pauses V1
  - wipes V1 core/store
  - removes plaintext `keystrokes.log`
  - removes `study-block-*.json`
  - removes `v2-reports`
  - removes `study-spool`
  - sets paused meta
  - attempts server delete

## Install/autostart

Current `packaging\install.ps1`:

- stops old `keysdetc-agent`
- stops `keysdetc-keys`
- copies output folder
- sets HKCU Run `KeySDetc` to:

```text
"keysdetc-keys.exe" --supervisor
```

- removes old `KeySDetcKeys` Run value
- starts exact EXE with `--supervisor`

Current installer comment still says “Python agent child” but exact implementation
does not start a child. The comment is stale.

Current exact process no longer launches `keysdetc-agent.exe`.

## Portable Python runtime build

`packaging\build.ps1`:

- probes Python 3.11 only
- creates `.venv-win`
- installs agent/build/dev
- does not run PyInstaller
- creates `dist\KeySDetc`
- removes stale `keysdetc-agent.exe`
- removes stale `keysdetc-agentc.exe`
- removes stale `_internal`
- compiles C# exact EXE with PythonRuntime.cs
- copies portable Python runtime:
  - `python311.dll`
  - `python3.dll`
  - `vcruntime140.dll`
  - `vcruntime140_1.dll`
  - base `Lib`
  - base `DLLs`
  - venv site-packages
  - source `keysdetc`
- removes `Lib\test`
- removes base `Lib\site-packages`
- replaces with venv site-packages
- runs init smoke test
- signs only `keysdetc-keys.exe`

Current output no longer contains PyInstaller agent EXEs.

## Idempotency and spool

Each C# block JSON gets GUID idempotency key.

Study service:

- creates `idempotency` table
- stores `(ticket, step, key, response)`
- same key/same step returns stored response
- same key/different step returns 409
- same step/different key returns 409

This solves server duplicate block on retry.

C# spool:

- writes block JSON to `study-spool`
- initial submit on ThreadPool
- failure starts retry worker
- retry every 30 seconds
- same file retry serialized per path
- delete failure reports exception
- delete retry worker retries every 30 seconds
- on successful submit, file delete is attempted

Current test:

- exact C# feed test stops exact process
- writes temp config
- runs `--feed <file> --config <temp>`
- waits for C# embedded submit
- server count exact 1
- server test verifies same-key replay and different-key conflict

Current exact feed test behavior:

- isolated exact C# feed test passed after explicit config fix
- full agent suite passed
- server study tests passed
- full build passed
- C# compile passed

## Deterministic feed config

Current C# `--feed` supports:

```powershell
keysdetc-keys.exe --feed feed.txt --config config.yaml
```

`--config`:

- explicit config path
- avoids writing `dist\KeySDetc\agent.yaml`
- avoids running exact process config race
- used by exact C# feed test

Without `--config`:

- default `AppDomain.CurrentDomain.BaseDirectory\agent.yaml`

`PythonRuntime.Start(baseDir, configPath)`:

- explicit config path if provided
- default agent.yaml if null/empty

## Consent

`src\keysdetc\agent\consent_text.txt` now says:

- plaintext `keystrokes.log`
- actual typed text
- password fields included
- unencrypted
- retained until delete/remove
- no automatic rotation
- V3 fixed-prompt block JSON
- study-spool until submit
- actual tray items
- Stop not Exit
- tray icon does not change colour

`CONSENT_VERSION` bumped to `2027-01-v2`.

Current exact process start may prompt consent again because stored consent
version is older.

## Current limitations

### One process vs one hook

Exact process is one C# process with embedded Python.

No Python child process.

One C# hook owns:

- plaintext text logger
- V1 raw event capture
- V3 fixed-prompt collection

Current old `keysdetc-agent` process can still exist from previous architecture.
It has a separate Python hook. If it is running, exact C# hook and old agent
hook can compete.

### V2

V2 is scoring-time compare.

It is not live per-keystroke V2 capture.

Meaningful V2 requires enough V1 database records.

### Pause

Pause / resume:

- pauses V1 Python processor
- skips plaintext text logger
- does not stop V3 collection
- does not stop all collection

No one-switch all collection off exists.

### Tray

Tray icon:

- application icon
- no green/grey state
- no current paused visual except tray text/status

### Delete Data

Exact tray Delete my data calls existing Python delete path.

The exact tray has no confirmation dialog.

The existing Python delete path does server delete if uploader configured.

### V3

V3 fixed-prompt collection:

- only after Arm block/Ctrl+Shift+B/--study
- fixed prompt play music
- five repetitions
- no arbitrary free-text V3 block

General plaintext text logger records arbitrary text.

### Browser V3

Browser `exercise.html/exercise.js` remains legacy/reference.

Current collection path is C# keylogger.

`research/check_browser.py` remains browser parity test.

### Exact process status/dump

Exact C# EXE status:

- exact process running/not running
- plaintext log size/count

V1 status/dump:

- use Python CLI

### Install comment

`packaging\install.ps1` comment still says “Python agent child” and “child has no
tray”. Exact implementation does not start a child. The comment is stale.

### Current process state at last check

At the last process check:

- no `keysdetc-keys`
- no `keysdetc-agent`

Earlier current machine check showed old `keysdetc-agent` PID 16304.
The last check showed no old agent process.

## Commit history

Exact one-process commits:

- `c80c929` Replace C# child supervisor with embedded Python bridge
- `b6aceb8` Add in-process V1/V2/V3 Python runtime
- `a843081` Build portable Python 3.11 embedded runtime
- `e8f8dab` Fix embedded Python C API runtime calls
- `7486fd8` Fix exact-process stop fallback
- `9e8c257` Force exact-process stop after grace period
- `913ea48` Make --stop kill exact-process EXE by PID
- `fcfc20f` Report exact-process kill failures
- `6dc4551` Use taskkill for exact-process stop

P0-P3 granular commits:

- `c2724a8` C# lifecycle/V3 capture
- `3ebad76` embedded Python C API bridge
- `1560b47` portable Python init smoke test
- `f1466e0` embedded runtime lifecycle
- `21c3991` Python startup/config/delete-data
- `8dbdbe8` consent rewrite/version
- `8e58a6b` runtime pruning/PyInstaller removal
- `a1ae388` summarize ordering contract
- `603b5e7` parity/feed tests

Remaining fixes:

- `0c14925` embedded delete-data C API
- `61e4320` embedded delete-data export
- `6d59261` hook queue/spool/tray fixes
- `3742719` feed test retry duplicate handling

Idempotency:

- `3b5774b` C# feed wait/idempotent spool
- `e366edf` Python idempotency key pass-through
- `56b095b` study service idempotency
- `7ec599d` idempotency/feed tests

Explicit config:

- `b582db7` explicit feed config path

No commit contains a co-author/contributor trailer.

## Validation performed

Final validation after explicit-config fix:

- C# compile: exit 0
- full agent tests: `100 passed`
- server study tests: `4 passed`
- exact C# feed test: passed
- full build: `Done: dist\KeySDetc`
- exact start/status/stop lifecycle: passed
- exact process absent after stop
- exact C# feed test with temp config: passed
- worktree clean at `b582db7`

The exact C# feed test still has debug output when count0.

## How to test actual typing

Stop old agent:

```powershell
Get-Process keysdetc-agent -ErrorAction SilentlyContinue | Stop-Process -Force
```

Start exact:

```powershell
cd C:\Users\SinhaWiz\Downloads\keysdetc-1\dist\KeySDetc
Start-Process .\keysdetc-keys.exe -ArgumentList "--supervisor"
```

Type real text in Notepad.

Plaintext log:

```powershell
Get-Content "$env:LOCALAPPDATA\KeySDetc\keystrokes.log" -Tail 10
```

V1 status/dump:

```powershell
cd C:\Users\SinhaWiz\Downloads\keysdetc-1
& .\.venv-win\Scripts\python.exe -m keysdetc.agent status
& .\.venv-win\Scripts\python.exe -m keysdetc.agent dump
```

V3:

1. tray Arm block or Ctrl+Shift+B
2. type `play music` five times
3. check spool:

```powershell
Get-ChildItem "$env:LOCALAPPDATA\KeySDetc\study-spool"
```

4. if study config exists, block submits; otherwise spool remains

V2:

- requires enough V1 database records
- run compare CLI or background service if configured

## How to test synthetic feed

Create temp config:

```yaml
study_url: http://127.0.0.1:8765
study_token_file: C:/path/to/token.txt
data_dir: C:/Users/SinhaWiz/AppData/Local/KeySDetc
```

Run:

```powershell
& .\dist\KeySDetc\keysdetc-keys.exe --feed feed.txt --config config.yaml
```

Exact feed test:

```powershell
python -m pytest -q tests\agent\test_feed_study.py
```

## Answer to “is it done?”

The exact one-process C# + embedded Python architecture is implemented.

The exact one-exe background/on-off workflow is not fully done:

- Pause / resume does not stop V3 collection.
- No all-collection on/off switch.
- No green/grey tray icon.
- V3 fixed-prompt collection requires Arm block.
- V2 is scoring-time compare, not live V2 collection.
- exact process does not expose V1 status/dump.
- old `keysdetc-agent` can remain from previous architecture.
- exact process current machine state must be checked before start.

The exact process is mostly complete for:

- one C# process
- embedded Python
- one C# hook
- V1 raw event capture
- V3 fixed-prompt capture
- plaintext text logger
- tray Arm block/Pause/Stop/Delete
- V2 background compare when configured
- idempotent V3 submit

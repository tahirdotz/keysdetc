# KeySDetc repository handoff

Updated 2027-01-02 after synchronizing the Windows build and documentation.

## User decision and current architecture

The selected V3 implementation is the visible, consent-based plaintext keylogger.
The normal Windows application is one process:

- `keysdetc-keys.exe --supervisor` owns the low-level Windows keyboard hook, tray,
  V3 plaintext log, pause/delete controls and the message pump.
- The same process embeds CPython 3.11 through the C API. There is no Python child
  process and no PyInstaller agent in the current package.
- Embedded Python owns V1 processing/storage/upload and starts the optional V2
  background comparison service when a database URL is configured.
- V3 writes translated text plus the foreground process name to
  `%LOCALAPPDATA%\KeySDetc\keystrokes.log`. It is deliberately plaintext,
  includes password fields, has no automatic rotation, and is not uploaded by V1.

The browser exercise and fixed-prompt study remain compatibility/reference paths,
not the normal V3 collection path.

## Current controls

The native tray contains:

- Open log
- Status
- Pause / resume
- Delete my data
- Stop

Pause/resume is the all-collection switch for the normal app. It persists in the
embedded store, stops V1 persistence and native V3 text logging, resets legacy
fixed-prompt state, and is restored after restart. A named paused-state event also
lets `keysdetc-keys.exe --status` report the state from another process.

Delete asks for confirmation in the tray, pauses first, closes and clears the
native log buffer, deletes V1/V2/native V3 and legacy spool data, attempts the
configured server deletion, and leaves the app paused. The installer uninstall
asks the running supervisor to perform this delete path before removing the local
data directory. Existing user data was not deleted during the repository audit.

Consent is shown by the embedded runtime before normal capture begins. Events seen
while the consent dialog is open are discarded. Declining consent stops startup.

## Source responsibilities

- `native/keyslog/KeysLog.cs`: hook, native V3 log, tray, lifecycle, pause/delete
  IPC, and legacy fixed-prompt feed compatibility.
- `native/keyslog/PythonRuntime.cs`: embedded Python 3.11 loading and calls to
  `embedded.push`, `submit_block`, `stop`, `delete_data`, `is_paused` and
  `set_paused`.
- `src/keysdetc/agent/embedded.py`: embedded V1/V2 lifecycle, pause persistence,
  delete path, uploader, optional V2 service and legacy study submission.
- `src/keysdetc/analysis/service.py`: stoppable background V2 compare loop.
- `packaging/build.ps1`: builds `keysdetc-keys.exe` and copies `python-runtime`.
- `packaging/install.ps1`: installs one visible supervisor and HKCU autostart.
- `packaging/uninstall.ps1`: deletes through the running supervisor unless
  `-KeepData` is supplied, then stops/removes the local install.

## Build and run

From the repository root on Windows:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
Start-Process .\dist\KeySDetc\keysdetc-keys.exe -ArgumentList '--supervisor'
& .\dist\KeySDetc\keysdetc-keys.exe --status
& .\dist\KeySDetc\keysdetc-keys.exe --stop
```

The package contains the native executable, `python-runtime`, categories/config
templates, and install/uninstall scripts. `packaging/keysdetc-agent.spec` is kept
only as a legacy source-only PyInstaller reference and is not used by the build.

`--feed` and `--study` support the old fixed-prompt block protocol for deterministic
compatibility tests. A feed without study credentials writes a local legacy block
without opening the normal consent/keylogger path.

## Tests last run

- Full pytest suite: `199 passed, 1 warning`.
- Python compilation: passed.
- Native C# compile: passed.
- PowerShell parser checks for packaging/test scripts: passed.
- `packaging\build.ps1 -SkipTests`: passed.
- Rebuilt distribution targeted feed test: passed.
- Node typing-exercise tests: previously `2 passed`.

The generated `dist` output is ignored by git. A pre-existing local
`%LOCALAPPDATA%\KeySDetc\keystrokes.log` was inspected by status only and left
untouched.

## Remaining product work

The one-exe V1/V2/V3 collection workflow is implemented, but these are still open:

1. Run the manual installed-supervisor acceptance checklist on the target Windows
   machine: consent, harmless typing, pause/resume, restart persistence, delete,
   and approved-server retry.
2. Implement the real live per-user model/scoring integration; the server currently
   uses `NullScorer`.
3. Define and implement a common V1/V2/V3 evaluation report. V3 currently has a
   plaintext collection artifact but no V3 feature extractor, score or alert model,
   so its results cannot be compared with V1/V2 by raw EER alone.
4. Add the planned dashboard/live demo if that remains in scope.

The authoritative user-facing documentation is:

- `README.md`
- `docs/WINDOWS_TESTING.md`
- `docs/SETUP_GUIDE.md`
- `docs/METHODS_AND_RESEARCH.md`
- `deploy/study/README.md` and `research/README.md` for explicitly marked legacy
  fixed-prompt material.

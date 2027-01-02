# KeySDetc

App-agnostic keystroke-dynamics authentication, proof of concept.
A visible Windows tray supervisor runs three study paths for one consenting user:
privacy-preserving V1 zone timings, the V2 scoring comparison, and the explicitly disclosed
V3 plaintext keylogger.

## Run the tests and simulation on GitHub

Open **Code → Codespaces → Create codespace on main**. In its terminal, run

```bash
bash simulate.sh
```

The script installs dependencies in `.venv`, runs the Python and Node.js tests,
then simulates 70 typing bursts. It prints a summary and removes the temporary
buffer on exit. No Windows desktop, live server, Docker or credentials are needed.
To try a different sample, run `bash simulate.sh --bursts 100 --seed 42`.
For a local run, use Bash, Python 3.11+ and Node.js 20+.

### Restore the encrypted backup

The simulation above works without this backup. `deploy/keysdetc-backup.tar.gpg`
contains the deployment environment, TLS certificate and private key, laptop
configuration and certificate, and a synthetic SQLite buffer with its key.
The buffer contains 60 simulated chunks. No production database is included.

Keep the separate `.keysdetc-backup.key` file in a password manager or another
secure location. Git does not store it. To restore on a trusted machine with
GnuPG installed, place the key in the repository root and run these commands
from that directory in Bash. They create a new private directory and leave
the active deployment untouched.

```bash
(
  set -e
  umask 077
  mkdir restored-keysdetc
  gpg --batch --pinentry-mode loopback --no-symkey-cache \
    --passphrase-file .keysdetc-backup.key \
    --output restored-keysdetc/backup.tar --decrypt deploy/keysdetc-backup.tar.gpg
  tar -xf restored-keysdetc/backup.tar -C restored-keysdetc
  rm restored-keysdetc/backup.tar
)
```

The files under `restored-keysdetc/` are now unencrypted. Keep them private.
The deployment files are under `deploy/hr-server/` and the test buffer is
under `simulation/` inside the restore directory.

## Test V1, V2 and V3 on Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts\test-windows.ps1
```

This runs every automated test, a Windows-layer smoke test, a V1/V2 end-to-end run on synthetic
typists and legacy fixed-prompt compatibility checks, without reading your keyboard. The normal
V3 path is the visible C# keylogger in the supervisor; the browser exercise and fixed-prompt code
are retained only as legacy research references. See [docs/WINDOWS_TESTING.md](docs/WINDOWS_TESTING.md)
for setup, results and manual steps. [docs/METHODS_AND_RESEARCH.md](docs/METHODS_AND_RESEARCH.md)
explains every technique in plain language, with related papers, improvements, novelty, and
policy and security findings.

**Build status**

| Phase | What | State |
|---|---|---|
| 1 | Windows supervisor (hook, consent, tray, V1 capture, V3 keylogger, encrypted buffer, upload client) | implemented as one `keysdetc-keys.exe` process with embedded CPython; real tray/restart/delete acceptance test remains |
| 2 | Server (FastAPI + PostgreSQL, Alembic, OpenAPI, Docker) | done, tested on PostgreSQL 16 in Docker; scoring endpoints return "unknown" until phase 4 |
| 3 | Feature extraction + Manhattan baseline, [`FEATURES.md`](docs/FEATURES.md), golden file | done; run on pilot data, see below |
| 4 | Main model (per-user RF/LightGBM), attribution, ONNX + Java example | next; the server currently uses `NullScorer` |
| 5 | Common V1/V2/V3 evaluation report | next; V3 uses a different data regime and cannot be compared by raw EER alone |
| 6 | Dashboard + live demo mode | |

## Architecture (current Windows build)

The installed application is one C# process: `keysdetc-keys.exe`. It owns the Windows hook and
tray, writes the V3 plaintext keylogger, and loads the shipped `python-runtime` in-process through
the CPython C API. There is no Python child process and no PyInstaller agent in the current build.
The processing stages shown below are the embedded Python V1 path.

```
 WH_KEYBOARD_LL hook thread          worker thread                              uploader thread
 ──────────────────────────          ─────────────                              ───────────────
 perf_counter_ns()                   KeystrokeProcessor (pipeline.py)
 push 5 ints to queue  ───────────►   drop injected / shortcuts / pastes
 CallNextHookEx                       ask context: category, layout,
 (win/hook.py)                          password field?  (win/context.py)
                                      key -> zone (common/zones.py)
                                      segment into bursts (gap 1.5 s, >= 15 keys)
                                     Privatizer (privacy.py)
                                      burst -> digraph records, pool >= 64,
                                      shuffle
                                     Store (store.py)  AES-256-GCM, DPAPI key ──► POST /v1/ingest
                                                                                 (uploader.py, retry)
```

For V1, key identities exist only inside the queue and `KeystrokeProcessor`; the V1 buffer stores
only shuffled zones and timings. V3 is intentionally different: after consent, the native host
writes translated text and a foreground process name to the local plaintext log. V3 is not uploaded
by the V1 uploader.

## What is stored

One *chunk* = at least 64 shuffled digraph records from one category and layout:

```json
{"format": "bag", "burst_id": "…uuid…", "category": "office", "layout": "en",
 "started_at_ns": 1794412542000000000, "n_keys": 72,
 "events": [[zone_a, zone_b, dwell_a_ns, down_down_ns], …]}
```

Zones: `0 L_TOP 1 L_HOME 2 L_BOTTOM 3 R_TOP 4 R_HOME 5 R_BOTTOM 6 DIGIT_TOP 7 DIGIT_NUMPAD
8 SPACE 9 BACKSPACE_DELETE 10 ENTER 11 SHIFT_L 12 SHIFT_R 13 MODIFIER_OTHER 14 PUNCT_OTHER`

### Why not ordered `(t_down, t_up, zone)` rows as first specified

Zones alone do not hide text if typing order is kept. Measured on a 234k-word English list,
**73.5% of words have a unique zone pattern**; the test suite's dictionary attack recovers
39 of 41 words of a sample sentence from ordered zone data. The default `bag` format removes
the order: a 64-key chunk is consistent with more than 10^20 zone sequences, and the same
attack recovers nothing. Every feature in the spec is still computable from digraph records.

`event_format: ordered` in `agent.yaml` restores the original format, for synthetic data or a
side-by-side accuracy comparison only. Do not use it with real staff.

Reproduce the numbers: `keysdetc-agent zone-leak <wordlist.txt>`.

## V1 privacy boundary and V3 exception

| What | How |
|---|---|
| V1 key identities, text | zone mapping + shuffled digraph bag |
| V1 password-field timings | UI Automation `IsPassword` on the focused element, re-checked every 250 ms and after Tab/Enter; a hit discards the whole open burst; "cannot tell" also discards (`unknown_password_policy`) |
| Login/OTP pages, password managers, RDP | `sensitive_title_regex` and `excluded_processes` in `categories.yaml` |
| Shortcuts and pastes | any key while Ctrl/Alt/Win is held, and Shift+Insert; Ctrl/Alt/Win themselves are never recorded |
| Synthetic input | injected events are dropped (only counted, to detect Avro/Bijoy Bangla mode) |
| V1 window titles and process names | used in memory to pick a category, then discarded; V3 separately logs the foreground process name |

V3 deliberately records the actual translated keystrokes, including password fields, in the local
plaintext log. It is a separate, higher-risk study path and is disclosed in the consent window.
The log is local-only, has no automatic rotation, and is removed by **Delete my data** or uninstall.

## Develop and test (any OS)

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[server,dev]"
.venv/bin/pytest -q
node --test tests/typing-exercises.test.cjs
.venv/bin/keysdetc-agent --data-dir /tmp/ksd simulate   # synthetic typing through the real pipeline
.venv/bin/keysdetc-agent --data-dir /tmp/ksd dump       # decrypt and show what is stored
```

## Compare V1 and V2 without a Windows update

The [paired volunteer study](deploy/study/README.md) and its browser exercise are legacy research
references. They run 11 comparisons per fixed-prompt block, but they are not the normal V3 path.
The current V3 path is the local plaintext keylogger in the supervisor.

For the legacy fixed-prompt study comparing individual positions and zones, see the
[C# and Python experiment, results and manuscript review](research/README.md). It is not the
selected V3 keylogger path.

The optional analysis command reads the existing shuffled V1 zone timings. It does
not read the V3 plaintext log, collect individual keys, or change the Windows app. Use an authorized
study database with read-only access. With `KEYSDETC_DATABASE_URL` set, run once with

```sh
keysdetc-analyze compare --out comparisons
```

Add `--every-minutes 60` to repeat while the command runs. Ctrl+C stops it.
Each pass reads all eligible records. Choose a long interval for large studies.
The command skips unchanged results within a running session. It never starts
automatically.

Both models train separately on each person's earlier days and test on later
days. They use the same groups of 50, 100 and 200 timing records. Inactive
accounts, ordered recordings, marked takeovers and excluded samples are omitted.
V1 uses scaled Manhattan distance. V2 applies `log(1 + distance)` to each
individual feature's scaled distance before averaging. This limits the impact
of unusual timings. Whether it reduces errors needs testing.

Open `results.txt` in the new dated folder to compare error rates. Lower is
better. Each folder also contains `v1.db` and `v2.db` with group results only.
These files contain no individual scores or typing records. Keep them private.
The comparison measures error on this sample. It does not issue live alerts.

## Run on Windows (Python 3.11)

```powershell
py -3.11 -m venv .venv-win
.\.venv-win\Scripts\pip install -e ".[agent,dev]"
.\.venv-win\Scripts\pytest -q
.\.venv-win\Scripts\python -m keysdetc.agent diagnose   # stores nothing; verify hook, categories, password detection
Start-Process .\dist\KeySDetc\keysdetc-keys.exe -ArgumentList '--supervisor'
.\dist\KeySDetc\keysdetc-keys.exe --status
.\dist\KeySDetc\keysdetc-keys.exe --stop
```

Build the exe: `.\packaging\build.ps1 [-CertThumbprint <sha1>]` → `dist\KeySDetc\`
(`keysdetc-keys.exe`, `python-runtime\`, `install.ps1`, `uninstall.ps1`). The C# executable is
the tray, hook, V3 keylogger, and embedded-Python supervisor in one process.

Configuration: copy `agent.example.yaml` to `agent.yaml` beside the exe. With `server_url`
empty the agent runs local-only. Edit `categories.yaml` beside the exe to change app rules
(set the `cbs` title pattern to match your CBS). Data lives in `%LOCALAPPDATA%\KeySDetc`.

## Analysis (phase 3)

Offline, read-only, runs wherever it can reach the server database. Features are defined in
[`docs/FEATURES.md`](docs/FEATURES.md); the layout is frozen per `FEATURE_VERSION` and pinned by
`tests/analysis/golden_features.json`.

```bash
pip install -e ".[server,analysis]"
export KEYSDETC_DATABASE_URL=postgresql+psycopg://keysdetc:PASSWORD@127.0.0.1:5432/keysdetc
keysdetc-analyze --window 100 summary     # how much data, how many features are measurable
keysdetc-analyze --window 100 baseline    # scaled Manhattan EER, per person and pooled
keysdetc-analyze --window 200 --category ai_chat baseline
keysdetc-analyze snapshot phaseA-bag      # freeze this experiment for the paper
keysdetc-analyze golden tests/analysis/golden_features.json   # only after bumping FEATURE_VERSION
```

Windows never cross a person, category, layout or local day. Training uses each person's earliest
70% of days and testing the rest, so same-sitting similarity cannot leak into the result.

A **snapshot** freezes one experiment into a folder that outlives the database: the derived feature
vectors, the metrics with confidence intervals, and a manifest of what was collected with which code
version. See [`docs/RESEARCH_DATA.md`](docs/RESEARCH_DATA.md), which also lists what the paper needs
that no code can produce (consent records, participant facts, the takeover log, vendor quotes).

**Result on the pilot data as of 24 Nov 2026** (7 people, 71,285 keystrokes, English only):

| Window | Pooled EER | 95% CI | Genuine windows |
|---|---|---|---|
| 50 | 11.8% | 7.9–15.7% | 263 |
| 100 | 6.8% | 2.8–10.9% | 149 |
| 200 | 4.3% | 0.0–9.2% | 69 |

Two weeks earlier, with 5 people, the same code gave 26.1 / 20.8 / 14.8%. Nothing changed but the
amount of data. The N=50 row is the most trustworthy because it has the most windows; N=200 looks
best but its interval is still wide. Restricting to a single application category did not help
(19.6% vs 20.8% when tested at 5 people), so mixing categories is not the limiting factor.

## Server

One machine (your own PC is enough) runs the API and PostgreSQL in Docker. Everything collected
ends up here; laptops only buffer data until it is uploaded.

```bash
cp .env.example .env                                  # set the two secrets
keysdetc-server make-cert certs <this PC's IP>        # HTTPS; then uncomment the two TLS lines in .env
docker compose up -d --build
curl --cacert certs/cert.pem https://<this PC's IP>:8443/v1/health
```

Issue a one-time code for each laptop. It works once, for that person only, and expires after 7 days:

```bash
curl --cacert certs/cert.pem -H "X-API-Key: <admin key>" -H "Content-Type: application/json" \
     -d '{"employee_id": "P2"}' https://<ip>:8443/v1/enrollment-codes
```

Each intern's `agent.yaml` (ship it and `cert.pem` together inside the agent folder; see docs/SETUP_GUIDE.md):

```yaml
server_url: https://<this PC's IP>:8443
enrollment_code: <this person's one-time code>
tls_verify: cert.pem          # cert.pem sits in the same folder as agent.yaml
```

Is everything alive? `last_seen_at`, `last_data_at`, `keys_today` and keys per category for every user:

```bash
curl --cacert certs/cert.pem -H "X-API-Key: <admin key>" https://<ip>:8443/v1/users
```

| Endpoint | Caller | Purpose |
|---|---|---|
| `POST /v1/enrollment-codes` | admin | one-time code for one person and one laptop |
| `POST /v1/devices/register` | agent | one-time code → device token |
| `POST /v1/ingest` | agent | upload chunks (idempotent, gzip) |
| `DELETE /v1/users/me/data` | agent | "Delete my data" |
| `GET /v1/risk/{user_id}` | CBS | score, tier, attributed user |
| `POST /v1/score/{user_id}` | CBS/demo | score records without storing (409 until a model exists) |
| `GET /v1/alerts`, `POST /v1/alerts/{id}/respond` | dashboard | "Is this you?" yes/no |
| `GET/POST/PATCH /v1/users…`, `GET /v1/users/{user_id}/collection` | admin | users, liveness, per-day counts |
| `DELETE /v1/users/{user_id}/data[?purge=true]` | admin | delete a user's data |
| `GET /v1/audit`, `GET /v1/health` | admin / anyone | audit log, health |

`{user_id}` in paths is the employee ID. Agents authenticate with `Authorization: Bearer <device token>`,
everything else with `X-API-Key`. The contract is in [openapi.yaml](openapi.yaml) (generated; a test fails
if it is stale) and can be fed to OpenAPI Generator for a Spring Boot client. Interactive docs: `/docs`.

Tables (plain SQL types, Alembic migration `0001`): `users`, `devices`, `bursts`, `digraph_events`,
`keystroke_events` (only filled by `event_format: ordered`), `features`, `models`, `scores`,
`risk_state`, `alerts`, `audit_log`. Device tokens are stored as SHA-256 hashes only.

## Layout

```
src/keysdetc/common/zones.py      zone map, category list (shared with server)
src/keysdetc/common/features.py   digraph records -> 125-feature vector (frozen per version)
src/keysdetc/common/manhattan.py  scaled Manhattan baseline + equal error rate
src/keysdetc/agent/               pipeline, privacy, categories, store, uploader, core, main
src/keysdetc/agent/win/           hook, foreground/layout/UIA context, DPAPI   (Windows only)
src/keysdetc/agent/ui/            consent window, tray
src/keysdetc/sim/                 synthetic typist, privacy analysis
tests/agent/                      zones, pipeline, privacy, categories, store/uploader
src/keysdetc/server/              API, schema, migrations, CLI
tests/server/                     API tests incl. real agent -> live server
src/keysdetc/analysis/            dataset loading, CLI, golden-file builder  (offline only)
tests/analysis/                   features, golden file, Manhattan baseline
docs/FEATURES.md                  the feature contract
packaging/                        embedded-runtime build/sign, install, uninstall; legacy PyInstaller spec
Dockerfile, docker-compose.yml    server + PostgreSQL
openapi.yaml                      API contract for the Java side
```

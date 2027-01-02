# KeySDetc legacy controlled study

This service hosts the voluntary browser fixed-prompt exercise at the root of its own HTTPS origin. It is retained for historical study compatibility and is not the normal V3 path: current V3 is the explicitly disclosed plaintext keylogger in the Windows tray supervisor. The provided Linux user unit expects the study files under ~/keysdetc-study and reuses the existing Python 3.11 environment with FastAPI and Uvicorn, and the existing server certificate. It runs independently of the main ingest API. Run the packaging script from the repository to produce build/keysdetc-study.zip.

## Operator workflow

Use the study directory and a private file creation mask. On the designated host the default report store is ~/keysdetc-study/prompt-study.db. Use a separate study code per owner. Keep any mapping to identities outside this directory.

```sh
cd ~/keysdetc-study
umask 077
py="$HOME/keysdetc/venv/bin/python"
"$py" -m keysdetc.study invite P001 train
```

Each invite command prints the path with a private fragment. Append it directly to the study origin without adding another slash. Share privately only with the assigned volunteer. Do not use the production API key, a participant password or a real login. Use an IT-trusted certificate on the client. The server can process one active session per owner. Links expire after 24 hours. Reopen the original link to resume. If a reference session expires, a fresh link for the same phase collects only missing blocks.

1. **train** collects ten owner blocks. Keep the existing workstation agent paused during the exercise.
2. **calibrate** collects ten additional owner blocks on a later day. The ninth ordered score is the cutoff for each model. This is an exploratory operating point, not a validated false alarm rate.
3. **genuine** collects four unseen blocks from the owner.
4. **impostor** collects four blocks from a consenting colleague using the same owner code and workstation. Give this link to the colleague. A researcher should supervise the handover and record the assigned anonymous pair and date separately. Repeat with a new ticket per session.

Use the same command with each phase name after the prior phase finishes. The participant starts each five-repetition block explicitly. Leaving the exercise cancels an unfinished block. The server never trains on test blocks. It automatically computes all 11 decisions per completed test block. Scores stay hidden from the typist. No system-level client installation is needed.

## Reports and withdrawal

```sh
"$py" -m keysdetc.study report > trials.csv
"$py" -m keysdetc.study summary > summary.csv
```

The first CSV contains one row per model and submitted test block. Join on subject, session and block. The second reports pooled false accepts, false rejects, half total error and abstentions. Blank cells indicate insufficient evidence. Block errors include submitted blocks of unfinished sessions. Session detection and median first flag use only four-block impostor sessions, with the median restricted to those detected. A session with no submissions contributes no rows. Do not count a missing decision as a pass. Disclose coverage and compare matched trials before drawing conclusions.

The database retains reference summaries, ticket hashes and test scores. Keep it and exports private. Agree on a retention period and consent before collecting data. On withdrawal use the withdraw subcommand with the study code to remove that owner's study rows and invalidate links. Handle exported copies and backups separately. The service has no knowledge of real typist names.

## Operations

The service unit is specific to the assigned host. Ensure the user manager is running before starting sessions. A user manager without lingering may stop at logout. IT can supervise the unit under an approved service account for longer studies. Check with systemctl --user status keysdetc-study and stop with systemctl --user stop keysdetc-study. This does not affect the production API. Do not reuse a study database for a changed prompt, feature layout or scoring rule.

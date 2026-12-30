"""Freeze one experiment into a folder that outlives the database.

Why this exists: the consent given to participants says their raw typing data is
deleted when the pilot ends. The paper is written months later. Without a
snapshot taken while the data is live, the results could never be checked,
re-run, or compared against a second experiment.

A snapshot holds three layers, deliberately separated so the private one can be
destroyed on its own:

  windows.csv.gz   derived feature vectors. Enough to re-run every analysis
                   without the database. Personal data: participant codes only.
  metrics.json     the computed results. No personal data.
  manifest.json    what was collected, by whom, when, with which code version.
                   No personal data.

The raw database dump is written by ./keysdetc.sh snapshot, beside this, and is
the first thing to delete when the pilot ends.
"""
from __future__ import annotations

import csv
import gzip
import json
import platform
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from .. import __version__ as pkg_version
from ..common.features import FEATURE_VERSION, N_FEATURES, feature_names
from ..server.models import Burst, User
from .dataset import Window, load_windows
from .evaluate import evaluate, evaluate_takeovers
from .takeover import listing

WINDOW_SIZES = (50, 100, 200)


def _git_commit() -> Optional[str]:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                             text=True, timeout=5, cwd=Path(__file__).resolve().parent)
        return out.stdout.strip() or None if out.returncode == 0 else None
    except Exception:
        return None


def collection_facts(database_url: str) -> dict:
    """What was collected, read straight from the bursts table.

    Reported rather than assumed: the recording format is a per-burst column, so
    a snapshot taken during a format change will show the mixture honestly.
    """
    engine = create_engine(database_url)
    with Session(engine) as s:
        rows = s.execute(
            select(User.employee_id, Burst.format, Burst.category, Burst.layout,
                   func.sum(Burst.n_keys), func.count(), func.min(Burst.started_at_ns),
                   func.max(Burst.started_at_ns))
            .join(User, User.id == Burst.user_id)
            .group_by(User.employee_id, Burst.format, Burst.category, Burst.layout)
        ).all()
        n_excluded = s.scalar(select(func.count()).select_from(Burst)
                              .where(Burst.exclude_from_training.is_(True))) or 0

    fmt = Counter()
    cat = Counter()
    lay = Counter()
    per_user: dict[str, int] = Counter()
    first = last = None
    total = 0
    for emp, f, c, l, keys, n_bursts, t0, t1 in rows:
        keys = int(keys or 0)
        fmt[f] += keys
        cat[c] += keys
        lay[l] += keys
        per_user[emp] += keys
        total += keys
        first = t0 if first is None else min(first, t0)
        last = t1 if last is None else max(last, t1)
    return {
        "people": len(per_user),
        "total_keystrokes": total,
        "keystrokes_by_person": dict(sorted(per_user.items())),
        "keystrokes_by_recording_format": dict(fmt),
        "keystrokes_by_category": dict(cat.most_common()),
        "keystrokes_by_layout": dict(lay.most_common()),
        "bursts_excluded_from_training": n_excluded,
        "first_keystroke_ns": first,
        "last_keystroke_ns": last,
    }


def write_windows_csv(path: Path, windows_by_size: dict[int, Sequence[Window]]) -> int:
    """One row per window, for every window size, with the full feature vector."""
    names = feature_names()
    n = 0
    with gzip.open(path, "wt", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["window_n", "person", "day", "category", "layout",
                    "started_at_ns", "n_records",
                    "takeover_id", "real_typist"] + names)
        for size in sorted(windows_by_size):
            for win in windows_by_size[size]:
                # "" rather than nan: readable by every spreadsheet and by pandas
                vec = ["" if v != v else repr(v) for v in win.vector]
                w.writerow([size, win.user, win.day, win.category, win.layout,
                            win.started_at_ns, win.n_records,
                            win.takeover_id if win.takeover_id is not None else "",
                            win.real_typist or ""] + vec)
                n += 1
    return n


README = """\
KeySDetc experiment snapshot
============================
Snapshot name : {name}
Taken         : {when}
Feature ver.  : {fv} ({nf} features per window)

FILES
  manifest.json    What was collected and with which code version. No personal data.
  metrics.json     The results: EER per person and pooled, at 3 window sizes.
                   No personal data.
  windows.csv.gz   One row per window of typing, with its {nf} feature numbers.
                   Enough to re-run every analysis WITHOUT the database.
                   Contains participant CODES (P1 ...), never names.
  database.sql.gz  Full raw backup, if ./keysdetc.sh snapshot made it.
                   *** This is the private one. Delete it first at the end of
                   the pilot, as the consent form promises. ***

TO RE-RUN THE ANALYSIS LATER
  windows.csv.gz is self-contained. Load it with pandas:
      import pandas as pd
      df = pd.read_csv("windows.csv.gz")
      df = df[df.window_n == 200]

FOR THE PAPER
  Quote numbers from metrics.json, not from a screen. Every EER there carries
  its 95% confidence interval, and "trustworthy": false marks any person whose
  exam was too short to believe.
"""


def snapshot(database_url: str, out_dir: Path, name: str, *,
             tz_offset_hours: float = 6.0) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    when = datetime.now(timezone.utc).isoformat(timespec="seconds")

    windows_by_size: dict[int, list[Window]] = {}
    metrics: dict = {"by_window_size": {}}
    for size in WINDOW_SIZES:
        ws = load_windows(database_url, size, tz_offset_hours=tz_offset_hours)
        # Takeover windows are excluded from the ordinary set by design. They are
        # loaded separately and added to the CSV, so a snapshot taken after an
        # impostor test still contains that test.
        tk = load_windows(database_url, size, tz_offset_hours=tz_offset_hours,
                          takeovers_only=True)
        windows_by_size[size] = ws + tk
        res, models = evaluate(ws, with_models=True)
        entry = {"n_windows": len(ws), "n_takeover_windows": len(tk), **res}
        if tk and res.get("pooled") and res["pooled"]["threshold"] is not None:
            entry["takeovers"] = evaluate_takeovers(
                tk, models, res["pooled"]["threshold"], window_n=size)
        metrics["by_window_size"][str(size)] = entry

    metrics["takeover_sessions"] = listing(database_url, tz_offset_hours)
    n_rows = write_windows_csv(out_dir / "windows.csv.gz", windows_by_size)

    manifest = {
        "snapshot_name": name,
        "created_at_utc": when,
        "feature_version": FEATURE_VERSION,
        "n_features": N_FEATURES,
        "window_sizes": list(WINDOW_SIZES),
        "tz_offset_hours": tz_offset_hours,
        "package_version": pkg_version,
        "git_commit": _git_commit(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "collection": collection_facts(database_url),
        "windows_written": n_rows,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    metrics["snapshot_name"] = name
    metrics["created_at_utc"] = when
    metrics["feature_version"] = FEATURE_VERSION
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    (out_dir / "README.txt").write_text(
        README.format(name=name, when=when, fv=FEATURE_VERSION, nf=N_FEATURES))
    return {"manifest": manifest, "metrics": metrics}

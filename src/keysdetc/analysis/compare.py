"""Compare independent scoring methods on a single read of shuffled V1 data.

Results are study-wide only. No employee IDs, individual decisions, feature
vectors or model parameters go into the report databases.
"""
from __future__ import annotations

import math
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Sequence
from uuid import uuid4

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url

from ..common.features import FEATURE_VERSION, N_CONDITIONAL
from ..common.manhattan import MIN_SCORED_CONDITIONAL, ManhattanModel
from .dataset import load_window_sets
from .evaluate import evaluate
from .export import WINDOW_SIZES


class LogManhattanModel(ManhattanModel):
    """V2 trains its own profile with the same evidence rules as V1.

    Dampen each scaled deviation before averaging, so a single unusual
    measurement has less influence. This is an experiment, not a calibrated
    probability. Applying the log AFTER averaging would leave EER unchanged.
    """

    def score(self, vector: Sequence[float]) -> float | None:
        total = 0.0
        count = conditional = 0
        for i, usable in enumerate(self.usable):
            if usable and not math.isnan(vector[i]):
                distance = abs(vector[i] - self.mean[i]) / self.mad[i]
                total += math.log1p(distance)
                count += 1
                conditional += i < N_CONDITIONAL
        return total / count if conditional >= MIN_SCORED_CONDITIONAL else None


def read_only_engine(database_url: str) -> Engine:
    """Open an existing source. Never run migrations or create a missing DB."""
    url = make_url(database_url)
    if url.get_backend_name() == "postgresql":
        return create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})
    if url.get_backend_name() == "sqlite" and url.database:
        path = Path(url.database).resolve(strict=True)
        return create_engine("sqlite://", creator=lambda: sqlite3.connect(
            path.as_uri() + "?mode=ro", uri=True))
    raise ValueError("Use PostgreSQL or an existing SQLite file for the comparison.")


def compare(database_url: str, *, tz_offset_hours: float = 6.0,
            categories: Sequence[str] | None = None) -> dict[str, list[dict]]:
    engine = read_only_engine(database_url)
    try:
        sets = load_window_sets(engine, WINDOW_SIZES, tz_offset_hours=tz_offset_hours,
                                categories=categories, study_bags_only=True)
    finally:
        engine.dispose()

    reports = {}
    for version, model in (("v1", ManhattanModel), ("v2", LogManhattanModel)):
        rows = []
        for size, samples in sets.items():
            result = evaluate(samples, model_type=model)
            pooled = result["pooled"] or {}
            rows.append({
                "method": model.__name__,
                "features": FEATURE_VERSION,
                "window_size": size,
                "windows": len(samples),
                "people": result["n_people_evaluated"],
                "skipped": len(result["skipped"]),
                "owner_tests": pooled.get("genuine_windows", 0),
                "other_tests": pooled.get("impostor_windows", 0),
                "eer": pooled.get("eer"),
                "threshold": pooled.get("threshold"),
            })
        reports[version] = rows
    return reports


def summary(reports: dict[str, list[dict]]) -> str:
    def percent(rate):
        return "n/a" if rate is None else f"{100 * rate:.2f}%"

    lines = ["Typing comparison using shuffled zone timings",
             "Lower equal error rate (EER) is better. n/a means too little data.",
             "Records   People   Owner tests   Other tests     V1 EER     V2 EER"]
    for a, b in zip(reports["v1"], reports["v2"], strict=True):
        if any(a[k] != b[k] for k in ("window_size", "people", "owner_tests", "other_tests")):
            raise ValueError("The models covered different tests. Cannot compare them.")
        lines.append(f"{a['window_size']:7}   {a['people']:6}   {a['owner_tests']:11}   "
                     f"{a['other_tests']:11}   {percent(a['eer']):>8}   {percent(b['eer']):>8}")
    lines.append("Small groups can give unstable results. These are study results only.")
    return "\n".join(lines)


def save_reports(out: Path, reports: dict[str, list[dict]]) -> Path:
    """Publish both files together in a fresh private directory per run."""
    report = summary(reports)
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = out / f"{stamp}-{uuid4().hex}"
    with TemporaryDirectory(dir=out, prefix=".pending-") as staging:
        folder = Path(staging)
        for version in ("v1", "v2"):
            with closing(sqlite3.connect(folder / f"{version}.db")) as db, db:
                db.execute("""CREATE TABLE results (
                    method TEXT, features TEXT, window_size INTEGER PRIMARY KEY,
                    windows INTEGER, people INTEGER, skipped INTEGER, owner_tests INTEGER,
                    other_tests INTEGER, eer REAL, threshold REAL)""")
                db.executemany("""INSERT INTO results VALUES
                    (:method, :features, :window_size, :windows, :people, :skipped,
                     :owner_tests, :other_tests, :eer, :threshold)""", reports[version])
        (folder / "results.txt").write_text(report + "\n", encoding="utf-8")
        folder.rename(dest)
    return dest


def run(args) -> int:
    previous = None
    while True:
        results = compare(args.database_url, tz_offset_hours=args.tz_offset,
                          categories=args.category or None)
        if results != previous:
            dest = save_reports(Path(args.out), results)
            print(summary(results), f"Saved in {dest}", sep="\n", flush=True)
            previous = results
        if args.every_minutes is None:
            return 0
        time.sleep(args.every_minutes * 60)

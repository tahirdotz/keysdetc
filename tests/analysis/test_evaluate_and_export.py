"""Evaluation and the experiment snapshot.

The snapshot is what the paper is eventually written from, so these tests care
less about the exact numbers and more about two properties: that a snapshot is
self-contained, and that it never quietly overstates confidence.
"""
import csv
import gzip
import json
import random

import pytest

from keysdetc.analysis.dataset import Window
from keysdetc.analysis.evaluate import confidence_interval, evaluate
from keysdetc.common.features import N_FEATURES, extract, feature_names

MS = 1_000_000


def windows_for(user, days, per_day, dwell_mu, flight_mu, seed):
    """Synthetic windows for one person with a characteristic rhythm."""
    rng = random.Random(seed)
    out = []
    for d in range(days):
        for k in range(per_day):
            records = []
            for _ in range(120):
                a, b = rng.randrange(7), rng.randrange(7)
                records.append([a, b,
                                int(max(10, rng.gauss(dwell_mu, 12)) * MS),
                                int(max(20, rng.gauss(flight_mu, 30)) * MS)])
            out.append(Window(user=user, day=f"2026-11-{10 + d:02d}", category="office",
                              layout="en", started_at_ns=d * 10**9 + k, n_records=120,
                              vector=extract(records)))
    return out


# ------------------------------------------------------------------ evaluate
def test_two_different_typists_are_separated():
    ws = (windows_for("P1", 5, 6, 95, 170, seed=1)
          + windows_for("P2", 5, 6, 62, 105, seed=2))
    r = evaluate(ws)
    assert r["usable"] and r["n_people_evaluated"] == 2
    assert r["pooled"]["eer"] == 0.0, "clearly different typists must separate perfectly"
    assert r["pooled"]["impostor_pairs"] == 2


def test_result_says_who_was_skipped_and_why():
    ws = (windows_for("P1", 5, 6, 95, 170, seed=1)
          + windows_for("P2", 5, 6, 62, 105, seed=2)
          + windows_for("P3", 1, 30, 80, 140, seed=3))      # one day only
    r = evaluate(ws)
    assert "P3" in r["skipped"] and "day" in r["skipped"]["P3"]
    assert set(r["per_user"]) == {"P1", "P2"}
    assert r["n_people_total"] == 3 and r["n_people_evaluated"] == 2


def test_a_short_exam_is_marked_untrustworthy():
    """A person with a handful of test windows gets a number, but it is labelled."""
    # P1: 6 days x 6 -> 4 training days (24 windows), 2 test days (12 windows).
    # P2: 4 days x 4 -> 3 training days (12 windows), 1 test day (only 4 windows).
    ws = (windows_for("P1", 6, 6, 95, 170, seed=1)
          + windows_for("P2", 4, 4, 62, 105, seed=2))
    r = evaluate(ws)
    assert r["per_user"]["P2"]["test_windows_scored"] < 10
    assert r["per_user"]["P2"]["trustworthy"] is False
    assert r["per_user"]["P1"]["trustworthy"] is True


def test_training_and_test_days_never_overlap():
    ws = windows_for("P1", 6, 4, 95, 170, seed=1) + windows_for("P2", 6, 4, 62, 105, seed=2)
    r = evaluate(ws)
    for u in r["per_user"].values():
        assert set(u["train_days"]).isdisjoint(u["test_days"])
        assert max(u["train_days"]) < min(u["test_days"]), "training must come first in time"


def test_one_person_alone_cannot_be_evaluated():
    r = evaluate(windows_for("P1", 5, 6, 95, 170, seed=1))
    assert r["usable"] is False and r["pooled"] is None


def test_everything_is_json_serialisable():
    ws = windows_for("P1", 5, 6, 95, 170, seed=1) + windows_for("P2", 5, 6, 62, 105, seed=2)
    json.dumps(evaluate(ws))        # NaN would survive json.dumps; None is what we want
    assert "NaN" not in json.dumps(evaluate(ws))


# --------------------------------------------------------- confidence interval
def test_confidence_interval_narrows_with_more_data():
    wide = confidence_interval(0.138, 29)
    narrow = confidence_interval(0.138, 1000)
    assert wide["high"] - wide["low"] > narrow["high"] - narrow["low"]
    # the real pilot number: 29 windows cannot distinguish "good" from "useless"
    assert wide["low"] < 0.05 and wide["high"] > 0.25
    assert confidence_interval(0.0, 0) is None


def test_confidence_interval_stays_inside_zero_and_one():
    ci = confidence_interval(0.02, 10)
    assert ci["low"] == 0.0 and ci["high"] <= 1.0


# ------------------------------------------------------------------- snapshot
DAYS = 6
RECORDS_PER_DAY = 1200


@pytest.fixture
def db_url(tmp_path):
    """A small database holding two people with distinguishable typing."""
    import uuid

    from keysdetc.server.db import make_engine, upgrade
    from keysdetc.server.models import Burst, Device, DigraphEvent, User
    from sqlalchemy.orm import Session

    url = f"sqlite:///{tmp_path / 'snap.db'}"
    upgrade(url)
    engine = make_engine(url)
    day_ns = 86_400 * 10**9
    people = [("P1", 95, 170), ("P2", 62, 105)]
    with Session(engine) as s:
        # rows must land in foreign-key order: users, then devices, then bursts,
        # then the events that point at them
        for uid, (emp, _d, _f) in enumerate(people, start=1):
            s.add(User(id=uid, employee_id=emp, display_name=emp))
        s.flush()
        for uid, _ in enumerate(people, start=1):
            s.add(Device(id=uid, user_id=uid, hostname=f"pc{uid}",
                         token_hash=f"hash{uid}", agent_version="0.1.0"))
        s.flush()
        # 6 days x 1200 records: enough to train and test at all three window
        # sizes (at N=200 that is 6 windows a day, 24 train and 12 test)
        for uid, (emp, dwell, flight) in enumerate(people, start=1):
            rng = random.Random(uid)
            for day in range(DAYS):
                bid = str(uuid.uuid4())
                s.add(Burst(burst_id=bid, user_id=uid, device_id=uid, session_id="s",
                            category="office", layout="en", format="bag",
                            started_at_ns=(20_000 + day) * day_ns,
                            n_keys=RECORDS_PER_DAY + 1, n_records=RECORDS_PER_DAY))
                s.flush()
                for _ in range(RECORDS_PER_DAY):
                    s.add(DigraphEvent(
                        user_id=uid, device_id=uid, session_id="s", burst_id=bid,
                        zone_a=rng.randrange(7), zone_b=rng.randrange(7),
                        dwell_a_ns=int(max(10, rng.gauss(dwell, 12)) * MS),
                        dd_ns=int(max(20, rng.gauss(flight, 30)) * MS),
                        category="office", layout="en"))
        s.commit()
    return url


def test_snapshot_writes_everything_the_paper_needs(db_url, tmp_path):
    from keysdetc.analysis.export import snapshot

    out = tmp_path / "phaseA"
    res = snapshot(db_url, out, "phaseA-bag")

    for f in ("manifest.json", "metrics.json", "windows.csv.gz", "README.txt"):
        assert (out / f).exists(), f"{f} missing from the snapshot"

    m = json.loads((out / "manifest.json").read_text())
    assert m["snapshot_name"] == "phaseA-bag"
    assert m["collection"]["people"] == 2
    assert m["collection"]["keystrokes_by_recording_format"] == {
        "bag": 2 * DAYS * (RECORDS_PER_DAY + 1)}
    assert m["n_features"] == N_FEATURES
    assert m["window_sizes"] == [50, 100, 200]

    metrics = json.loads((out / "metrics.json").read_text())
    assert set(metrics["by_window_size"]) == {"50", "100", "200"}
    pooled = metrics["by_window_size"]["200"]["pooled"]
    assert pooled["eer"] is not None and pooled["confidence_95"]["n"] > 0
    assert res["metrics"] == metrics


def test_snapshot_csv_is_self_contained(db_url, tmp_path):
    """The CSV must allow re-running the analysis without the database."""
    from keysdetc.analysis.export import snapshot

    out = tmp_path / "phaseA"
    snapshot(db_url, out, "phaseA-bag")
    with gzip.open(out / "windows.csv.gz", "rt") as fh:
        rows = list(csv.DictReader(fh))

    assert rows, "no windows written"
    names = feature_names()
    assert all(n in rows[0] for n in names), "feature columns missing"
    assert {r["person"] for r in rows} == {"P1", "P2"}
    assert {r["window_n"] for r in rows} == {"50", "100", "200"}

    # values must parse back as numbers, with "" for not-measured
    r0 = rows[0]
    for n in names:
        v = r0[n]
        if v != "":
            float(v)

    # the row count must match what the manifest claims
    m = json.loads((out / "manifest.json").read_text())
    assert m["windows_written"] == len(rows)


def test_snapshot_refuses_to_overwrite(db_url, tmp_path):
    """A second run must not silently destroy the first experiment's record."""
    from keysdetc.analysis.cli import main

    args = ["--database-url", db_url, "snapshot", "phaseA", "--out", str(tmp_path)]
    assert main(args) == 0
    assert main(args) == 2, "overwriting an existing snapshot must be refused"


def test_comparison_is_read_only_and_keeps_models_separate(db_url, tmp_path):
    import sqlite3
    from contextlib import closing

    from sqlalchemy.exc import OperationalError

    from keysdetc.analysis.cli import main
    from keysdetc.analysis.compare import read_only_engine
    from keysdetc.analysis.dataset import load_windows

    source = tmp_path / "snap.db"
    before = source.read_bytes()
    engine = read_only_engine(db_url)
    with engine.begin() as connection:
        with pytest.raises(OperationalError, match="readonly"):
            connection.exec_driver_sql("CREATE TABLE should_fail (id INTEGER)")
    engine.dispose()

    folder = tmp_path / "reports"
    args = ["--database-url", db_url, "compare", "--out", str(folder)]
    assert main(args) == 0
    first, = folder.iterdir()
    assert {f.name for f in first.iterdir()} == {"v1.db", "v2.db", "results.txt"}
    expected = evaluate(load_windows(db_url, 200))["pooled"]
    cutoffs = []
    for version, method in (("v1", "ManhattanModel"), ("v2", "LogManhattanModel")):
        with closing(sqlite3.connect(first / f"{version}.db")) as db:
            db.row_factory = sqlite3.Row
            rows = list(db.execute("SELECT * FROM results ORDER BY window_size"))
            assert [r["window_size"] for r in rows] == [50, 100, 200]
            assert all(r["method"] == method and r["people"] == 2 for r in rows)
            assert rows[-1]["owner_tests"] == expected["genuine_windows"]
            assert rows[-1]["other_tests"] == expected["impostor_windows"]
            assert rows[-1]["eer"] == 0
            cutoffs.append(rows[-1]["threshold"])
            assert not ({"user", "employee_id", "vector"} & set(rows[-1].keys()))
    assert cutoffs[0] == expected["threshold"]
    assert cutoffs[1] != cutoffs[0]
    assert main(args) == 0
    assert first.is_dir() and len(list(folder.iterdir())) == 2
    assert source.read_bytes() == before


def test_comparison_filters_and_handles_insufficient_data(db_url):
    from sqlalchemy import create_engine, update
    from keysdetc.analysis.compare import compare, summary
    from keysdetc.server.models import Burst, User

    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(update(User).where(User.id == 2).values(active=False))
        day = 86_400 * 10**9
        conn.execute(update(Burst).where(Burst.started_at_ns == 20_000 * day)
                     .values(format="ordered"))
        conn.execute(update(Burst).where(Burst.started_at_ns == 20_001 * day)
                     .values(exclude_from_training=True))
    engine.dispose()
    reports = compare(db_url)
    for report in reports.values():
        assert report[-1]["windows"] == (DAYS - 2) * RECORDS_PER_DAY // 200
        assert report[-1]["people"] == 1
        assert report[-1]["eer"] is None
    assert "n/a" in summary(reports).splitlines()[3]


def test_missing_input_cannot_create_a_database(tmp_path):
    from keysdetc.analysis.cli import main

    url = f"sqlite:///{tmp_path / 'missing.db'}"
    assert main(["--database-url", url, "compare", "--out", str(tmp_path)]) == 1
    assert not list(tmp_path.iterdir())


def test_periodic_comparison_skips_identical_reports(monkeypatch, tmp_path):
    from keysdetc.analysis import compare
    from keysdetc.analysis.cli import main

    reports = iter([{"v1": [], "v2": []}, {"v1": [], "v2": []}])
    monkeypatch.setattr(compare, "compare", lambda *a, **kw: next(reports))
    delays = []

    def wait(seconds):
        delays.append(seconds)
        if len(delays) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(compare.time, "sleep", wait)
    assert main(["--database-url", "unused", "compare", "--every-minutes", "60",
                 "--out", str(tmp_path)]) == 130
    assert delays == [3600, 3600]
    assert len(list(tmp_path.iterdir())) == 1

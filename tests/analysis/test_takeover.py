"""Recording an impostor test.

The property that matters most: typing produced by somebody else must never
reach the owner's training set. A silent failure here would corrupt a model and
waste a session that cannot be repeated.
"""
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from keysdetc.analysis.dataset import load_windows
from keysdetc.analysis.takeover import listing, parse_local, record, undo
from keysdetc.server.db import make_engine, upgrade
from keysdetc.server.models import AuditLog, Burst, DigraphEvent, Device, TakeoverSession, User

MS = 1_000_000
DHAKA = 6.0
DAYS = ("2026-12-10", "2026-12-11", "2026-12-12")


@pytest.fixture
def db(tmp_path):
    """Two people, each with typing on three days, one burst per hour."""
    url = f"sqlite:///{tmp_path / 'tk.db'}"
    upgrade(url)
    engine = make_engine(url)
    with Session(engine) as s:
        for uid, emp in ((1, "P1"), (2, "P4")):
            s.add(User(id=uid, employee_id=emp, display_name=emp))
        s.flush()
        for uid in (1, 2):
            s.add(Device(id=uid, user_id=uid, hostname=f"pc{uid}",
                         token_hash=f"h{uid}", agent_version="0.1.0"))
        s.flush()
        for uid in (1, 2):
            for day in DAYS:
                for hour in range(9, 18):
                    # built through parse_local so the fixture and the code under
                    # test can never disagree about what "14:00 in Dhaka" means
                    start = parse_local(f"{day} {hour:02d}:00", DHAKA)
                    bid = str(uuid.uuid4())
                    s.add(Burst(burst_id=bid, user_id=uid, device_id=uid, session_id="s",
                                category="office", layout="en", format="bag",
                                started_at_ns=start, n_keys=101, n_records=100))
                    s.flush()
                    for i in range(100):
                        s.add(DigraphEvent(user_id=uid, device_id=uid, session_id="s",
                                           burst_id=bid, zone_a=i % 7, zone_b=(i + 1) % 7,
                                           dwell_a_ns=90 * MS, dd_ns=150 * MS,
                                           category="office", layout="en"))
        s.commit()
    return url


def bursts_marked(url):
    with Session(make_engine(url)) as s:
        return list(s.scalars(select(Burst).where(Burst.takeover_session_id.isnot(None))))


# ------------------------------------------------------------------ time input
def test_local_time_is_read_as_dhaka_not_utc():
    ns = parse_local("2026-12-10 14:30", DHAKA)
    # 14:30 in Dhaka is 08:30 UTC
    import datetime as dt
    assert dt.datetime.fromtimestamp(ns / 1e9, dt.timezone.utc).strftime("%H:%M") == "08:30"
    assert parse_local("2026-12-10 14:30:00", DHAKA) == ns
    assert parse_local("2026-12-10T14:30", DHAKA) == ns


def test_unreadable_time_is_refused():
    with pytest.raises(ValueError, match="cannot read the time"):
        parse_local("10/12/2026 2.30pm", DHAKA)


# -------------------------------------------------------------------- recording
def test_recording_marks_only_the_bursts_inside_the_window(db):
    r = record(db, "P1", "P4", "2026-12-10 14:00", "2026-12-10 16:00", tz_offset_hours=DHAKA)
    assert r.bursts_marked == 2 and r.keys_marked == 202      # the 14:00 and 15:00 bursts
    marked = bursts_marked(db)
    assert len(marked) == 2
    assert all(b.user_id == 1 for b in marked), "only the owner's typing may be marked"


def test_marked_typing_is_excluded_from_training(db):
    record(db, "P1", "P4", "2026-12-10 14:00", "2026-12-10 16:00", tz_offset_hours=DHAKA)
    assert all(b.exclude_from_training for b in bursts_marked(db))
    # and the loader, which trains the models, no longer sees it
    before = len(load_windows(db, 100, tz_offset_hours=DHAKA, include_excluded=True))
    after = len(load_windows(db, 100, tz_offset_hours=DHAKA))
    assert after == before - 2, "the impostor's typing must not reach the training data"


def test_dry_run_changes_nothing(db):
    r = record(db, "P1", "P4", "2026-12-10 14:00", "2026-12-10 16:00",
               tz_offset_hours=DHAKA, dry_run=True)
    assert r.bursts_marked == 2
    assert bursts_marked(db) == []
    with Session(make_engine(db)) as s:
        assert s.scalars(select(TakeoverSession)).all() == []


def test_a_window_with_no_typing_records_but_warns_by_count(db):
    r = record(db, "P1", "P4", "2026-12-10 03:00", "2026-12-10 04:00", tz_offset_hours=DHAKA)
    assert r.bursts_marked == 0 and r.keys_marked == 0


def test_an_impostor_who_never_enrolled_is_allowed(db):
    r = record(db, "P1", "outsider", "2026-12-10 14:00", "2026-12-10 15:00",
               tz_offset_hours=DHAKA)
    assert r.bursts_marked == 1
    rows = listing(db, DHAKA)
    assert rows[0]["impostor"] == "outsider" and rows[0]["impostor_enrolled"] is False


# ------------------------------------------------------------------- refusals
def test_bad_input_is_refused(db):
    with pytest.raises(ValueError, match="no person with the code"):
        record(db, "P9", "P4", "2026-12-10 14:00", "2026-12-10 15:00", tz_offset_hours=DHAKA)
    with pytest.raises(ValueError, match="cannot be the same person"):
        record(db, "P1", "P1", "2026-12-10 14:00", "2026-12-10 15:00", tz_offset_hours=DHAKA)
    with pytest.raises(ValueError, match="end time must be after"):
        record(db, "P1", "P4", "2026-12-10 15:00", "2026-12-10 14:00", tz_offset_hours=DHAKA)
    assert bursts_marked(db) == [], "a refused session must leave no trace"


# ---------------------------------------------------------------- listing/undo
def test_listing_reports_what_was_recorded(db):
    record(db, "P1", "P4", "2026-12-10 14:00", "2026-12-10 16:00",
           tz_offset_hours=DHAKA, notes="normal email work")
    rows = listing(db, DHAKA)
    assert len(rows) == 1
    r = rows[0]
    assert (r["owner"], r["impostor"], r["bursts"], r["keys"]) == ("P1", "P4", 2, 202)
    assert r["start_local"] == "2026-12-10 14:00" and r["minutes"] == 120.0
    assert r["notes"] == "normal email work"


def test_last_minutes_refuses_nonsense(db):
    with pytest.raises(ValueError, match="minutes must be positive"):
        record(db, "P1", "P4", last_minutes=0)
    with pytest.raises(ValueError, match="either a start and end time"):
        record(db, "P1", "P4")


def test_undo_releases_the_typing_again(db):
    r = record(db, "P1", "P4", "2026-12-10 14:00", "2026-12-10 16:00", tz_offset_hours=DHAKA)
    assert undo(db, r.session_id) == 2
    assert bursts_marked(db) == []
    with Session(make_engine(db)) as s:
        assert s.scalars(select(Burst).where(Burst.exclude_from_training.is_(True))).all() == []
        assert s.scalars(select(TakeoverSession)).all() == []
    with pytest.raises(ValueError, match="no takeover session"):
        undo(db, 999)


def test_every_change_is_written_to_the_audit_log(db):
    r = record(db, "P1", "P4", "2026-12-10 14:00", "2026-12-10 16:00", tz_offset_hours=DHAKA)
    undo(db, r.session_id)
    with Session(make_engine(db)) as s:
        actions = [a.action for a in s.scalars(select(AuditLog))]
    assert actions == ["takeover_recorded", "takeover_removed"]


# --------------------------------------------- the takeover reaches the results
def test_a_recorded_session_is_scored_as_a_real_attack(db):
    """End to end: record a session, and it must appear in the evaluation."""
    from keysdetc.analysis.evaluate import evaluate, evaluate_takeovers

    record(db, "P1", "P4", "2026-12-10 09:00", "2026-12-10 18:00",
           tz_offset_hours=DHAKA)
    normal = load_windows(db, 50, tz_offset_hours=DHAKA)
    tk = load_windows(db, 50, tz_offset_hours=DHAKA, takeovers_only=True)

    assert tk, "the takeover windows must be loadable"
    assert all(w.takeover_id is not None for w in tk)
    assert all(w.real_typist == "P4" for w in tk), "the real typist must be carried"
    assert all(w.user == "P1" for w in tk), "the account is still P1's"
    # the two sets must not overlap: a window is evidence or an attack, never both
    assert not ({(w.user, w.started_at_ns) for w in tk}
                & {(w.user, w.started_at_ns) for w in normal})

    res, models = evaluate(normal, with_models=True)
    if res["usable"]:
        out = evaluate_takeovers(tk, models, res["pooled"]["threshold"], window_n=50)
        assert out["n_sessions"] == 1
        s = out["sessions"][0]
        assert s["owner"] == "P1" and s["real_typist"] == "P4"


def test_a_snapshot_keeps_the_takeover_windows(db, tmp_path):
    """A snapshot taken after a session must still contain that session."""
    import csv
    import gzip
    import json

    from keysdetc.analysis.export import snapshot

    record(db, "P1", "P4", "2026-12-10 09:00", "2026-12-10 18:00",
           tz_offset_hours=DHAKA, notes="rehearsal")
    out = tmp_path / "snap"
    snapshot(db, out, "with-takeover")

    metrics = json.loads((out / "metrics.json").read_text())
    assert len(metrics["takeover_sessions"]) == 1
    assert metrics["takeover_sessions"][0]["impostor"] == "P4"
    assert metrics["takeover_sessions"][0]["notes"] == "rehearsal"

    with gzip.open(out / "windows.csv.gz", "rt") as fh:
        rows = list(csv.DictReader(fh))
    tk_rows = [r for r in rows if r["real_typist"] == "P4"]
    assert tk_rows, "the takeover windows are missing from the snapshot CSV"
    assert all(r["person"] == "P1" for r in tk_rows)


def test_a_late_upload_does_not_get_swept_in(db):
    """The bug that spoiled the first real session.

    A burst typed well before the takeover, but uploaded during it, must NOT be
    selected. Selecting on arrival time did exactly that and labelled the
    owner's own work an attack.
    """
    import datetime as dt

    from sqlalchemy import select as sa_select

    from keysdetc.server.models import Burst as B

    # everything in the fixture was typed in December but written to the
    # database just now, i.e. it all "arrived late"
    r = record(db, "P1", "P4", last_minutes=60)
    assert r.bursts_marked == 0, (
        "selection must use when the typing happened, not when it arrived")

    with Session(make_engine(db)) as s:
        assert s.scalars(sa_select(B).where(B.takeover_session_id.isnot(None))).all() == []


def test_bare_clock_time_means_today():
    import datetime as dt

    tz = dt.timezone(dt.timedelta(hours=DHAKA))
    ns = parse_local("11:30", DHAKA)
    got = dt.datetime.fromtimestamp(ns / 1e9, tz)
    assert got.strftime("%H:%M") == "11:30"
    assert got.date() == dt.datetime.now(tz).date()


def test_recorded_window_reports_what_it_actually_matched(db):
    r = record(db, "P1", "P4", "2026-12-10 14:00", "2026-12-10 16:00",
               tz_offset_hours=DHAKA)
    assert r.first_typed_local == "14:00:00" and r.last_typed_local == "15:00:00"

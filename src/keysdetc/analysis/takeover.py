"""Record an impostor test: B typed on A's laptop, from when to when.

Nothing in the data can reveal this. The keystrokes arrive under the owner's
account exactly like their own typing. Unless the times are written down at the
time and entered here, the session is worse than useless: the owner's model
learns the impostor as if it were them.

Recording a session does two things:
  * every burst of the owner inside the window is marked, so training skips it;
  * the window becomes a labelled real attack for the evaluation, which is much
    stronger evidence than the zero-effort impostors we use today.

Times are entered in local time (Asia/Dhaka by default), because that is what
somebody writes on a piece of paper next to the laptop.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from ..server.models import AuditLog, Burst, TakeoverSession, User


@dataclass
class Recorded:
    session_id: int
    owner: str
    impostor: str
    started_at_ns: int
    ended_at_ns: int
    bursts_marked: int
    keys_marked: int
    first_typed_local: str = ""   # the real extent of what was matched, for checking
    last_typed_local: str = ""


def parse_local(text: str, tz_offset_hours: float) -> int:
    """Local time -> unix epoch nanoseconds.

    Accepts '2026-12-10 14:30' or, for a session that happened today, just
    '14:30'. The bare form is what somebody actually types minutes after the
    event, so it is worth supporting rather than making them write the date.
    """
    text = text.strip().replace("T", " ")
    tz = dt.timezone(dt.timedelta(hours=tz_offset_hours))
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            naive = dt.datetime.strptime(text, fmt)
            return int(naive.replace(tzinfo=tz).timestamp() * 1_000_000_000)
        except ValueError:
            continue
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            t = dt.datetime.strptime(text, fmt).time()
        except ValueError:
            continue
        today = dt.datetime.now(tz).date()
        return int(dt.datetime.combine(today, t, tzinfo=tz).timestamp() * 1_000_000_000)
    raise ValueError(f"cannot read the time {text!r}. Use 14:30, or 2026-12-10 14:30")


def _user(s: Session, employee_id: str) -> User:
    u = s.scalar(select(User).where(User.employee_id == employee_id))
    if u is None:
        known = ", ".join(sorted(x for (x,) in s.execute(select(User.employee_id))))
        raise ValueError(f"no person with the code {employee_id!r}. Known: {known}")
    return u


def record(database_url: str, owner_id: str, impostor_id: str,
           start: Optional[str] = None, end: Optional[str] = None,
           *, last_minutes: Optional[int] = None, tz_offset_hours: float = 6.0,
           notes: str = "", dry_run: bool = False) -> Recorded:
    """Mark a takeover, selected either by written times or by "the last N minutes".

    The second way is the one to use. It selects on the server's own record of
    when each chunk arrived, so a wrong clock on the laptop cannot silently lose
    the session, and nobody has to write times on paper.
    """
    engine = create_engine(database_url)
    with Session(engine) as s:
        owner = _user(s, owner_id)
        if owner_id == impostor_id:
            raise ValueError("the owner and the impostor cannot be the same person")
        # The impostor may be someone who never installed the agent.
        impostor = s.scalar(select(User).where(User.employee_id == impostor_id))

        if last_minutes is not None:
            if last_minutes <= 0:
                raise ValueError("minutes must be positive")
            # Selected on when the typing HAPPENED, not when it reached the
            # server. Uploads can be badly delayed - a 32-minute lag was seen in
            # the pilot - so arrival time would sweep in the owner's own earlier
            # work and label it an attack.
            t0 = int((dt.datetime.now(dt.timezone.utc)
                      - dt.timedelta(minutes=last_minutes)).timestamp() * 1e9)
            t1 = int(dt.datetime.now(dt.timezone.utc).timestamp() * 1e9)
            # An upper bound as well: typing cannot have happened in the future,
            # and a laptop whose clock runs fast would otherwise be swept in.
            hits = list(s.scalars(
                select(Burst).where(Burst.user_id == owner.id,
                                    Burst.started_at_ns >= t0,
                                    Burst.started_at_ns <= t1)))
        else:
            if not start or not end:
                raise ValueError("give either a start and end time, or last_minutes")
            t0 = parse_local(start, tz_offset_hours)
            t1 = parse_local(end, tz_offset_hours)
            if t1 <= t0:
                raise ValueError("the end time must be after the start time")
            # A burst is counted when it STARTS inside the window. Bursts are short,
            # and the alternative (overlap) would drag in the owner's own typing
            # from before they stood up.
            hits = list(s.scalars(
                select(Burst).where(Burst.user_id == owner.id,
                                    Burst.started_at_ns >= t0,
                                    Burst.started_at_ns < t1)))
        keys = sum(b.n_keys for b in hits)
        tz = dt.timezone(dt.timedelta(hours=tz_offset_hours))

        def local(ns: int) -> str:
            return dt.datetime.fromtimestamp(ns / 1e9, tz).strftime("%H:%M:%S")

        first = local(min(b.started_at_ns for b in hits)) if hits else ""
        last = local(max(b.started_at_ns for b in hits)) if hits else ""

        if dry_run:
            return Recorded(-1, owner_id, impostor_id, t0, t1, len(hits), keys, first, last)

        ts = TakeoverSession(
            owner_user_id=owner.id,
            impostor_user_id=impostor.id if impostor else None,
            impostor_label=impostor_id, started_at_ns=t0, ended_at_ns=t1,
            notes=notes[:500])
        s.add(ts)
        s.flush()
        if hits:
            s.execute(update(Burst)
                      .where(Burst.burst_id.in_([b.burst_id for b in hits]))
                      .values(takeover_session_id=ts.id, exclude_from_training=True))
        s.add(AuditLog(actor="admin", action="takeover_recorded", user_id=owner.id,
                       detail={"session_id": ts.id, "impostor": impostor_id,
                               "bursts": len(hits), "keys": keys,
                               "start_ns": t0, "end_ns": t1}))
        s.commit()
        return Recorded(ts.id, owner_id, impostor_id, t0, t1, len(hits), keys, first, last)


def listing(database_url: str, tz_offset_hours: float = 6.0) -> list[dict]:
    engine = create_engine(database_url)
    tz = dt.timezone(dt.timedelta(hours=tz_offset_hours))

    def local(ns: int) -> str:
        return dt.datetime.fromtimestamp(ns / 1e9, tz).strftime("%Y-%m-%d %H:%M")

    out = []
    with Session(engine) as s:
        rows = s.execute(
            select(TakeoverSession, User.employee_id)
            .join(User, User.id == TakeoverSession.owner_user_id)
            .order_by(TakeoverSession.started_at_ns)).all()
        for ts, owner in rows:
            n = len(list(s.scalars(select(Burst.burst_id)
                                   .where(Burst.takeover_session_id == ts.id))))
            keys = s.execute(
                select(Burst.n_keys).where(Burst.takeover_session_id == ts.id)).scalars().all()
            out.append({"id": ts.id, "owner": owner, "impostor": ts.impostor_label,
                        "impostor_enrolled": ts.impostor_user_id is not None,
                        "start_local": local(ts.started_at_ns),
                        "end_local": local(ts.ended_at_ns),
                        "minutes": round((ts.ended_at_ns - ts.started_at_ns) / 6e10, 1),
                        "bursts": n, "keys": int(sum(keys)), "notes": ts.notes})
    return out


def undo(database_url: str, session_id: int) -> int:
    """Remove one recorded session and release its bursts back into training."""
    engine = create_engine(database_url)
    with Session(engine) as s:
        ts = s.get(TakeoverSession, session_id)
        if ts is None:
            raise ValueError(f"no takeover session with id {session_id}")
        n = s.execute(update(Burst).where(Burst.takeover_session_id == session_id)
                      .values(takeover_session_id=None, exclude_from_training=False)).rowcount
        s.add(AuditLog(actor="admin", action="takeover_removed", user_id=ts.owner_user_id,
                       detail={"session_id": session_id, "bursts_released": n}))
        s.delete(ts)
        s.commit()
        return n

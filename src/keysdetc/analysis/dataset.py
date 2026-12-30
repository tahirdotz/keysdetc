"""Read collected records out of the server database and turn them into windows.

A window never spans two people, two application categories, two keyboard
layouts or two local days. The day boundary matters most: the evaluation trains
on a person's early days and tests on their later ones, so a window that
straddles midnight would appear on both sides of that split.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session

from ..common.features import extract, windows
from ..server.models import Burst, DigraphEvent, TakeoverSession, User

DAY_NS = 86_400 * 1_000_000_000


@dataclass(frozen=True)
class Window:
    user: str                 # employee id of the ACCOUNT, not necessarily the typist
    day: str                  # YYYY-MM-DD in local time
    category: str
    layout: str
    started_at_ns: int        # start of the first burst in the window
    n_records: int
    vector: list[float]
    # Set only for windows inside a recorded takeover: the account is `user`,
    # but `real_typist` is who was actually at the keyboard.
    takeover_id: Optional[int] = None
    real_typist: Optional[str] = None


def _day_str(started_at_ns: int, offset_ns: int) -> str:
    day_index = (started_at_ns + offset_ns) // DAY_NS
    return (dt.date(1970, 1, 1) + dt.timedelta(days=int(day_index))).isoformat()


def load_windows(database_url: str, window_n: int, *, tz_offset_hours: float = 6.0,
                 categories: Optional[Sequence[str]] = None,
                 include_excluded: bool = False,
                 takeovers_only: bool = False) -> list[Window]:
    """Feature windows from the database, ordered by account then time.

    By default this returns the ordinary typing used for training and testing:
    bursts flagged exclude_from_training are left out, which includes every
    recorded takeover.

    takeovers_only inverts that and returns just the takeover windows, each
    tagged with who really typed. Those two sets never overlap, which is the
    point: a window can be evidence about its owner, or an attack on them, never
    both.
    """
    engine = create_engine(database_url)
    try:
        return load_window_sets(engine, (window_n,), tz_offset_hours=tz_offset_hours,
                                categories=categories, include_excluded=include_excluded,
                                takeovers_only=takeovers_only)[window_n]
    finally:
        engine.dispose()


def load_window_sets(engine: Engine, sizes: Sequence[int], *, tz_offset_hours: float = 6.0,
                     categories: Optional[Sequence[str]] = None, include_excluded: bool = False,
                     takeovers_only: bool = False, study_bags_only: bool = False
                     ) -> dict[int, list[Window]]:
    """Build all requested window sizes from one read, even during uploads."""
    offset_ns = int(tz_offset_hours * 3600 * 1e9)
    q = (select(User.employee_id, Burst.started_at_ns, DigraphEvent.category,
                DigraphEvent.layout, DigraphEvent.zone_a, DigraphEvent.zone_b,
                DigraphEvent.dwell_a_ns, DigraphEvent.dd_ns,
                Burst.takeover_session_id)
         .join(Burst, Burst.burst_id == DigraphEvent.burst_id)
         .join(User, User.id == DigraphEvent.user_id)
         .order_by(User.employee_id, Burst.started_at_ns, DigraphEvent.id))
    if study_bags_only:
        q = q.where(Burst.format == "bag", User.active.is_(True),
                    Burst.user_id == DigraphEvent.user_id, Burst.takeover_session_id.is_(None),
                    Burst.exclude_from_training.is_(False))
    elif takeovers_only:
        q = q.where(Burst.takeover_session_id.isnot(None))
    elif not include_excluded:
        q = q.where(Burst.exclude_from_training.is_(False))
    if categories:
        q = q.where(DigraphEvent.category.in_(list(categories)))

    # group key -> (records, first started_at_ns)
    groups: dict[tuple[str, str, str, str, Optional[int]],
                 tuple[list[list[int]], int]] = {}
    with Session(engine) as s:
        typist = {ts.id: ts.impostor_label
                  for ts in s.scalars(select(TakeoverSession))} if takeovers_only else {}
        for emp, started, cat, layout, za, zb, dwell, dd, tk in s.execute(q):
            key = (emp, _day_str(started, offset_ns), cat, layout, tk)
            bucket = groups.get(key)
            if bucket is None:
                bucket = groups[key] = ([], started)
            bucket[0].append([za, zb, dwell, dd])

    result: dict[int, list[Window]] = {size: [] for size in sizes}
    for (emp, day, cat, layout, tk), (records, started) in groups.items():
        for size, out in result.items():
            for w in windows(records, size):
                out.append(Window(user=emp, day=day, category=cat, layout=layout,
                                  started_at_ns=started, n_records=len(w),
                                  vector=extract(w), takeover_id=tk,
                                  real_typist=typist.get(tk)))
    for out in result.values():
        out.sort(key=lambda w: (w.user, w.day, w.started_at_ns, w.category, w.layout))
    return result


def split_by_day(ws: Iterable[Window], train_fraction: float = 0.7
                 ) -> tuple[list[Window], list[Window]]:
    """Chronological split of one person's windows: earliest days train, rest test.

    Splitting on days rather than windows is deliberate. Windows from the same
    sitting are highly similar, so a random split would let the model see the
    answer and report an accuracy the pilot cannot reproduce in use.
    """
    ws = list(ws)
    days = sorted({w.day for w in ws})
    if len(days) < 2:
        return ws, []
    n_train = max(1, min(len(days) - 1, round(len(days) * train_fraction)))
    train_days = set(days[:n_train])
    return ([w for w in ws if w.day in train_days],
            [w for w in ws if w.day not in train_days])

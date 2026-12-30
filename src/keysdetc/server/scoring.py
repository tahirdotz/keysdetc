"""Hook between ingest and the models.

Phase 2 ships the interface and a scorer that does nothing; phase 4/5 plug in
the real one (feature windows -> per-user model -> EWMA risk -> tiers/alerts).
"""
from __future__ import annotations

from typing import Optional, Protocol

from sqlalchemy.orm import Session

from .models import Burst, User


class Scorer(Protocol):
    def has_model(self, db: Session, user: User) -> bool: ...

    def on_chunk(self, db: Session, user: User, burst: Burst, records: list[list[int]]) -> None:
        """Called once per newly stored chunk, inside the ingest transaction."""

    def score_records(self, db: Session, user: User, category: str, layout: str,
                      records: list[list[int]]) -> Optional[dict]:
        """Score without storing. Returns {score, tier, attributed_user_id, model_id} or None."""


class NullScorer:
    def has_model(self, db, user) -> bool:
        return False

    def on_chunk(self, db, user, burst, records) -> None:
        return None

    def score_records(self, db, user, category, layout, records):
        return None

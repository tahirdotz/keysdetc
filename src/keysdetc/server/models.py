"""Database schema (SQLAlchemy 2.0). Plain SQL types only, so the Java side can
read the same tables with JPA/JDBC: BIGINT, INTEGER, SMALLINT, VARCHAR, BOOLEAN,
DOUBLE PRECISION, TIMESTAMPTZ, JSON, BYTEA.

Event times are BIGINT nanoseconds. Row bookkeeping times are TIMESTAMPTZ (UTC).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, LargeBinary,
    SmallInteger, String,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

BigId = BigInteger().with_variant(Integer, "sqlite")     # sqlite (tests) autoincrements INTEGER only
TS = DateTime(timezone=True)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: Optional[datetime]) -> Optional[datetime]:
    """SQLite returns naive datetimes; everything we store is UTC."""
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[str] = mapped_column(String(64), unique=True)   # the id the CBS knows
    display_name: Mapped[str] = mapped_column(String(128), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    # the one open enrollment code, if any: sha256 hex, cleared when a laptop uses it
    enroll_code_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    enroll_code_expires_at: Mapped[Optional[datetime]] = mapped_column(TS, nullable=True)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    hostname: Mapped[str] = mapped_column(String(128), default="")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)    # sha256 hex; token itself is never stored
    agent_version: Mapped[str] = mapped_column(String(32), default="")
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(TS, nullable=True)


class Burst(Base):
    """Header row for one uploaded chunk (bag format) or one burst (ordered format)."""
    __tablename__ = "bursts"
    burst_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    session_id: Mapped[str] = mapped_column(String(36))
    category: Mapped[str] = mapped_column(String(20))
    layout: Mapped[str] = mapped_column(String(16))
    format: Mapped[str] = mapped_column(String(8))                       # bag | ordered
    started_at_ns: Mapped[int] = mapped_column(BigInteger)               # unix epoch ns
    n_keys: Mapped[int] = mapped_column(Integer)
    n_records: Mapped[int] = mapped_column(Integer)
    exclude_from_training: Mapped[bool] = mapped_column(Boolean, default=False)
    # set when this burst falls inside a recorded takeover: the typing arrived under
    # the owner's name but somebody else produced it
    takeover_session_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("takeover_sessions.id"), nullable=True)
    received_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (Index("ix_bursts_user_time", "user_id", "started_at_ns"),)


class DigraphEvent(Base):
    """One row per key pair. This is what features are computed from (both formats)."""
    __tablename__ = "digraph_events"
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    session_id: Mapped[str] = mapped_column(String(36))
    burst_id: Mapped[str] = mapped_column(ForeignKey("bursts.burst_id"), index=True)
    zone_a: Mapped[int] = mapped_column(SmallInteger)
    zone_b: Mapped[int] = mapped_column(SmallInteger)
    dwell_a_ns: Mapped[int] = mapped_column(BigInteger)                  # up(a) - down(a)
    dd_ns: Mapped[int] = mapped_column(BigInteger)                       # down(b) - down(a)
    category: Mapped[str] = mapped_column(String(20))
    layout: Mapped[str] = mapped_column(String(16))
    __table_args__ = (Index("ix_digraph_user", "user_id"),)


class KeystrokeEvent(Base):
    """Raw ordered keystrokes. Filled ONLY when an agent runs with event_format: ordered."""
    __tablename__ = "keystroke_events"
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    session_id: Mapped[str] = mapped_column(String(36))
    burst_id: Mapped[str] = mapped_column(ForeignKey("bursts.burst_id"), index=True)
    t_down_ns: Mapped[int] = mapped_column(BigInteger)
    t_up_ns: Mapped[int] = mapped_column(BigInteger)
    zone: Mapped[int] = mapped_column(SmallInteger)
    category: Mapped[str] = mapped_column(String(20))
    layout: Mapped[str] = mapped_column(String(16))
    __table_args__ = (Index("ix_keystroke_user", "user_id"),)


class Feature(Base):
    """One feature vector per window of N records (filled in phase 3)."""
    __tablename__ = "features"
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    burst_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    window_n: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(20))
    layout: Mapped[str] = mapped_column(String(16))
    started_at_ns: Mapped[int] = mapped_column(BigInteger)
    feature_version: Mapped[str] = mapped_column(String(16))
    vector: Mapped[list] = mapped_column(JSON)                           # array of doubles, order per FEATURES.md


class Model(Base):
    __tablename__ = "models"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))                        # manhattan | rf | lgbm
    category: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)   # NULL = global model
    window_n: Mapped[int] = mapped_column(Integer)
    feature_version: Mapped[str] = mapped_column(String(16))
    n_train_keys: Mapped[int] = mapped_column(Integer, default=0)
    threshold_medium: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    threshold_high: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    metrics: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    artifact: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)   # python model
    onnx: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)       # same model for Java
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class Score(Base):
    __tablename__ = "scores"
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    session_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    burst_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    model_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    window_n: Mapped[int] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Float)          # window score, 0 = owner .. 1 = impostor
    risk: Mapped[float] = mapped_column(Float)           # EWMA-smoothed session risk after this window
    tier: Mapped[str] = mapped_column(String(8))         # low | medium | high
    attributed_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (Index("ix_scores_user_time", "user_id", "created_at"),)


class RiskState(Base):
    """Latest risk per user: the single row GET /v1/risk/{user_id} reads."""
    __tablename__ = "risk_state"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    device_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    session_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    risk: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tier: Mapped[str] = mapped_column(String(8), default="unknown")
    attributed_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tolerance_until: Mapped[Optional[datetime]] = mapped_column(TS, nullable=True)
    updated_at: Mapped[Optional[datetime]] = mapped_column(TS, nullable=True)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    device_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    session_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    tier: Mapped[str] = mapped_column(String(8))                         # medium | high
    risk: Mapped[float] = mapped_column(Float)
    attributed_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="open")      # open | confirmed_self | incident
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    responded_at: Mapped[Optional[datetime]] = mapped_column(TS, nullable=True)


class TakeoverSession(Base):
    """Ground truth for one impostor test: B typed on A's laptop, from when to when.

    Recorded by hand after the session, because nothing in the data can reveal it:
    the keystrokes arrive under the owner's account like any other typing. Every
    burst inside the window is linked here and excluded from training, so the
    owner's model never learns the impostor, and the evaluation gains a real
    labelled attack instead of a zero-effort one.
    """
    __tablename__ = "takeover_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    impostor_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True)     # null if the impostor is not enrolled
    impostor_label: Mapped[str] = mapped_column(String(64))
    started_at_ns: Mapped[int] = mapped_column(BigInteger)
    ended_at_ns: Mapped[int] = mapped_column(BigInteger)
    notes: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(64))                       # admin | device:<id> | system
    action: Mapped[str] = mapped_column(String(48))
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    detail: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

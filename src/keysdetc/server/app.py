"""KeySDetc scoring service: versioned REST API (v1).

Two kinds of caller:
  * agents      - `Authorization: Bearer <device_token>`  (register, ingest, delete own data)
  * CBS / admin - `X-API-Key: <admin key>`                (risk, alerts, users, score)

All `{user_id}` path parameters are the EMPLOYEE ID (the identifier the CBS knows).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.orm import Session

from .. import __version__
from ..common.digraph import digraphs
from . import schemas as S
from .config import Settings
from .db import make_engine, make_session_factory
from .gzip_request import GzipRequestMiddleware
from .models import (
    Alert, AuditLog, Burst, Device, DigraphEvent, Feature, KeystrokeEvent, Model, RiskState, Score,
    TakeoverSession, User, aware, utcnow,
)
from .scoring import NullScorer

DAY_NS = 86_400_000_000_000
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # no I, L, O, 0 or 1: people copy these by hand
CODE_VALID_FOR = timedelta(days=7)
_bearer = HTTPBearer(auto_error=False, scheme_name="deviceToken")
_api_key = APIKeyHeader(name="X-API-Key", auto_error=False, scheme_name="adminKey")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_code() -> str:
    """Like K7QF-9MXT-2HRD: 59 random bits."""
    return "-".join("".join(secrets.choice(CODE_ALPHABET) for _ in range(4)) for _ in range(3))


def _hash_code(code: str) -> str:
    return _hash("".join(c for c in code.upper() if c.isalnum()))      # dashes, spaces and case do not matter


def create_app(settings: Optional[Settings] = None, engine=None, scorer=None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = engine or make_engine(settings.database_url)
    SessionLocal = make_session_factory(engine)

    app = FastAPI(
        title="KeySDetc scoring service",
        version="1.0.0",
        description=__doc__,
        servers=[{"url": "https://keysdetc.example.local:8443"}],
    )
    app.add_middleware(GzipRequestMiddleware, max_bytes=settings.max_body_bytes)
    app.state.settings = settings
    app.state.engine = engine
    app.state.scorer = scorer or NullScorer()

    # ------------------------------------------------------------ dependencies
    def db() -> Session:
        with SessionLocal() as s:
            yield s

    def admin(key: Optional[str] = Depends(_api_key)) -> str:
        if not settings.admin_key or not key or not hmac.compare_digest(key, settings.admin_key):
            raise HTTPException(401, "missing or wrong X-API-Key")
        return "admin"

    def device(cred: Optional[HTTPAuthorizationCredentials] = Depends(_bearer), s: Session = Depends(db)) -> Device:
        dev = s.scalar(select(Device).where(Device.token_hash == _hash(cred.credentials))) if cred else None
        if dev is None or dev.revoked:
            raise HTTPException(401, "unknown or revoked device token")
        dev.last_seen_at = utcnow()
        return dev

    def audit(s: Session, actor: str, action: str, user_id: Optional[int] = None, **detail) -> None:
        s.add(AuditLog(actor=actor, action=action, user_id=user_id, detail=detail or None))

    def user_by_employee_id(s: Session, employee_id: str) -> User:
        u = s.scalar(select(User).where(User.employee_id == employee_id))
        if u is None:
            raise HTTPException(404, f"no user with employee id {employee_id!r}")
        return u

    def ref(s: Session, uid: Optional[int]) -> Optional[S.UserRef]:
        u = s.get(User, uid) if uid is not None else None
        return S.UserRef(user_id=u.id, employee_id=u.employee_id, display_name=u.display_name) if u else None

    def wipe_user_data(s: Session, u: User) -> dict[str, int]:
        """Everything collected or derived from this user's typing. Keeps the user/device rows.

        Includes the impostor tests they took part in. What they typed on somebody else's laptop
        is stored under the owner's id, so those bursts are found through the session record.
        """
        sessions = select(TakeoverSession.id).where(or_(
            TakeoverSession.owner_user_id == u.id,
            TakeoverSession.impostor_user_id == u.id,
            TakeoverSession.impostor_label == u.employee_id))       # recorded before they enrolled
        in_session = select(Burst.burst_id).where(Burst.takeover_session_id.in_(sessions))
        wipe = [(m, or_(m.user_id == u.id, m.burst_id.in_(in_session)))
                for m in (DigraphEvent, KeystrokeEvent, Feature, Score)]
        wipe += [(m, m.user_id == u.id) for m in (Alert, Model, RiskState)]
        # last, because the statements above look the bursts and sessions up
        wipe += [(Burst, or_(Burst.user_id == u.id, Burst.takeover_session_id.in_(sessions))),
                 (TakeoverSession, TakeoverSession.id.in_(sessions))]
        return {m.__tablename__: s.execute(delete(m).where(which).execution_options(
            synchronize_session=False)).rowcount for m, which in wipe}

    # ------------------------------------------------------------------ health
    @app.get("/v1/health", response_model=S.Health, tags=["ops"])
    def health(s: Session = Depends(db)):
        try:
            s.execute(text("SELECT 1"))
            state = "ok"
        except Exception as e:      # pragma: no cover
            state = f"error: {type(e).__name__}"
        return S.Health(status="ok" if state == "ok" else "degraded", version=__version__, database=state)

    # ------------------------------------------------------------------ agents
    @app.post("/v1/devices/register", response_model=S.RegisterResponse, tags=["agent"],
              summary="Register an agent installation; returns its device token (shown once)")
    def register(body: S.RegisterRequest, s: Session = Depends(db)):
        emp = body.employee_id.strip()
        # Check and use up the code in one statement, so two laptops cannot both use it.
        used = s.execute(update(User).where(
            User.employee_id == emp, User.active.is_(True), User.enroll_code_hash == _hash_code(body.enrollment_code),
            User.enroll_code_expires_at > utcnow(),
        ).values(enroll_code_hash=None, enroll_code_expires_at=None).execution_options(synchronize_session=False))
        if used.rowcount != 1:
            raise HTTPException(403, "this enrollment code is wrong, used or expired, or belongs to another employee id")
        user = user_by_employee_id(s, emp)
        token = secrets.token_urlsafe(32)
        dev = Device(user_id=user.id, hostname=body.hostname, token_hash=_hash(token),
                     agent_version=body.agent_version, last_seen_at=utcnow())
        s.add(dev)
        s.flush()
        audit(s, f"device:{dev.id}", "device_registered", user.id, hostname=body.hostname)
        s.commit()
        return S.RegisterResponse(user_id=user.id, device_id=dev.id, device_token=token)

    @app.post("/v1/ingest", response_model=S.IngestResponse, tags=["agent"],
              summary="Upload chunks of typing-rhythm records (idempotent on burst_id; gzip accepted)")
    def ingest(body: S.IngestRequest, dev: Device = Depends(device), s: Session = Depends(db)):
        user = s.get(User, dev.user_id)
        if not user.active:
            raise HTTPException(403, "user is deactivated")
        dev.agent_version = body.agent_version or dev.agent_version
        ids = [c.burst_id for c in body.chunks]
        known = set(s.scalars(select(Burst.burst_id).where(Burst.burst_id.in_(ids)))) if ids else set()
        accepted = 0
        for c in body.chunks:
            if c.burst_id in known:
                continue
            known.add(c.burst_id)
            records = c.events if c.format == "bag" else digraphs(c.events)
            burst = Burst(burst_id=c.burst_id, user_id=user.id, device_id=dev.id, session_id=body.session_id,
                          category=c.category, layout=c.layout, format=c.format,
                          started_at_ns=c.started_at_ns, n_keys=c.n_keys, n_records=len(records))
            s.add(burst)
            s.flush()
            common = dict(user_id=user.id, device_id=dev.id, session_id=body.session_id, burst_id=c.burst_id,
                          category=c.category, layout=c.layout)
            if records:
                s.execute(DigraphEvent.__table__.insert(), [
                    dict(common, zone_a=r[0], zone_b=r[1], dwell_a_ns=r[2], dd_ns=r[3]) for r in records])
            if c.format == "ordered":
                s.execute(KeystrokeEvent.__table__.insert(), [
                    dict(common, t_down_ns=e[0], t_up_ns=e[1], zone=e[2]) for e in c.events])
            app.state.scorer.on_chunk(s, user, burst, records)
            accepted += 1
        s.commit()
        return S.IngestResponse(accepted=accepted, duplicates=len(body.chunks) - accepted)

    @app.delete("/v1/users/me/data", response_model=S.DeleteResult, tags=["agent"],
                summary='"Delete my data" from the tray icon: removes everything collected from this user')
    def delete_my_data(dev: Device = Depends(device), s: Session = Depends(db)):
        deleted = wipe_user_data(s, s.get(User, dev.user_id))
        audit(s, f"device:{dev.id}", "user_data_deleted", dev.user_id, deleted=deleted, by="user")
        s.commit()
        return S.DeleteResult(deleted=deleted)

    # --------------------------------------------------------------------- CBS
    @app.get("/v1/risk/{user_id}", response_model=S.RiskResponse, tags=["cbs"],
             summary="Current typing-risk for a user (the endpoint the CBS polls)")
    def risk(user_id: str, _a: str = Depends(admin), s: Session = Depends(db)):
        u = user_by_employee_id(s, user_id)
        st = s.get(RiskState, u.id)
        enrolled = app.state.scorer.has_model(s, u)
        if st is None:
            return S.RiskResponse(user_id=u.id, employee_id=u.employee_id, enrolled=enrolled, tier="unknown")
        tol = aware(st.tolerance_until)
        return S.RiskResponse(
            user_id=u.id, employee_id=u.employee_id, enrolled=enrolled, score=st.score, risk=st.risk,
            tier=st.tier, attributed_user=ref(s, st.attributed_user_id),
            tolerance_active=bool(tol and tol > utcnow()), updated_at=aware(st.updated_at))

    @app.post("/v1/score/{user_id}", response_model=S.ScoreResponse, tags=["cbs"],
              summary="Score records against a user's model without storing them",
              responses={409: {"description": "user has no trained model yet"}})
    def score(user_id: str, body: S.ScoreRequest, _a: str = Depends(admin), s: Session = Depends(db)):
        u = user_by_employee_id(s, user_id)
        res = app.state.scorer.score_records(s, u, body.category, body.layout, body.events)
        if res is None:
            raise HTTPException(409, "user has no trained model yet")
        return S.ScoreResponse(score=res["score"], tier=res["tier"], model_id=res.get("model_id"),
                               attributed_user=ref(s, res.get("attributed_user_id")))

    # ------------------------------------------------------------------ alerts
    def alert_out(s: Session, a: Alert) -> S.AlertOut:
        return S.AlertOut(id=a.id, user=ref(s, a.user_id), tier=a.tier, risk=a.risk,
                          attributed_user=ref(s, a.attributed_user_id), status=a.status,
                          created_at=aware(a.created_at), responded_at=aware(a.responded_at))

    @app.get("/v1/alerts", response_model=list[S.AlertOut], tags=["alerts"], summary="List alerts, newest first")
    def list_alerts(status: Optional[str] = Query(None, pattern="^(open|confirmed_self|incident)$"),
                    user_id: Optional[str] = Query(None, description="employee id"),
                    limit: int = Query(100, ge=1, le=1000),
                    _a: str = Depends(admin), s: Session = Depends(db)):
        q = select(Alert).order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit)
        if status:
            q = q.where(Alert.status == status)
        if user_id:
            q = q.where(Alert.user_id == user_by_employee_id(s, user_id).id)
        return [alert_out(s, a) for a in s.scalars(q)]

    @app.post("/v1/alerts/{alert_id}/respond", response_model=S.AlertOut, tags=["alerts"],
              summary='Answer "Is this you?"')
    def respond(alert_id: int, body: S.AlertResponse, _a: str = Depends(admin), s: Session = Depends(db)):
        a = s.get(Alert, alert_id)
        if a is None:
            raise HTTPException(404, "no such alert")
        if a.status != "open":
            raise HTTPException(409, f"alert already answered ({a.status})")
        now = utcnow()
        a.responded_at = now
        # Either way the typing around the alert must never be learned from.
        if a.session_id:
            since_ns = int((aware(a.created_at) - timedelta(minutes=settings.tolerance_minutes)).timestamp() * 1e9)
            s.execute(update(Burst).where(Burst.user_id == a.user_id, Burst.session_id == a.session_id,
                                          Burst.started_at_ns >= since_ns).values(exclude_from_training=True))
        if body.answer == "yes":
            a.status = "confirmed_self"
            st = s.get(RiskState, a.user_id) or RiskState(user_id=a.user_id)
            st.tolerance_until = now + timedelta(minutes=settings.tolerance_minutes)
            s.add(st)
            audit(s, "admin", "alert_confirmed_self", a.user_id, alert_id=a.id)
        else:
            a.status = "incident"
            audit(s, "admin", "incident_created", a.user_id, alert_id=a.id, tier=a.tier, risk=a.risk,
                  attributed_user_id=a.attributed_user_id)
        s.commit()
        return alert_out(s, a)

    # ------------------------------------------------------------------- users
    def summary(s: Session, u: User) -> S.UserSummary:
        by_cat = dict(s.execute(select(Burst.category, func.sum(Burst.n_keys))
                                .where(Burst.user_id == u.id).group_by(Burst.category)).all())
        offset_ns = int(settings.tz_offset_hours * 3600 * 1e9)
        now_ns = int(utcnow().timestamp() * 1e9)
        day_start = (now_ns + offset_ns) // DAY_NS * DAY_NS - offset_ns
        today = s.scalar(select(func.coalesce(func.sum(Burst.n_keys), 0))
                         .where(Burst.user_id == u.id, Burst.started_at_ns >= day_start))
        n_dev, last_seen = s.execute(select(func.count(Device.id), func.max(Device.last_seen_at))
                                     .where(Device.user_id == u.id, Device.revoked.is_(False))).one()
        last_data = s.scalar(select(func.max(Burst.received_at)).where(Burst.user_id == u.id))
        total = int(sum(by_cat.values()))
        local_day = (Burst.started_at_ns + offset_ns) // DAY_NS
        n_days, first_day = s.execute(select(func.count(func.distinct(local_day)), func.min(local_day))
                                      .where(Burst.user_id == u.id)).one()
        n_days = int(n_days or 0)
        first = None if first_day is None else int(first_day)
        return S.UserSummary(
            user_id=u.id, employee_id=u.employee_id, display_name=u.display_name, active=u.active,
            devices=n_dev, last_seen_at=aware(last_seen), last_data_at=aware(last_data),
            keys_total=total, keys_today=int(today), keys_by_category={k: int(v) for k, v in by_cat.items()},
            first_data_day=None if first is None else
            datetime.fromtimestamp(first * 86400, timezone.utc).strftime("%Y-%m-%d"),
            days_since_start=0 if first is None else (now_ns + offset_ns) // DAY_NS - first + 1,
            enrollment=S.Enrollment(keys=total, required=settings.enroll_min_keys,
                                    days=n_days, required_days=settings.enroll_min_days,
                                    ready=total >= settings.enroll_min_keys and n_days >= settings.enroll_min_days))

    @app.get("/v1/users", response_model=list[S.UserSummary], tags=["users"],
             summary="All users with collection and enrollment status (is every agent alive?)")
    def list_users(_a: str = Depends(admin), s: Session = Depends(db)):
        return [summary(s, u) for u in s.scalars(select(User).order_by(User.id))]

    @app.post("/v1/users", response_model=S.UserSummary, status_code=201, tags=["users"])
    def create_user(body: S.UserCreate, _a: str = Depends(admin), s: Session = Depends(db)):
        if s.scalar(select(User).where(User.employee_id == body.employee_id)):
            raise HTTPException(409, "employee id already exists")
        u = User(employee_id=body.employee_id, display_name=body.display_name or body.employee_id)
        s.add(u)
        s.flush()
        audit(s, "admin", "user_created", u.id)
        s.commit()
        return summary(s, u)

    @app.post("/v1/enrollment-codes", response_model=S.EnrollmentCode, status_code=201, tags=["users"],
              summary="Issue a one-time code that registers one laptop for one person (creates the user if new)")
    def issue_enrollment_code(body: S.EnrollmentCodeRequest, _a: str = Depends(admin), s: Session = Depends(db)):
        emp = body.employee_id.strip()
        u = s.scalar(select(User).where(User.employee_id == emp))
        if u is None:
            u = User(employee_id=emp, display_name=emp, active=True)
            s.add(u)
            s.flush()
            audit(s, "admin", "user_created", u.id, via="enrollment_code")
        if not u.active:
            raise HTTPException(409, "user is deactivated")
        code = _new_code()
        u.enroll_code_hash, u.enroll_code_expires_at = _hash_code(code), utcnow() + CODE_VALID_FOR
        audit(s, "admin", "enrollment_code_issued", u.id)
        s.commit()
        return S.EnrollmentCode(employee_id=emp, enrollment_code=code, expires_at=aware(u.enroll_code_expires_at))

    @app.get("/v1/users/{user_id}", response_model=S.UserSummary, tags=["users"])
    def get_user(user_id: str, _a: str = Depends(admin), s: Session = Depends(db)):
        return summary(s, user_by_employee_id(s, user_id))

    @app.patch("/v1/users/{user_id}", response_model=S.UserSummary, tags=["users"],
               summary="Rename or deactivate a user (deactivated users' agents are refused)")
    def patch_user(user_id: str, body: S.UserPatch, _a: str = Depends(admin), s: Session = Depends(db)):
        u = user_by_employee_id(s, user_id)
        if body.display_name is not None:
            u.display_name = body.display_name
        if body.active is not None:
            u.active = body.active
        audit(s, "admin", "user_updated", u.id, **body.model_dump(exclude_none=True))
        s.commit()
        return summary(s, u)

    @app.get("/v1/users/{user_id}/collection", response_model=list[S.DailyCount], tags=["users"],
             summary="Keys collected per day, category and layout")
    def collection(user_id: str, _a: str = Depends(admin), s: Session = Depends(db)):
        u = user_by_employee_id(s, user_id)
        offset_ns = int(settings.tz_offset_hours * 3600 * 1e9)
        day = ((Burst.started_at_ns + offset_ns) // DAY_NS).label("day")
        rows = s.execute(select(day, Burst.category, Burst.layout, func.sum(Burst.n_keys), func.count())
                         .where(Burst.user_id == u.id).group_by(day, Burst.category, Burst.layout)
                         .order_by(day, Burst.category, Burst.layout)).all()
        return [S.DailyCount(day=datetime.fromtimestamp(int(d) * 86400, timezone.utc).strftime("%Y-%m-%d"),
                             category=c, layout=lay, keys=int(k), chunks=n) for d, c, lay, k, n in rows]

    @app.delete("/v1/users/{user_id}/data", response_model=S.DeleteResult, tags=["users"],
                summary="Delete a user's data; purge=true also removes the user and revokes their devices")
    def delete_user_data(user_id: str, purge: bool = False, _a: str = Depends(admin), s: Session = Depends(db)):
        u = user_by_employee_id(s, user_id)
        deleted = wipe_user_data(s, u)
        audit(s, "admin", "user_data_deleted", u.id, deleted=deleted, purge=purge, employee_id=u.employee_id)
        if purge:
            deleted["devices"] = s.execute(delete(Device).where(Device.user_id == u.id)).rowcount
            s.delete(u)
            deleted["users"] = 1
        s.commit()
        return S.DeleteResult(deleted=deleted)

    @app.get("/v1/audit", tags=["ops"], summary="Recent audit-log entries, newest first")
    def audit_log(limit: int = Query(100, ge=1, le=1000), _a: str = Depends(admin), s: Session = Depends(db)):
        rows = s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))
        return [{"id": r.id, "at": aware(r.at), "actor": r.actor, "action": r.action,
                 "user_id": r.user_id, "detail": r.detail} for r in rows]

    return app

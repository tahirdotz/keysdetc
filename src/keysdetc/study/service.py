"""Single-site, opt-in study. Isolated SQLite store. No production credentials."""
import csv
import hashlib
import json
import math
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from ..common.features import N_FEATURES
from .models import Panel

PHASES = {"train": 10, "calibrate": 10, "genuine": 4, "impostor": 4}
ASSETS = Path(__file__).parent


@contextmanager
def transaction(path):
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS tickets(
            id INTEGER PRIMARY KEY, digest TEXT UNIQUE, subject TEXT, phase TEXT,
            expires INTEGER, used INTEGER DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS blocks(
            ticket INTEGER, step INTEGER, features TEXT, results TEXT, recorded INTEGER,
            PRIMARY KEY(ticket,step))""")
        db.execute("""CREATE TABLE IF NOT EXISTS idempotency(
            ticket INTEGER, step INTEGER, key TEXT, response TEXT,
            UNIQUE(ticket,key), UNIQUE(ticket,step))""")
        yield db


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def issue(path, subject, phase):
    if not re.fullmatch("P[0-9]{3,6}", subject) or phase not in PHASES:
        raise ValueError("Use a pseudonym such as P001 and a valid phase.")
    token = secrets.token_urlsafe(32)
    with transaction(path) as db:
        rows = db.execute("SELECT phase,used,expires FROM tickets WHERE subject=?", (subject,)).fetchall()
        # A renewed reference link only collects the missing blocks, so a reference
        # phase is finished once all its tickets together reach the phase total.
        done = {p: sum(n for label, n, _ in rows if label == p) for p in ("train", "calibrate")}
        if any(expiry > time.time() and done.get(p, n) < PHASES[p] for p, n, expiry in rows):
            raise ValueError("Finish the current session before issuing another.")
        for p in ("train", "calibrate"):
            count = sum(n for label, n, _ in rows if p == label)
            if phase == p:
                if count >= PHASES[p]:
                    raise ValueError("Profile phase already complete.")
                break
            if count < PHASES[p]:
                raise ValueError(f"Complete {p} first.")
        db.execute("INSERT INTO tickets(digest,subject,phase,expires) VALUES (?,?,?,?)",
                   (digest(token), subject, phase, int(time.time()) + 86400))
    return token


def validate(payload):
    if not isinstance(payload, dict) or set(payload) != {"zones", "positions"}:
        raise HTTPException(422)
    for key, width in (("zones", N_FEATURES), ("positions", 39)):
        xs = payload[key]
        if not isinstance(xs, list) or len(xs) != width:
            raise HTTPException(422)
        for value in xs:
            if value is None and key == "zones":
                continue
            if type(value) not in (float, int) or not -120000 <= value <= 120000:
                raise HTTPException(422)
    if any(t is None for t in payload["zones"][-22:]):
        raise HTTPException(422)


def block(data):
    return [math.nan if x is None else x for x in data["zones"]], data["positions"]


def decide(db, subject, sample):
    refs = {"train": [], "calibrate": []}
    for phase, raw in db.execute("""SELECT phase,features FROM tickets t JOIN blocks b ON t.id=b.ticket
            WHERE subject=? AND features IS NOT NULL ORDER BY t.id,step""", (subject,)):
        refs[phase].append(block(json.loads(raw)))
    if any(len(refs[p]) != PHASES[p] for p in refs):
        raise HTTPException(409, "Incomplete reference.")
    model = Panel(refs["train"])
    calibration = [model.scores(b) for b in refs["calibrate"]]
    result = {}
    for name, score in model.scores(block(sample)).items():
        values = [c[name] for c in calibration if c[name] is not None]
        threshold = sorted(values)[8] if len(values) == 10 else None
        flag = score > threshold if threshold is not None and score is not None else None
        result[name] = {"score": score, "threshold": threshold, "flag": flag}
    return result


def submit(path, token, step=None, payload=None, idempotency_key=None):
    with transaction(path) as db:
        ticket = db.execute("SELECT id,subject,phase,used FROM tickets WHERE digest=? AND expires>?",
                            (digest(token), time.time())).fetchone()
        if not ticket:
            raise HTTPException(403, "Invalid or expired invitation.")
        tid, subject, phase, used = ticket
        limit = PHASES[phase]
        reference = phase in ("train", "calibrate")
        if reference:  # If an earlier ticket expired, only collect the missing blocks.
            limit -= db.execute("SELECT COALESCE(sum(used),0) FROM tickets WHERE subject=? AND phase=? AND id<>?",
                                (subject, phase, tid)).fetchone()[0]
        if step is not None:
            if idempotency_key:
                prior = db.execute(
                    "SELECT step,response FROM idempotency WHERE ticket=? AND key=?",
                    (tid, idempotency_key)).fetchone()
                if prior:
                    if prior[0] == step:
                        return json.loads(prior[1])
                    raise HTTPException(409, "Idempotency key used for another step.")
                prior = db.execute(
                    "SELECT key FROM idempotency WHERE ticket=? AND step=?",
                    (tid, step)).fetchone()
                if prior:
                    raise HTTPException(409, "Step already has another idempotency key.")
            if step != used + 1 or step > limit:
                raise HTTPException(409, "Already submitted or out of order.")
            validate(payload)
            features = json.dumps(payload, allow_nan=False) if reference else None
            result = None if reference else json.dumps(decide(db, subject, payload), allow_nan=False)
            db.execute("INSERT INTO blocks VALUES (?,?,?,?,?)", (tid, step, features, result, int(time.time())))
            db.execute("UPDATE tickets SET used=? WHERE id=?", (step, tid))
            used = step
            response = {"phase": phase, "completed": used, "limit": limit}
            if idempotency_key:
                db.execute("INSERT INTO idempotency VALUES (?,?,?,?)",
                           (tid, step, idempotency_key, json.dumps(response)))
            return response
        return {"phase": phase, "completed": used, "limit": limit}


def report(path, stream):
    writer = csv.writer(stream)
    writer.writerow(["subject", "session", "phase", "block", "unix_time", "model", "score",
                     "threshold", "flag", "outcome"])
    with transaction(path) as db:
        for subject, session, phase, step, timestamp, raw in db.execute("""
                SELECT subject,t.id,phase,step,recorded,results FROM tickets t JOIN blocks b
                ON t.id=b.ticket WHERE results IS NOT NULL ORDER BY t.id,step"""):
            for model, r in json.loads(raw).items():
                flag = r["flag"]
                outcome = ("abstain" if flag is None else
                           ("detected" if flag else "miss") if phase == "impostor" else
                           ("false_alarm" if flag else "accepted"))
                writer.writerow([subject, session, phase, step, timestamp, model, r["score"],
                                 r["threshold"], flag, outcome])


def create_app(path):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"})
        return response

    @app.get("/")
    def page():
        return FileResponse(ASSETS / "exercise.html")

    @app.get("/exercise.js")
    def script():
        return FileResponse(ASSETS / "exercise.js", media_type="text/javascript")

    @app.post("/block/{step}")
    async def post(step: int, request: Request):
        auth = request.headers.get("authorization", "")
        if not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", auth):
            raise HTTPException(403)
        if not 0 <= step <= 10:
            raise HTTPException(422)
        idempotency_key = request.headers.get("idempotency-key", "")
        if idempotency_key and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", idempotency_key):
            raise HTTPException(422)
        buf = bytearray()
        async for part in request.stream():
            if len(buf) + len(part) > 8192:
                raise HTTPException(413)
            buf.extend(part)
        try:
            payload = json.loads(buf) if step else None
        except (ValueError, RecursionError):
            raise HTTPException(422) from None
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(
            submit, path, auth[7:], step or None, payload, idempotency_key or None)

    return app

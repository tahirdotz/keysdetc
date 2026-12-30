"""Run the baseline evaluation and return the result as plain data.

Separated from the command line so that the same numbers can be printed to a
screen and written into an experiment snapshot without any chance of the two
disagreeing. Everything returned here is JSON-serialisable.
"""
from __future__ import annotations

import math
from typing import Optional, Sequence

from ..common.manhattan import ManhattanModel, equal_error_rate
from .dataset import Window, split_by_day

MIN_TRAIN_WINDOWS = 10


def _n(x: float) -> Optional[float]:
    """NaN is not valid JSON; None says 'could not be measured'."""
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x


def evaluate(windows: Sequence[Window], *, train_fraction: float = 0.7,
             min_train_windows: int = MIN_TRAIN_WINDOWS,
             with_models: bool = False, model_type: type[ManhattanModel] = ManhattanModel):
    """Returns the result dict, or (result, models) when with_models is set.

    The models are kept out of the dict so that everything returned by default
    is JSON-serialisable and can be written straight into a snapshot.
    """
    """Train one model per person on their early days, test on their later days.

    Impostor scores for a person come from *other people's test windows only*.
    Their training windows are deliberately excluded: those shaped no model here,
    but using them would make the impostor set depend on how much each person
    happened to type, which is not a property of the detector.
    """
    by_user: dict[str, list[Window]] = {}
    for w in windows:
        by_user.setdefault(w.user, []).append(w)

    models: dict[str, ManhattanModel] = {}
    trains: dict[str, list[Window]] = {}
    tests: dict[str, list[Window]] = {}
    skipped: dict[str, str] = {}
    for user, uws in sorted(by_user.items()):
        tr, te = split_by_day(uws, train_fraction)
        if len(tr) < min_train_windows:
            skipped[user] = f"only {len(tr)} training windows (need {min_train_windows})"
        elif not te:
            skipped[user] = f"only {len({w.day for w in uws})} day(s), nothing left to test on"
        else:
            models[user] = model_type.train([w.vector for w in tr])
            trains[user] = tr
            tests[user] = te

    result: dict = {
        "n_people_total": len(by_user),
        "n_people_evaluated": len(models),
        "skipped": skipped,
        "per_user": {},
        "pooled": None,
        "usable": len(models) >= 2,
    }
    if len(models) < 2:
        return (result, models) if with_models else result

    all_gen: list[float] = []
    all_imp: list[float] = []
    per_user_eers: list[float] = []
    for user, model in sorted(models.items()):
        gen = [s for s in (model.score(w.vector) for w in tests[user]) if s is not None]
        imp = [s for other, tws in tests.items() if other != user
               for s in (model.score(w.vector) for w in tws) if s is not None]
        eer, thr = equal_error_rate(gen, imp)
        per_user_eers.append(eer)
        all_gen += gen
        all_imp += imp
        result["per_user"][user] = {
            "train_windows": model.n_train,
            "test_windows_scored": len(gen),
            "impostor_windows_scored": len(imp),
            "usable_features": model.n_usable,
            "train_days": sorted({w.day for w in trains[user]}),
            "test_days": sorted({w.day for w in tests[user]}),
            "eer": _n(eer),
            "threshold": _n(thr),
            # With a short exam the number swings wildly; say so in the data itself.
            "trustworthy": len(gen) >= 10,
        }

    pooled, pooled_thr = equal_error_rate(all_gen, all_imp)
    finite = [e for e in per_user_eers if not math.isnan(e)]
    result["pooled"] = {
        "eer": _n(pooled),
        "threshold": _n(pooled_thr),
        "mean_of_per_user_eer": _n(sum(finite) / len(finite)) if finite else None,
        "genuine_windows": len(all_gen),
        "impostor_windows": len(all_imp),
        "impostor_pairs": len(models) * (len(models) - 1),
        "confidence_95": confidence_interval(pooled, len(all_gen)),
    }
    return (result, models) if with_models else result


def evaluate_takeovers(takeover_windows: Sequence[Window], models: dict,
                       threshold: float, *, alpha: float = 0.3,
                       window_n: int = 200) -> dict:
    """Score real takeover sessions against the account owner's model.

    This is the only test in the study where a human genuinely sat at somebody
    else's keyboard, so it is reported separately from the zero-effort impostors
    and never pooled with them.

    Two numbers per session. The *window* detection rate is how often a single
    window of the intruder's typing lands above the threshold. The *session*
    result applies the same smoothing the live system uses, and records how many
    keystrokes the intruder got through before the risk crossed; a session whose
    risk never crosses is a miss, and is counted as one.
    """
    by_session: dict[int, list[Window]] = {}
    for w in takeover_windows:
        if w.takeover_id is not None:
            by_session.setdefault(w.takeover_id, []).append(w)

    sessions = []
    detected = 0
    keystrokes_to_detect: list[int] = []
    for sid, ws in sorted(by_session.items()):
        ws = sorted(ws, key=lambda w: w.started_at_ns)
        owner = ws[0].user
        model = models.get(owner)
        if model is None:
            sessions.append({"session_id": sid, "owner": owner,
                             "real_typist": ws[0].real_typist, "windows": len(ws),
                             "skipped": "the owner has no model"})
            continue
        scores = [model.score(w.vector) for w in ws]
        scored = [s for s in scores if s is not None]
        above = sum(1 for s in scored if s > threshold)

        risk = None
        crossed_at = None
        for i, s in enumerate(scores, start=1):
            if s is None:
                continue
            risk = s if risk is None else alpha * s + (1 - alpha) * risk
            if crossed_at is None and risk > threshold:
                crossed_at = i
        if crossed_at is not None:
            detected += 1
            keystrokes_to_detect.append(crossed_at * window_n)
        sessions.append({
            "session_id": sid, "owner": owner, "real_typist": ws[0].real_typist,
            "windows": len(ws), "windows_scored": len(scored),
            "windows_above_threshold": above,
            "median_score": _n(_median(scored)) if scored else None,
            "detected": crossed_at is not None,
            "windows_to_detection": crossed_at,
            "keystrokes_to_detection": crossed_at * window_n if crossed_at else None,
        })

    usable = [s for s in sessions if "skipped" not in s]
    return {
        "threshold": threshold,
        "window_n": window_n,
        "n_sessions": len(sessions),
        "n_sessions_scored": len(usable),
        "n_detected": detected,
        "detection_rate": (detected / len(usable)) if usable else None,
        "median_keystrokes_to_detection": _n(_median(keystrokes_to_detect))
        if keystrokes_to_detect else None,
        "sessions": sessions,
    }


def _median(xs: Sequence[float]) -> float:
    xs = sorted(xs)
    n = len(xs)
    if n == 0:
        return math.nan
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def confidence_interval(p: float, n: int) -> Optional[dict]:
    """Normal-approximation 95% interval for an error rate.

    Included in every exported result on purpose. An EER printed without its
    uncertainty invites a reader to believe a number measured on 29 windows.
    """
    if n <= 0 or p is None or math.isnan(p):
        return None
    se = math.sqrt(max(p * (1 - p), 0.0) / n)
    return {"low": max(0.0, p - 1.96 * se), "high": min(1.0, p + 1.96 * se),
            "standard_error": se, "n": n}

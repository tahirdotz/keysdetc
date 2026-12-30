"""keysdetc-analyze

  keysdetc-analyze summary  [--window 100]   what data exists, and is it enough?
  keysdetc-analyze baseline [--window 100]   train the Manhattan baseline, report EER
  keysdetc-analyze compare                  compare V1 and V2 on shuffled timings
  keysdetc-analyze snapshot NAME             freeze this experiment for the paper
  keysdetc-analyze takeover ...              record an impostor test (B typed on A's laptop)
  keysdetc-analyze takeovers                 list the impostor tests recorded so far
  keysdetc-analyze golden   FILE             regenerate the golden feature file

Reads the server database (KEYSDETC_DATABASE_URL, or --database-url).
Only the takeover command changes the source database.
"""
from __future__ import annotations

import argparse
import math
import os
import sys
from collections import Counter
from pathlib import Path

from ..common.features import FEATURE_VERSION, N_FEATURES, feature_names
from .dataset import load_windows, split_by_day
from .evaluate import evaluate, evaluate_takeovers

MIN_DAYS_FOR_SPLIT = 3


def _fmt(x: float, nd: int = 1) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{nd}f}"


def _load(args):
    return load_windows(args.database_url, args.window, tz_offset_hours=args.tz_offset,
                        categories=args.category or None)


def cmd_summary(args) -> int:
    ws = _load(args)
    if not ws:
        print("No windows. Either no data has been collected, or every person has "
              f"fewer than {args.window} records in a single day+category+layout.")
        return 1
    print(f"feature version {FEATURE_VERSION}, {N_FEATURES} features, "
          f"window = {args.window} records\n")
    by_user: dict[str, list] = {}
    for w in ws:
        by_user.setdefault(w.user, []).append(w)
    print(f"{'person':<18}{'windows':>8}{'days':>6}{'cats':>6}   split (train/test days)")
    for user, uws in sorted(by_user.items()):
        days = sorted({w.day for w in uws})
        cats = {w.category for w in uws}
        tr, te = split_by_day(uws)
        note = "" if len(days) >= MIN_DAYS_FOR_SPLIT else "   <- too few days to test on"
        print(f"{user:<18}{len(uws):>8}{len(days):>6}{len(cats):>6}   "
              f"{len({w.day for w in tr})}/{len({w.day for w in te})}{note}")
    print(f"\ntotal {len(ws)} windows from {len(by_user)} people")

    cat = Counter(w.category for w in ws)
    print("by category: " + ", ".join(f"{k}={v}" for k, v in cat.most_common()))
    lay = Counter(w.layout for w in ws)
    print("by layout:   " + ", ".join(f"{k}={v}" for k, v in lay.most_common()))

    # How many features are actually measurable at this window size? A feature
    # that is NaN in most windows cannot help any detector.
    names = feature_names()
    filled = [sum(1 for w in ws if not math.isnan(w.vector[i])) for i in range(N_FEATURES)]
    good = sum(1 for f in filled if f >= 0.8 * len(ws))
    print(f"\nfeatures present in >=80% of windows: {good} of {N_FEATURES}")
    worst = sorted(range(N_FEATURES), key=lambda i: filled[i])[:5]
    print("rarest: " + ", ".join(f"{names[i]} ({100*filled[i]//len(ws)}%)" for i in worst))
    return 0


def _print_evaluation(r: dict, window_n: int) -> None:
    print(f"Scaled Manhattan baseline, window = {window_n} records, "
          f"feature version {FEATURE_VERSION}")
    print("EER = equal error rate: lower is better, 50% = useless, 0% = perfect.\n")
    print(f"{'person':<18}{'train':>7}{'test':>6}{'feats':>7}{'EER %':>8}   impostor windows")
    for user, u in sorted(r["per_user"].items()):
        flag = "" if u["trustworthy"] else "   <- too few test windows to believe"
        print(f"{user:<18}{u['train_windows']:>7}{u['test_windows_scored']:>6}"
              f"{u['usable_features']:>7}{_fmt(100 * u['eer']):>8}"
              f"   {u['impostor_windows_scored']}{flag}")
    p = r["pooled"]
    print(f"\npooled EER {_fmt(100 * p['eer'])}%  (threshold {_fmt(p['threshold'], 3)}), "
          f"mean of per-person EER {_fmt(100 * p['mean_of_per_user_eer'])}%")
    ci = p["confidence_95"]
    if ci:
        print(f"95% confidence: the true value is between {_fmt(100*ci['low'])}% "
              f"and {_fmt(100*ci['high'])}%  (measured on {ci['n']} genuine windows)")
    print(f"scored {p['genuine_windows']} genuine and {p['impostor_windows']} impostor "
          f"windows from {r['n_people_evaluated']} people ({p['impostor_pairs']} pairs)")
    for user, why in sorted(r["skipped"].items()):
        print(f"  skipped {user}: {why}")
    if r["n_people_evaluated"] < 10:
        print("\nWARNING: with this few people the EER is a rough indication only. "
              "Each person is compared against a handful of impostors, so one "
              "unusual typist moves the number a lot. Do not publish it.")


def _print_takeovers(tk: dict) -> None:
    print(f"\n--- real takeover sessions (threshold {tk['threshold']:.3f}) ---")
    print(f"{'id':>3}  {'account':<16}{'typed by':<16}{'windows':>8}{'flagged':>9}"
          f"{'caught':>8}{'keys':>8}")
    for s in tk["sessions"]:
        if "skipped" in s:
            print(f"{s['session_id']:>3}  {s['owner']:<16}{s['real_typist'] or '?':<16}"
                  f"   skipped: {s['skipped']}")
            continue
        print(f"{s['session_id']:>3}  {s['owner']:<16}{(s['real_typist'] or '?'):<16}"
              f"{s['windows']:>8}{s['windows_above_threshold']:>9}"
              f"{('YES' if s['detected'] else 'no'):>8}"
              f"{(s['keystrokes_to_detection'] or '-'):>8}")
    if tk["n_sessions_scored"]:
        rate = tk["detection_rate"]
        med = tk["median_keystrokes_to_detection"]
        print(f"\ncaught {tk['n_detected']} of {tk['n_sessions_scored']} sessions "
              f"({100 * rate:.0f}%)"
              + (f", median {med:.0f} keystrokes before the alert" if med else ""))


def cmd_baseline(args) -> int:
    ws = _load(args)
    if not ws:
        print("No windows to work with.")
        return 1
    r, models = evaluate(ws, with_models=True)
    if not r["usable"]:
        print(f"Only {r['n_people_evaluated']} person(s) have enough data to train "
              f"and test. Impostor testing needs at least 2.")
        for user, why in sorted(r["skipped"].items()):
            print(f"  {user}: {why}")
        return 1
    _print_evaluation(r, args.window)

    tk_windows = load_windows(args.database_url, args.window,
                              tz_offset_hours=args.tz_offset, takeovers_only=True)
    if tk_windows:
        tk = evaluate_takeovers(tk_windows, models, r["pooled"]["threshold"],
                                window_n=args.window)
        _print_takeovers(tk)
    else:
        print("\nNo takeover sessions recorded yet. Run one, then "
              "'./keysdetc.sh took OWNER IMPOSTOR'.")
    return 0


def cmd_snapshot(args) -> int:
    """Freeze everything this experiment needs for the paper."""
    from .export import snapshot
    out = Path(args.out) / args.name
    if out.exists() and any(out.iterdir()):
        print(f"{out} already exists and is not empty. Choose another name.", file=sys.stderr)
        return 2
    print(f"Writing snapshot to {out} ...")
    res = snapshot(args.database_url, out, args.name, tz_offset_hours=args.tz_offset)
    m, c = res["manifest"], res["manifest"]["collection"]
    print(f"\n  people            {c['people']}")
    print(f"  keystrokes        {c['total_keystrokes']:,}")
    print(f"  recording format  {c['keystrokes_by_recording_format']}")
    print(f"  feature version   {m['feature_version']} ({m['n_features']} features)")
    print(f"  windows written   {m['windows_written']}")
    for size, mm in sorted(res["metrics"]["by_window_size"].items(), key=lambda kv: int(kv[0])):
        p = mm.get("pooled")
        eer = f"{100*p['eer']:.1f}%" if p and p["eer"] is not None else "not measurable"
        print(f"  N={size:<4} {mm['n_windows']:>5} windows   pooled EER {eer}")
    print(f"\nDone. Keep this folder. See {out / 'README.txt'}.")
    return 0


def cmd_takeover(args) -> int:
    """Record that somebody else typed on a person's laptop for a while."""
    from .takeover import record, undo
    if args.undo is not None:
        n = undo(args.database_url, args.undo)
        print(f"removed session {args.undo}; {n} burst(s) released back into training")
        return 0
    if args.owner is None or args.impostor is None:
        print("--owner and --impostor are required.\n\nExample:\n  keysdetc-analyze "
              "takeover --owner P1 --impostor P4 --last 20", file=sys.stderr)
        return 2
    if args.last is None and not (args.start and args.end):
        print("give either --last MINUTES or both --start and --end.", file=sys.stderr)
        return 2
    try:
        r = record(args.database_url, args.owner, args.impostor, args.start, args.end,
                   last_minutes=args.last, tz_offset_hours=args.tz_offset,
                   notes=args.notes or "", dry_run=args.dry_run)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    what = "would mark" if args.dry_run else "marked"
    when = (f"in the last {args.last} minutes" if args.last
            else f"{args.start} to {args.end} (local time)")
    print(f"{args.impostor} typed on {args.owner}'s laptop, {when}")
    print(f"{what} {r.bursts_marked} burst(s), {r.keys_marked} keystrokes")
    if r.bursts_marked:
        print(f"the typing it matched runs {r.first_typed_local} to {r.last_typed_local} "
              f"(laptop clock). Check that this is the session and nothing before it.")
    if r.bursts_marked == 0:
        print("\nNOTHING FOUND. Nothing was recorded. Most likely the laptop has not "
              "uploaded yet (it sends every 3 minutes) - wait and run it again with a "
              "bigger number of minutes.")
    elif r.keys_marked < 100:
        print(f"\nOnly {r.keys_marked} keystrokes: less than a 10-minute session should "
              f"produce. Session {r.session_id} was recorded anyway; remove it with "
              f"--undo {r.session_id} if that looks wrong.")
    elif not args.dry_run:
        print(f"session id {r.session_id}. This typing is now excluded from "
              f"{args.owner}'s training and kept as a labelled attack.")
    return 0


def cmd_takeovers(args) -> int:
    from .takeover import listing
    rows = listing(args.database_url, args.tz_offset)
    if not rows:
        print("No impostor tests recorded yet.")
        return 0
    print(f"{'id':>3}  {'owner':<16}{'impostor':<16}{'when (local)':<28}"
          f"{'min':>5}{'bursts':>8}{'keys':>8}")
    for r in rows:
        mark = "" if r["impostor_enrolled"] else "  (impostor not enrolled)"
        print(f"{r['id']:>3}  {r['owner']:<16}{r['impostor']:<16}"
              f"{r['start_local'] + ' - ' + r['end_local'][-5:]:<28}"
              f"{r['minutes']:>5}{r['bursts']:>8}{r['keys']:>8}{mark}")
        if r["notes"]:
            print(f"      {r['notes']}")
    print(f"\n{len(rows)} session(s), "
          f"{sum(r['keys'] for r in rows)} keystrokes of real attack data")
    return 0


def cmd_golden(args) -> int:
    """Rewrite the golden feature file from the simulated typist."""
    import json
    from .golden import build_golden
    data = build_golden()
    Path(args.file).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    print(f"wrote {args.file}: {len(data['cases'])} cases, "
          f"feature version {data['feature_version']}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="keysdetc-analyze", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--database-url", default=os.environ.get("KEYSDETC_DATABASE_URL", ""))
    p.add_argument("--window", type=int, default=100, help="records per window (50/100/200)")
    p.add_argument("--tz-offset", type=float,
                   default=float(os.environ.get("KEYSDETC_TZ_OFFSET_HOURS", "6")))
    p.add_argument("--category", action="append", metavar="NAME",
                   help="only this application category; repeat for several")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("summary")
    sub.add_parser("baseline")
    cmp = sub.add_parser("compare", help="compare both models at 50, 100 and 200 records")
    cmp.add_argument("--out", default="comparisons", help="parent folder for new result files")
    cmp.add_argument("--every-minutes", type=int, metavar="N",
                     help="repeat every N minutes while running (default: once)")
    sn = sub.add_parser("snapshot")
    sn.add_argument("name", help="a short label, e.g. phaseA-bag")
    sn.add_argument("--out", default="exports", help="parent folder (default: exports)")
    tk = sub.add_parser("takeover")
    tk.add_argument("--owner", help="code of the person whose laptop it was")
    tk.add_argument("--impostor", help="code of the person who really typed")
    tk.add_argument("--last", type=int, metavar="MINUTES",
                    help="everything that arrived from the owner in the last N minutes")
    tk.add_argument("--start", help='instead of --last: local time, e.g. "2026-12-10 14:30"')
    tk.add_argument("--end", help='instead of --last: local time, e.g. "2026-12-10 14:40"')
    tk.add_argument("--notes", help="anything worth remembering about the session")
    tk.add_argument("--dry-run", action="store_true",
                    help="show what would be marked, change nothing")
    tk.add_argument("--undo", type=int, metavar="ID",
                    help="remove a recorded session and release its typing")
    sub.add_parser("takeovers")
    g = sub.add_parser("golden")
    g.add_argument("file")
    args = p.parse_args(argv)

    if args.cmd != "golden" and not args.database_url:
        print("Set KEYSDETC_DATABASE_URL or pass --database-url.", file=sys.stderr)
        return 2
    if args.cmd == "compare":
        from sqlalchemy.exc import SQLAlchemyError
        from .compare import run
        if args.every_minutes is not None and args.every_minutes <= 0:
            p.error("--every-minutes must be a positive number")
        try:
            return run(args)
        except KeyboardInterrupt:
            return 130
        except (SQLAlchemyError, OSError, ValueError) as exc:
            print(f"Comparison failed ({type(exc).__name__}). Check the read-only "
                  "database connection and results folder.", file=sys.stderr)
            return 1
    return {"summary": cmd_summary, "baseline": cmd_baseline, "snapshot": cmd_snapshot,
            "takeover": cmd_takeover, "takeovers": cmd_takeovers,
            "golden": cmd_golden}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())

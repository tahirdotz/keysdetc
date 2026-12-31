"""Group outcomes by model, retaining incomplete trials and abstention counts."""
import csv
import json
from collections import defaultdict
from statistics import median

from .service import PHASES, transaction


def summary(path, stream):
    groups = defaultdict(lambda: defaultdict(list))
    with transaction(path) as db:
        for session, phase, step, raw in db.execute("""
                SELECT t.id,phase,step,results FROM tickets t JOIN blocks b ON t.id=b.ticket
                WHERE results IS NOT NULL ORDER BY t.id,step"""):
            for name, result in json.loads(raw).items():
                groups[name][phase, session].append((step, result["flag"]))
    writer = csv.writer(stream)
    writer.writerow(["model", "genuine_scored", "impostor_scored", "abstentions",
                     "FAR", "FRR", "HTER", "complete_impostor_sessions", "sessions_flagged",
                     "median_first_block_if_flagged", "incomplete_sessions"])
    for name, sessions in groups.items():
        flags = {"genuine": [], "impostor": []}
        abstain = complete = incomplete = 0
        first = []
        for (phase, _), events in sessions.items():
            for _, flag in events:
                if flag is None:
                    abstain += 1
                else:
                    flags[phase].append(flag)
            if len(events) < PHASES[phase]:
                incomplete += 1
            elif phase == "impostor":
                complete += 1
                hit = next((step for step, flag in events if flag), None)
                if hit is not None:
                    first.append(hit)
        g, i = flags["genuine"], flags["impostor"]
        far = i.count(False) / len(i) if i else None
        frr = g.count(True) / len(g) if g else None
        writer.writerow([name, len(g), len(i), abstain, far, frr,
                         (far + frr)/2 if g and i else None, complete, len(first),
                         median(first) if first else None, incomplete])

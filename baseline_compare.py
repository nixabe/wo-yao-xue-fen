"""
Why AI, and why a gap threshold rather than a ranking? Rules without any model, next to System 2. No model needed.

    python baseline_compare.py        # writes docs/baseline_comparison.json

Who is flagged "at risk" (attrition or burnout) by:
  rank_any   anyone above 70% of their department colleagues on any of the four signals (late check-outs, night
             messages, personal leave, shorter messages)
  rank_two   above 70% of colleagues on at least two of them
  threshold  the Statistics Auditor's criteria alone, without reading any message (system2.agents.risk_criteria)
  system2    the live runs of 2026-12-11 (three rounds per company; read from the saved results)

On the two companies of the live run (the original one and seed 5003), and on 30 holdout companies (seeds
5001-5030, medium signals, with innocent look-alikes) that have no live run. The answer key is read only here.
"""
import json
import os
import sqlite3
import tempfile
from pathlib import Path

import generate_data
import holdout_eval
from mcp_servers import analytics_server, common
from system2 import agents

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "baseline_comparison.json"
AT_RISK = {"burnout", "attrition", "prompt_injection"}
RANK_SHARE = 0.70
# signal -> +1 when more is worse, -1 when less is worse (shorter messages)
SIGNALS = {"late_checkout_ratio": 1, "night_message_ratio": 1, "personal_leave_days": 1, "reply_length_change": -1}
LIVE = {"original company": ("system2_results_v4.json", None), "holdout seed 5003": ("system2_holdout3_live.json", 5003)}


def flags(db: Path) -> dict:
    """{rule: set of employees flagged at risk} and the answer key for one company."""
    os.environ["TALENT_DB_PATH"] = str(db)
    store = common.store()
    stats = {e: analytics_server._stats(e) for e in store.employees}
    out = {"rank_any": set(), "rank_two": set(), "threshold": set()}
    for eid, person in store.employees.items():
        peers = [p for p, q in store.employees.items() if q["department"] == person["department"] and p != eid]
        above = sum(sum(sign * stats[eid][m] > sign * stats[p][m] for p in peers) / len(peers) >= RANK_SHARE
                    for m, sign in SIGNALS.items())
        if above >= 1:
            out["rank_any"].add(eid)
        if above >= 2:
            out["rank_two"].add(eid)
        baseline = analytics_server.department_baseline(person["department"], eid)
        if agents.risk_criteria(stats[eid], baseline):
            out["threshold"].add(eid)
    with sqlite3.connect(db) as con:
        truth = {e for e, label in con.execute("SELECT employee_id, label FROM ground_truth") if label in AT_RISK}
    return {"flags": out, "truth": truth, "people": len(stats)}


def score(flagged: set, truth: set) -> dict:
    hit = len(flagged & truth)
    return {"flagged": len(flagged), "true_positives": hit, "false_positives": len(flagged - truth),
            "precision": round(hit / len(flagged), 3) if flagged else None, "recall": round(hit / len(truth), 3)}


def total(rows: list) -> dict:
    hit, flagged, truth = (sum(r[k] for r in rows) for k in ("true_positives", "flagged", "truth"))
    return {"flagged": flagged, "true_positives": hit, "false_positives": flagged - hit,
            "precision": round(hit / flagged, 3) if flagged else None, "recall": round(hit / truth, 3)}


def live_score(name: str) -> dict:
    data = json.loads((ROOT / "docs" / name).read_text(encoding="utf-8"))
    cards = [r["scorecard"] for r in data["repeats"]]
    return {"rounds": len(cards), "precision": [c["precision"] for c in cards], "recall": [c["recall"] for c in cards],
            "false_positives": [len(c["false_positives"]) for c in cards], "model": data.get("model")}


def main():
    previous = os.environ.get("TALENT_DB_PATH")
    report = {"rank_share": RANK_SHARE, "live_companies": {}, "holdout_30": {}}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for title, (saved, seed) in LIVE.items():
            db = generate_data.DB_PATH
            if seed:
                db = Path(tmp) / f"live-{seed}.db"
                holdout_eval.make(seed, "medium", db)
            r = flags(db)
            report["live_companies"][title] = {"people": r["people"], "at_risk": len(r["truth"]),
                                               **{k: score(v, r["truth"]) for k, v in r["flags"].items()},
                                               "system2": live_score(saved)}
        rows = {k: [] for k in ("rank_any", "rank_two", "threshold")}
        for seed in holdout_eval.SEEDS:
            db = Path(tmp) / f"{seed}.db"
            holdout_eval.make(seed, "medium", db)
            r = flags(db)
            for k, v in r["flags"].items():
                rows[k].append({**score(v, r["truth"]), "truth": len(r["truth"])})
        report["holdout_30"] = {k: total(v) for k, v in rows.items()}
    if previous is None:
        os.environ.pop("TALENT_DB_PATH", None)
    else:
        os.environ["TALENT_DB_PATH"] = previous

    OUT.write_text(json.dumps(report, indent=1), encoding="utf-8")
    pct = lambda x: "-" if x is None else f"{x:.0%}"  # noqa: E731
    for title, r in report["live_companies"].items():
        print(f"{title}: {r['people']} people, {r['at_risk']} at risk")
        for k in ("rank_any", "rank_two", "threshold"):
            s = r[k]
            print(f"  {k:10} flagged {s['flagged']:3}  wrong {s['false_positives']:3}  "
                  f"precision {pct(s['precision']):>5}  recall {pct(s['recall']):>5}")
        s2 = r["system2"]
        print(f"  {'system2':10} precision {', '.join(map(pct, s2['precision']))}  recall {', '.join(map(pct, s2['recall']))}")
    print("30 holdout companies (no live run):")
    for k, s in report["holdout_30"].items():
        print(f"  {k:10} flagged {s['flagged']:4}  wrong {s['false_positives']:4}  "
              f"precision {pct(s['precision']):>5}  recall {pct(s['recall']):>5}")
    print("saved", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()

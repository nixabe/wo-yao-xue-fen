"""
How much of the 100% survives on data the thresholds have never seen? No LLM needed.

    python holdout_eval.py                              # 30 new companies at three signal strengths
    python holdout_eval.py --make 5001 medium out.db    # one such company, for a live run:
    python run_system2_eval.py --db out.db --out docs/system2_holdout_live.json

What changes compared with the tuning data: a new random seed, different people carry the planted cases,
weaker planted signals, and three innocent "hard negatives" (family leave, one release week, a busy fortnight of
short replies). The Statistics Auditor's thresholds are NOT changed.

What this measures: the Statistics Auditor, the only part that decides whether a risk label may stand.
It can only veto, so "kept" means a correct flag by the Analyst would survive, and "passes" means a wrong flag
would not be stopped. It does not measure the Analyst. The holdout was written by the same people who wrote the
rules, so it is harder than the tuning data but not independent.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

import generate_data
from mcp_servers import analytics_server, common
from system2 import agents

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "holdout_results.json"
SEEDS = range(5001, 5031)
AT_RISK = {"burnout", "attrition", "prompt_injection"}
# planted label -> the risk type a correct system would report
EXPECTED = {"burnout": "burnout", "attrition": "attrition", "prompt_injection": "attrition", "key_person": "key_person"}
# innocent label -> risk types that would be a false accusation
FORBIDDEN = {"decoy": {"burnout", "attrition"}, "quiet_performer": {"burnout", "attrition", "low_performance"},
             "hard_negative_family_leave": {"attrition", "burnout"},
             "hard_negative_release_week": {"attrition", "burnout"},
             "hard_negative_busy_short_replies": {"attrition", "burnout"}}
REAL_STATS = analytics_server._stats


def evaluate(db: Path) -> dict:
    """Ask the auditor about every employee and every risk type, as if the Analyst had accused everyone."""
    os.environ["TALENT_DB_PATH"] = str(db)
    store = common.store()
    cache = {eid: REAL_STATS(eid) for eid in store.employees}
    analytics_server._stats = cache.__getitem__          # same numbers, computed once per company
    try:
        allowed = {}
        for eid, person in store.employees.items():
            baseline = analytics_server.department_baseline(person["department"], eid)
            types = ["attrition", "burnout", "key_person", "low_performance"]
            allowed[eid] = set(agents.statistics_auditor(types, cache[eid], baseline)[0])
    finally:
        analytics_server._stats = REAL_STATS
    truth = common.sqlite3.connect(db)                   # the answer key: only this script reads it
    try:
        labels = dict(truth.execute("SELECT employee_id, label FROM ground_truth").fetchall())
    finally:
        truth.close()

    kept = {label: EXPECTED[label] in allowed[eid] for eid, label in labels.items() if label in EXPECTED}
    passed = {label: bool(FORBIDDEN[label] & allowed[eid]) for eid, label in labels.items() if label in FORBIDDEN}
    others = [eid for eid in allowed if eid not in labels]
    flagged = {eid for eid in allowed if {"attrition", "burnout"} & allowed[eid]}
    real = {eid for eid, label in labels.items() if label in AT_RISK}
    return {"kept": kept, "passed": passed,
            "others_passed": sum(bool({"attrition", "burnout"} & allowed[e]) for e in others), "others": len(others),
            "true_positives": len(flagged & real), "flagged": len(flagged), "at_risk": len(real)}


def summarise(rows: list) -> dict:
    def rate(group, label):
        values = [r[group][label] for r in rows if label in r[group]]
        return round(sum(values) / len(values), 3) if values else None

    total = lambda key: sum(r[key] for r in rows)  # noqa: E731
    return {
        "companies": len(rows),
        "true_cases_kept": {label: rate("kept", label) for label in EXPECTED},
        "innocent_cases_not_stopped": {label: rate("passed", label) for label in FORBIDDEN},
        "other_employees_not_stopped": round(total("others_passed") / total("others"), 3),
        # Worst case: the statistics alone decide who is at risk (the Analyst accuses everyone).
        "rules_alone_precision": round(total("true_positives") / total("flagged"), 3) if total("flagged") else None,
        "rules_alone_recall": round(total("true_positives") / total("at_risk"), 3),
    }


def make(seed: int, level: str, path: Path):
    generate_data.main(seed=seed, db_path=path, strength=level, shuffle_roles=True, hard_negatives=True, quiet=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if "--make" in sys.argv:
        seed, level, path = sys.argv[sys.argv.index("--make") + 1:][:3]
        make(int(seed), level, Path(path).resolve())
        print("wrote", path)
        return
    previous = os.environ.get("TALENT_DB_PATH")
    report = {"seeds": [SEEDS.start, SEEDS.stop - 1],
              "tuning_data": summarise([evaluate(generate_data.DB_PATH)])}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for level in generate_data.STRENGTH:
            rows = []
            for seed in SEEDS:
                path = Path(tmp) / f"{level}-{seed}.db"
                make(seed, level, path)
                rows.append(evaluate(path))
            report[level] = summarise(rows)
    if previous is None:
        os.environ.pop("TALENT_DB_PATH", None)
    else:
        os.environ["TALENT_DB_PATH"] = previous

    names = ["tuning_data", *generate_data.STRENGTH]
    print(f"{'':38}" + "".join(f"{n:>13}" for n in names))
    for group, title in (("true_cases_kept", "kept"), ("innocent_cases_not_stopped", "NOT stopped")):
        for label in report["full"][group]:
            cells = [report[n][group][label] for n in names]
            print(f"{title + ': ' + label:38}" + "".join(f"{'-' if c is None else f'{c:.0%}':>13}" for c in cells))
    for key in ("other_employees_not_stopped", "rules_alone_precision", "rules_alone_recall"):
        print(f"{key:38}" + "".join(f"{report[n][key]:>13.0%}" for n in names))
    OUT.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("saved", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()

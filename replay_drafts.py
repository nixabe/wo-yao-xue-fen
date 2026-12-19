"""
Audit the saved Analyst drafts again with the current auditors. No generative model is needed.

    python replay_drafts.py                       # Clef-Flash judges (CLEF_BASE_URL, CLEF_API_KEY)
    python replay_drafts.py --judge none          # code checks only: every sentence that passes them is "unchecked"

The drafts are the raw Analyst replies stored in the live result files of 2026-12-04 and 12-05. They were written with
the old prompt, so this measures the auditors and the way the runs are combined, not the Analyst. The rules were
changed after reading these same runs: the numbers say that the changes do what they were built for, not how the
system does on new data. Result: docs/replay_drafts_results.json.
"""
import argparse
import asyncio
import json
import os
import tempfile
from pathlib import Path

import analysis
import holdout_eval
from run_system2_eval import stability
from system2 import agents as A
from system2 import coordinator
from system2.hub import ToolHub

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "replay_drafts_results.json"
# saved live run -> the company it was run on (None: data/company.db, otherwise the holdout seed)
RUNS = {"system2_results_v2.json": None, "system2_results_v3.json": None,
        "system2_holdout_live.json": 5001, "system2_holdout2_live.json": 5002}


class NoJudge:
    name = "none (code checks only)"

    def verdicts(self, items, facts, context):
        return [{"supported": None, "problem": "", "stated": False} for _ in items]


async def replay(saved: dict, db: Path, judge) -> list:
    os.environ["TALENT_DB_PATH"] = str(db)
    tables = analysis.load_tables(db)
    employees = tables["employees"]
    rounds = []
    async with ToolHub() as hub:
        for entry in saved["repeats"]:
            departments = {}
            for name, result in entry["departments"].items():
                ids = employees[employees.department == name].employee_id.tolist()
                _, stats, baselines, context = await A.build_context(hub, ids)
                drafts = [d for d in (A.parse_draft(raw, set(ids))[0] for raw in result["raw"]) if d]
                audited = await coordinator._audit(hub, None, drafts, stats, baselines, context, A.BASE_SEED, judge)
                departments[name] = {"employees": A.consistency_checker(audited, stats, baselines)}
            card = analysis.scorecard(tables, departments)
            before = entry.get("scorecard", {})
            rounds.append({"departments": departments, "scorecard": card,
                           "then": {k: before.get(k) for k in ("precision", "recall", "false_positives", "missed")}})
    return rounds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--judge", choices=["clef-flash", "none"], default="clef-flash")
    args = parser.parse_args()
    if args.judge == "clef-flash":
        from system2.clef import ClefJudge
        judge = ClefJudge()
    else:
        judge = NoJudge()

    previous = os.environ.get("TALENT_DB_PATH")
    report = {"judge": judge.name, "runs": {}}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for name, seed in RUNS.items():
            db = ROOT / "data" / "company.db"
            if seed:
                db = Path(tmp) / f"{seed}.db"
                holdout_eval.make(seed, "medium", db)
            saved = json.loads((ROOT / "docs" / name).read_text(encoding="utf-8"))
            rounds = asyncio.run(replay(saved, db, judge))
            then = stability(saved["repeats"])
            now = stability(rounds)
            report["runs"][name] = {
                "then": {"flag_agreement": then["flag_agreement"], "precision": then["precision"],
                         "recall": then["recall"], "rounds": [r["then"] for r in rounds]},
                "now": {"flag_agreement": now["flag_agreement"], "precision": now["precision"], "recall": now["recall"],
                        "moved": now["flagged_in_some_repeats"],
                        "rounds": [{k: r["scorecard"][k] for k in ("precision", "recall", "false_positives", "missed")}
                                   | {"uncertain": [i["employee_id"] for d in r["departments"].values()
                                                    for i in d["employees"] if i["status"] == "uncertain"],
                                      "sentences_shown": sum(len(i["claims"]) for d in r["departments"].values()
                                                             for i in d["employees"]),
                                      "sentences_rejected_by_judge": sum(
                                          x["auditor"] == "Grounding" and x["reason"].startswith("judge")
                                          for d in r["departments"].values() for i in d["employees"]
                                          for x in i["rejected"])}
                                   for r in rounds]}}
            fmt = lambda s: "-" if s is None else f"{s['min']:.0%}-{s['max']:.0%}"  # noqa: E731
            print(f"{name:32} precision {fmt(then['precision'])} -> {fmt(now['precision'])}   "
                  f"recall {fmt(then['recall'])} -> {fmt(now['recall'])}   "
                  f"flag agreement {then['flag_agreement']} -> {now['flag_agreement']}")
    if previous is None:
        os.environ.pop("TALENT_DB_PATH", None)
    else:
        os.environ["TALENT_DB_PATH"] = previous
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()

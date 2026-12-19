"""
What the statistical pre-screen saves, and proof that it changes no result. No model needed.

    python prescreen_eval.py          # writes docs/prescreen_results.json

1. Prompt size: the Analyst's context for each department with everyone, and with only the people the
   pre-screen keeps, on the original company and the two holdout companies of the live runs.
2. Results: the saved live drafts (the same ones replay_drafts.py uses) audited twice with the code checks only,
   once with every person and once with only the kept people. Precision and recall must be the same.
"""
import asyncio
import json
import os
import tempfile
from pathlib import Path

import analysis
import holdout_eval
from replay_drafts import RUNS, NoJudge
from system2 import agents as A
from system2 import coordinator
from system2.hub import ToolHub

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "prescreen_results.json"


async def measure(db: Path, saved: dict | None) -> dict:
    os.environ["TALENT_DB_PATH"] = str(db)
    tables = analysis.load_tables(db)
    employees = tables["employees"]
    out = {"departments": {}, "rounds": []}
    async with ToolHub() as hub:
        for name in sorted(employees.department.unique()):
            ids = employees[employees.department == name].employee_id.tolist()
            kept, _ = await A.prescreen(hub, ids)
            full = len(A.ANALYST_TASK) + len((await A.build_context(hub, ids))[0])
            short = len(A.ANALYST_TASK) + len((await A.build_context(hub, kept))[0]) if kept else 0
            out["departments"][name] = {"people": len(ids), "sent_to_model": len(kept),
                                        "prompt_chars_all": full, "prompt_chars_screened": short}
        for entry in (saved or {}).get("repeats", []):
            cards = {}
            for screened in (False, True):
                departments = {}
                for name, result in entry["departments"].items():
                    ids = employees[employees.department == name].employee_id.tolist()
                    if screened:
                        ids, _ = await A.prescreen(hub, ids)
                    if not ids:
                        departments[name] = {"employees": []}
                        continue
                    _, stats, baselines, context = await A.build_context(hub, ids)
                    drafts = [{e: i for e, i in d.items() if e in ids}
                              for d in (A.parse_draft(raw, set(ids))[0] for raw in result["raw"]) if d]
                    audited = await coordinator._audit(hub, None, drafts, stats, baselines, context, A.BASE_SEED,
                                                       NoJudge())
                    departments[name] = {"employees": A.consistency_checker(audited, stats, baselines)}
                card = analysis.scorecard(tables, departments)
                cards["screened" if screened else "everyone"] = {k: card.get(k) for k in
                                                                 ("precision", "recall", "false_positives", "missed")}
            out["rounds"].append(cards)
    return out


def main():
    previous = os.environ.get("TALENT_DB_PATH")
    report = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for name, seed in RUNS.items():
            db = ROOT / "data" / "company.db"
            if seed:
                db = Path(tmp) / f"{seed}.db"
                holdout_eval.make(seed, "medium", db)
            saved = json.loads((ROOT / "docs" / name).read_text(encoding="utf-8"))
            report[name] = asyncio.run(measure(db, saved))
    if previous is None:
        os.environ.pop("TALENT_DB_PATH", None)
    else:
        os.environ["TALENT_DB_PATH"] = previous

    people = sent = before = after = 0
    same, counted = True, set()
    for name, r in report.items():
        if RUNS[name] in counted:                 # two saved runs share a company: count its prompts once
            r_departments = {}
        else:
            counted.add(RUNS[name])
            r_departments = r["departments"]
        for d in r_departments.values():
            people += d["people"]
            sent += d["sent_to_model"]
            before += d["prompt_chars_all"]
            after += d["prompt_chars_screened"]
        for cards in r["rounds"]:
            same &= cards["everyone"]["precision"] == cards["screened"]["precision"] \
                and cards["everyone"]["recall"] == cards["screened"]["recall"]
    report["summary"] = {"companies": len(counted), "people": people, "sent_to_model": sent, "prompt_chars_all": before,
                         "prompt_chars_screened": after, "prompt_reduction": round(1 - after / before, 3),
                         "precision_and_recall_unchanged": same}
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    s = report["summary"]
    print(f"people sent to the model: {s['sent_to_model']} of {s['people']}")
    print(f"prompt characters: {s['prompt_chars_all']:,} -> {s['prompt_chars_screened']:,} "
          f"({s['prompt_reduction']:.0%} smaller)")
    print(f"precision and recall unchanged in every round: {s['precision_and_recall_unchanged']}")
    print(f"saved {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

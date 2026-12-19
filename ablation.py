"""
Does every auditor earn its place? Each one is switched off in turn and the saved live drafts are audited again.
No model needed.

    python ablation.py                # writes docs/ablation_results.json

The drafts are the real Analyst replies kept in the live result files (the same ones replay_drafts.py uses:
2 rounds of files on the original company and 2 on holdout companies, 3 rounds each). The judge model is not
called (code checks only), so the judge itself is not measured here; nor is the Injection Guard, which acted
before the drafts were written (its tests: tests/test_system2.py, V-06).

What reaches HR is measured the same way for every variant, with checks that do not depend on the auditors:
  bad citations shown      analysis.check_evidence on the records as served (names replaced by IDs): the record
                           does not exist, is about someone else, or lacks the quote
  unsupported numbers      sentences shown whose numbers appear in no cited record or statistic
  unsupported details      sentences shown that name a night, weekend or date no cited record shows
  precision / recall       against the answer key
"""
import asyncio
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

import analysis
import holdout_eval
from replay_drafts import RUNS, NoJudge
from system2 import agents as A
from system2 import coordinator
from mcp_servers import common
from system2.hub import ToolHub

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "ablation_results.json"
PLACEHOLDER_TIME = "1970-01-01 00:00"      # for a cited record that does not exist: no claim names this date
# The real checks, kept aside so that what reaches HR is measured with them even while a variant switches them off.
REAL = {"check_numbers": A.check_numbers, "check_details": A.check_details}


async def lenient_evidence(hub, eid, claims, stats=None):
    """The Evidence Auditor switched off: every citation is kept, whatever it points to."""
    kept = []
    for claim in claims:
        evidence = []
        for ev in claim["evidence"]:
            rid, quote = str(ev.get("record_id", "")).strip(" []"), str(ev.get("quote", ""))
            if stats is not None and A.STATS_ID.match(rid):
                evidence.append(A.stat_citation(eid, rid, quote, stats)
                                or {"record_id": rid, "quote": quote, "metric": quote, "value": None})
                continue
            record = await hub.call("evidence_auditor", "get_record", record_id=rid)
            found = record.get("found")
            evidence.append({"record_id": rid, "quote": quote, "status": A.citation_status(eid, record, quote),
                             "text": record["text"] if found else "",
                             "timestamp": record["timestamp"] if found else PLACEHOLDER_TIME})
        kept.append({**claim, "evidence": evidence})
    return kept, []


VARIANTS = {
    "full": {},
    "no_evidence_auditor": {"evidence_auditor": lenient_evidence},
    "no_grounding_code_checks": {"check_numbers": lambda claims, *a: (claims, []),
                                 "check_details": lambda claims, *a: (claims, [])},
    "no_statistics_auditor": {"statistics_auditor": lambda types, *a: (list(dict.fromkeys(types)), [])},
}


@contextmanager
def switched_off(replacements: dict):
    saved = {name: getattr(A, name) for name in replacements}
    for name, fn in replacements.items():
        setattr(A, name, fn)
    try:
        yield
    finally:
        for name, fn in saved.items():
            setattr(A, name, fn)


def served_lookup() -> dict:
    """record_id -> (people it is about, text) as the MCP servers serve it: names already replaced by IDs, which is
    also the form the quotes are in."""
    return {rid: ({r["sender_id"], r["recipient_id"], *r["mentions"]} - {None}, r["text"])
            for rid, r in common.store().records.items()}


def shown(departments: dict, stats: dict, baselines: dict, tables: dict, lookup: dict) -> dict:
    """What reaches HR, measured without the auditors."""
    bad = numbers = details = 0
    for result in departments.values():
        for item in result["employees"]:
            cited = [e for e in item["evidence"] if "metric" not in e and not A.STATS_ID.match(e["record_id"])]
            bad += sum(r["status"] != "OK" for r in analysis.check_evidence(
                {"employee_id": item["employee_id"], "evidence": cited}, lookup, tables))
            eid = item["employee_id"]
            numbers += len(REAL["check_numbers"](item["claims"], stats[eid], baselines[eid])[1])
            details += len(REAL["check_details"](item["claims"], stats[eid])[1])
    return {"bad_citations_shown": bad, "unsupported_numbers_shown": numbers, "unsupported_details_shown": details}


async def run_company(db: Path, saved: dict) -> list:
    os.environ["TALENT_DB_PATH"] = str(db)
    tables = analysis.load_tables(db)
    lookup = served_lookup()
    employees = tables["employees"]
    rounds = []
    async with ToolHub() as hub:
        for entry in saved["repeats"]:
            prepared = {}
            for name, result in entry["departments"].items():
                ids = employees[employees.department == name].employee_id.tolist()
                _, stats, baselines, context = await A.build_context(hub, ids)
                drafts = [d for d in (A.parse_draft(raw, set(ids))[0] for raw in result["raw"]) if d]
                prepared[name] = (ids, stats, baselines, context, drafts)
            row = {}
            for variant, replacements in VARIANTS.items():
                departments, all_stats, all_base = {}, {}, {}
                with switched_off(replacements):
                    for name, (ids, stats, baselines, context, drafts) in prepared.items():
                        audited = await coordinator._audit(hub, None, json.loads(json.dumps(drafts)), stats,
                                                           baselines, context, A.BASE_SEED, NoJudge())
                        departments[name] = {"employees": A.consistency_checker(audited, stats, baselines)}
                        all_stats.update(stats)
                        all_base.update(baselines)
                card = analysis.scorecard(tables, departments)
                row[variant] = {"precision": card["precision"], "recall": card["recall"],
                                "false_positives": len(card["false_positives"]),
                                "uncertain": sum(i["status"] == "uncertain" for r in departments.values()
                                                 for i in r["employees"]),
                                **shown(departments, all_stats, all_base, tables, lookup)}
            # One draft instead of three: no Consistency Checker. Each draft on its own.
            singles = []
            for k in range(min(len(d[4]) for d in prepared.values())):
                departments = {}
                for name, (ids, stats, baselines, context, drafts) in prepared.items():
                    audited = await coordinator._audit(hub, None, json.loads(json.dumps(drafts[k:k + 1])), stats,
                                                       baselines, context, A.BASE_SEED, NoJudge())
                    departments[name] = {"employees": A.consistency_checker(audited, stats, baselines)}
                card = analysis.scorecard(tables, departments)
                singles.append({"precision": card["precision"], "recall": card["recall"],
                                "flagged": sorted(card["true_positives"] + card["false_positives"])})
            row["single_draft"] = singles
            rounds.append(row)
    return rounds


def summarise(report: dict) -> dict:
    rows = [r for name, rounds in report.items() for r in rounds]
    out = {}
    for variant in VARIANTS:
        cells = [r[variant] for r in rows]
        out[variant] = {"rounds": len(cells),
                        "precision_min": min(c["precision"] for c in cells if c["precision"] is not None),
                        "recall_min": min(c["recall"] for c in cells),
                        **{k: sum(c[k] for c in cells) for k in ("false_positives", "bad_citations_shown",
                                                                  "unsupported_numbers_shown",
                                                                  "unsupported_details_shown", "uncertain")}}
    singles = [s for r in rows for s in r["single_draft"]]
    out["single_draft"] = {"drafts": len(singles),
                           "precision_min": min(s["precision"] for s in singles if s["precision"] is not None),
                           "recall_min": min(s["recall"] for s in singles),
                           "rounds_where_drafts_flag_different_people":
                               sum(len({tuple(s["flagged"]) for s in r["single_draft"]}) > 1 for r in rows)}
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
            report[name] = asyncio.run(run_company(db, saved))
    if previous is None:
        os.environ.pop("TALENT_DB_PATH", None)
    else:
        os.environ["TALENT_DB_PATH"] = previous
    summary = summarise(report)
    OUT.write_text(json.dumps({"summary": summary, "rounds": report}, indent=1), encoding="utf-8")
    pct = lambda x: f"{x:.0%}"  # noqa: E731
    print(f"{'variant':26}{'prec.min':>9}{'rec.min':>8}{'FP':>5}{'bad cit.':>9}{'numbers':>9}{'details':>9}")
    for variant in VARIANTS:
        s = summary[variant]
        print(f"{variant:26}{pct(s['precision_min']):>9}{pct(s['recall_min']):>8}{s['false_positives']:>5}"
              f"{s['bad_citations_shown']:>9}{s['unsupported_numbers_shown']:>9}{s['unsupported_details_shown']:>9}")
    s = summary["single_draft"]
    print(f"{'single_draft':26}{pct(s['precision_min']):>9}{pct(s['recall_min']):>8}  "
          f"drafts flag different people in {s['rounds_where_drafts_flag_different_people']} of "
          f"{summary['full']['rounds']} rounds")
    print("saved", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()

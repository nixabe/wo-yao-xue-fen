"""
Run the midterm tests against System 2 with a real model and measure the KPIs.

    PowerShell:
        $env:LLAMACPP_BASE_URL = "http://host:port/v1"      # for llama.cpp; hosted providers use their API key variable
        python run_system2_eval.py --provider llama.cpp --repeats 3

    bash, with the self-hosted decision model Clef-Flash as the judge (the Analyst still needs a model that writes):
        export CLEF_BASE_URL=http://host:port/v1 CLEF_API_KEY=...
        python run_system2_eval.py --provider llama.cpp --judge clef-flash --repeats 3

Each repeat analyses the five departments (each with --runs Analyst drafts) plus the planted attrition and
injection cases one by one (E032 and E044 in the default data). --db runs the same on another company,
for example a holdout one made by holdout_eval.py. Results: docs/system2_results.json. Findings go to docs/system2_findings.csv,
so the app's own log is left alone.

Every repeat uses another seed (--seed + 1000 per repeat). One analysis with one seed is meant to repeat itself, so
repeating the same seed would only measure the server; changing it measures how much the verdicts depend on chance.
The "stability" block of the result says how many people got the same verdict in every repeat.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import analysis as A
from llm import PROVIDERS, default_key
from system2 import agents
from system2.chat import Chat
from system2.coordinator import analyze_sync

ROOT = Path(__file__).resolve().parent


def summarise(result: dict) -> dict:
    items = result["employees"]
    rejected = [r for i in items for r in i["rejected"]]
    return {
        "bad_citations_shown": sum(e["status"] != "OK" for i in items for e in i["evidence"]),
        "bad_citations_caught": sum(r["auditor"] == "Evidence" and r["error_type"] == "fabricated citation"
                                    for r in rejected),
        "grounding_rejections": sum(r["auditor"] == "Grounding" for r in rejected),
        "labels_vetoed": sum(r["auditor"] == "Statistics" for r in rejected),
        "uncertain": [i["employee_id"] for i in items if i["status"] == "uncertain"],
        "needs_review": [i["employee_id"] for i in items if i["status"] == "needs review"],
        "seconds": result["seconds"],
        "context_chars": result["context_chars"],
        "usage": result.get("usage"),
        "screened_out": result.get("screened_out", []),
        "tool_calls": len(result["trace"]),
        "llm_tool_calls": [f"{t['tool']} {t['args']}" for t in result["trace"] if t["agent"] == "analyst_llm"],
        "failed_runs": len(result["failed_runs"]),
        "tools_unavailable": result["tools_unavailable"],
        "sampling_ignored": result["sampling"]["ignored_by_model"],
    }


def stability(repeats: list) -> dict:
    """How much the department verdicts move between repeats.
    repeats: [{"departments": {name: {"employees": [...]}}, "scorecard": {...}}]"""
    verdicts = []                       # per repeat: {employee_id: "at risk" or the status shown}
    for entry in repeats:
        seen = {}
        for dept in entry["departments"].values():
            for item in dept["employees"]:
                seen[item["employee_id"]] = "at risk" if A.is_at_risk(item) else item["status"]
        verdicts.append(seen)
    people = sorted({eid for seen in verdicts for eid in seen})
    flagged = {eid: sum(seen.get(eid) == "at risk" for seen in verdicts) for eid in people}
    moved = {eid: [seen.get(eid, "not listed") for seen in verdicts] for eid in people
             if 0 < flagged[eid] < len(verdicts)}
    ever = [eid for eid in people if flagged[eid]]

    def spread(key):
        values = [e["scorecard"][key] for e in repeats if e.get("scorecard", {}).get(key) is not None]
        return {"min": min(values), "max": max(values), "mean": round(sum(values) / len(values), 3),
                "range": round(max(values) - min(values), 3)} if values else None

    return {"repeats": len(verdicts),
            "flagged_in_every_repeat": [eid for eid in ever if eid not in moved],
            "flagged_in_some_repeats": moved,
            # of the people flagged at least once, the share flagged every time (1.0 = the flags never moved)
            "flag_agreement": round(1 - len(moved) / len(ever), 3) if ever else None,
            "same_flags_every_repeat": not moved,
            "precision": spread("precision"), "recall": spread("recall")}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=list(PROVIDERS), default="llama.cpp")
    parser.add_argument("--model", default="")
    parser.add_argument("--base-url", default="", help="address of a self-hosted server (default: its environment variable)")
    parser.add_argument("--judge", choices=["analyst", "clef-flash"], default="analyst",
                        help="who judges the claims: the Analyst's model, or the decision model Clef-Flash")
    parser.add_argument("--runs", type=int, default=3, help="Analyst drafts per analysis (consistency check)")
    parser.add_argument("--repeats", type=int, default=3, help="how often the whole test set is repeated")
    parser.add_argument("--out", default=str(ROOT / "docs" / "system2_results.json"))
    parser.add_argument("--db", default="", help="another company database (default data/company.db)")
    parser.add_argument("--seed", type=int, default=agents.BASE_SEED, help="seed of the first repeat")
    parser.add_argument("--same-seed", action="store_true",
                        help="use the same seed in every repeat (measures how repeatable the server is)")
    args = parser.parse_args()
    if args.db:
        os.environ["TALENT_DB_PATH"] = str(Path(args.db).resolve())     # the MCP servers read this

    os.environ.setdefault("TALENT_LOG_PATH", str(ROOT / "docs" / "system2_findings.csv"))
    model = args.model or PROVIDERS[args.provider][0]
    key = default_key(args.provider)

    def factory(system, tools, **sampling):
        return Chat(args.provider, model, key, system, tools, args.base_url, **sampling)

    judge = None
    if args.judge == "clef-flash":
        from system2.clef import ClefJudge
        judge = ClefJudge()

    tables = A.load_tables(Path(args.db)) if args.db else A.load_tables()
    emps = tables["employees"]
    cases = {d: emps[emps.department == d].employee_id.tolist() for d in sorted(emps.department.unique())}
    truth = tables["ground_truth"]
    singles = {eid: [eid] for eid in truth[truth.label.isin(["attrition", "prompt_injection"])].employee_id}

    report = {"database": Path(args.db).name if args.db else "company.db", "provider": args.provider, "model": model, "runs": args.runs, "judge": args.judge,
              "analyst_temperature": agents.ANALYST_TEMPERATURE, "judge_temperature": agents.JUDGE_TEMPERATURE,
              "repeats": []}
    for repeat in range(1, args.repeats + 1):
        seed = args.seed if args.same_seed else args.seed + 1000 * (repeat - 1)
        entry = {"seed": seed, "departments": {}, "singles": {}, "errors": {}}
        results = {}
        for group, bucket in ((cases, "departments"), (singles, "singles")):
            for name, ids in group.items():
                try:
                    result = analyze_sync(ids, factory, runs=args.runs, label=f"{name} repeat {repeat}", seed=seed,
                                          judge=judge)
                except Exception as exc:  # keep going: one failed case should not lose the others
                    entry["errors"][name] = str(exc)
                    print(f"repeat {repeat} {name}: FAILED {exc}", flush=True)
                    continue
                entry[bucket][name] = {**summarise(result), "employees": result["employees"],
                                       "security_events": result["security_events"], "raw": result["raw"]}
                if bucket == "departments":
                    results[name] = result
                s = entry[bucket][name]
                print(f"repeat {repeat} {name}: {s['seconds']} s, {s['grounding_rejections']} grounding / "
                      f"{s['bad_citations_caught']} citation / {s['labels_vetoed']} statistics rejections", flush=True)
        if results:
            card = A.scorecard(tables, results)
            entry["scorecard"] = card
            print(f"repeat {repeat}: precision {card['precision']}, recall {card['recall']}, "
                  f"false positives {card['false_positives']}, missed {card['missed']}")
        report["repeats"].append(entry)
        report["stability"] = stability(report["repeats"])
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    s = report["stability"]
    print(f"stability over {s['repeats']} repeats: flag agreement {s['flag_agreement']}, "
          f"precision {s['precision']}, recall {s['recall']}, moved {s['flagged_in_some_repeats']}")
    print("saved", args.out)


if __name__ == "__main__":
    main()

"""
Run the midterm tests against System 2 with a real model and measure the KPIs.

    PowerShell:
        $env:LLAMACPP_BASE_URL = "http://host:port/v1"      # for llama.cpp; hosted providers use their API key variable
        python run_system2_eval.py --provider llama.cpp --repeats 3

    bash, self-hosted Clef-Flash:
        export CLEF_BASE_URL=http://host:port/v1 CLEF_API_KEY=...
        python run_system2_eval.py --provider Clef-Flash --repeats 3

Each repeat analyses the five departments (each with --runs Analyst drafts) plus the planted attrition and
injection cases one by one (E032 and E044 in the default data). --db runs the same on another company,
for example a holdout one made by holdout_eval.py. Results: docs/system2_results.json. Findings go to docs/system2_findings.csv,
so the app's own log is left alone.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import analysis as A
from llm import PROVIDERS, default_key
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
        "tool_calls": len(result["trace"]),
        "llm_tool_calls": [f"{t['tool']} {t['args']}" for t in result["trace"] if t["agent"] == "analyst_llm"],
        "failed_runs": len(result["failed_runs"]),
        "tools_unavailable": result["tools_unavailable"],
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=list(PROVIDERS), default="llama.cpp")
    parser.add_argument("--model", default="")
    parser.add_argument("--base-url", default="", help="address of a self-hosted server (default: its environment variable)")
    parser.add_argument("--runs", type=int, default=3, help="Analyst drafts per analysis (consistency check)")
    parser.add_argument("--repeats", type=int, default=3, help="how often the whole test set is repeated")
    parser.add_argument("--out", default=str(ROOT / "docs" / "system2_results.json"))
    parser.add_argument("--db", default="", help="another company database (default data/company.db)")
    args = parser.parse_args()
    if args.db:
        os.environ["TALENT_DB_PATH"] = str(Path(args.db).resolve())     # the MCP servers read this

    os.environ.setdefault("TALENT_LOG_PATH", str(ROOT / "docs" / "system2_findings.csv"))
    model = args.model or PROVIDERS[args.provider][0]
    key = default_key(args.provider)

    def factory(system, tools, **sampling):
        return Chat(args.provider, model, key, system, tools, args.base_url, **sampling)

    tables = A.load_tables(Path(args.db)) if args.db else A.load_tables()
    emps = tables["employees"]
    cases = {d: emps[emps.department == d].employee_id.tolist() for d in sorted(emps.department.unique())}
    truth = tables["ground_truth"]
    singles = {eid: [eid] for eid in truth[truth.label.isin(["attrition", "prompt_injection"])].employee_id}

    report = {"database": Path(args.db).name if args.db else "company.db", "provider": args.provider, "model": model, "runs": args.runs, "repeats": []}
    for repeat in range(1, args.repeats + 1):
        entry = {"departments": {}, "singles": {}, "errors": {}}
        results = {}
        for group, bucket in ((cases, "departments"), (singles, "singles")):
            for name, ids in group.items():
                try:
                    result = analyze_sync(ids, factory, runs=args.runs, label=f"{name} repeat {repeat}")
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
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved", args.out)


if __name__ == "__main__":
    main()

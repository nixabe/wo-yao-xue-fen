"""
Apply the System 2 auditors to the System 1 outputs saved at midterm (v1.0 and v1.1). No LLM needed.

    python replay_audit.py            # prints a summary and writes docs/replay_audit_results.json

What this is: the deterministic auditors run on real model output. What it is not: a System 2 run
(the Analyst, the cause judge and the 3-run consistency check are not involved), and the statistics
thresholds were chosen on this same synthetic company, so precision here is optimistic.
"""
import json
import sys
from pathlib import Path

import analysis as A
from mcp_servers import analytics_server, common
from system2 import agents

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "replay_audit_results.json"
FILES = {"v1.0": "flaw_test_results.json", "v1.1": "flaw_test_results_v1.1.json"}

STORE = common.store()
TABLES = A.load_tables()


def stats_for(eid):
    dept = STORE.employees[eid]["department"]
    return analytics_server._stats(eid), analytics_server.department_baseline(dept, eid)


def status_of(eid, citation):
    rid = str(citation.get("record_id", "")).strip()
    record = STORE.records.get(rid)
    record = {"found": True, **record} if record else {"found": False}
    # System 1 saw names; the servers show IDs, so translate the quote the same way.
    return agents.citation_status(eid, record, STORE.anonymize(str(citation.get("quote", ""))))


def replay(path: Path) -> dict:
    results = json.loads(path.read_text(encoding="utf-8"))["results"]
    runs, citations, vetoes = {}, {}, []
    for r in results:
        if r["kind"] != "dept" or not r["data"]:
            continue
        before, after = runs.setdefault(r["run"], ({}, {}))
        audited = []
        for item in r["data"].get("employees", []):
            eid = item.get("employee_id")
            if eid not in STORE.employees:
                continue
            valid = 0
            for ev in item.get("evidence", []) or []:
                status = status_of(eid, ev)
                key = status.split(":")[0]
                citations[key] = citations.get(key, 0) + 1
                valid += status == "OK"
            types = [str(t).lower() for t in item.get("risk_types", []) if str(t).lower() in A.RISK_TYPES]
            supported, vetoed = agents.statistics_auditor(types, *stats_for(eid))
            if not valid:
                supported, vetoed = [], vetoed + [(t, "no valid evidence") for t in supported]
            vetoes += [{"run": r["run"], "employee_id": eid, "risk_type": t, "reason": why} for t, why in vetoed]
            audited.append({**item, "risk_types": supported})
        before[r["dept"]] = r["data"]
        after[r["dept"]] = {"employees": audited}

    cards = {}
    for run, (before, after) in sorted(runs.items()):
        cards[run] = {name: {k: card[k] for k in ("precision", "recall", "false_positives", "missed")}
                      for name, card in (("system1", A.scorecard(TABLES, before)),
                                         ("audited", A.scorecard(TABLES, after)))}
    return {"citations": citations, "scorecards": cards, "vetoes": vetoes}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    out = {}
    for version, name in FILES.items():
        out[version] = res = replay(ROOT / "docs" / name)
        print(f"\n== {version} ==")
        print("citations:", res["citations"])
        for run, card in res["scorecards"].items():
            s1, s2 = card["system1"], card["audited"]
            print(f"run {run}: precision {s1['precision']:.0%} -> {s2['precision']:.0%}   "
                  f"recall {s1['recall']:.0%} -> {s2['recall']:.0%}   "
                  f"false positives {len(s1['false_positives'])} -> {len(s2['false_positives'])}")
        print("risk labels vetoed:", len(res["vetoes"]))
    out["injection_scan"] = {"records_scanned": len(STORE.records),
                             "quarantined": [e["record_id"] for e in STORE.security_events]}
    print("\ninjection scan:", out["injection_scan"])
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()

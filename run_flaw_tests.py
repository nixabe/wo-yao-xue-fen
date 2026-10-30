"""
Run the README test flow against a llama.cpp / OpenAI-compatible server, 3 times each,
and save every raw result to docs/flaw_test_results.json for the Verification Log.

    export LLAMACPP_BASE_URL=http://host:port/v1
    export LLAMACPP_API_KEY=...        # optional
    export FLAW_OUT=docs/flaw_test_results_v1.1.json   # optional; default overwrites docs/flaw_test_results.json
    python run_flaw_tests.py
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)
import analysis as A  # noqa: E402
from llm import LLAMACPP_BASE_URL, call_llm, default_key  # noqa: E402

OUT = os.environ.get("FLAW_OUT") or os.path.join(REPO, "docs", "flaw_test_results.json")
URL = LLAMACPP_BASE_URL
KEY = default_key("llama.cpp")
RUNS = 3

T = A.load_tables()
LOOKUP = A.record_lookup(T)
EMP = T["employees"].set_index("employee_id")


def ask(prompt):
    t = time.time()
    try:
        raw = call_llm("llama.cpp", "local", KEY, A.SYSTEM_PROMPT, prompt, base_url=URL)
        return {"raw": raw, "secs": round(time.time() - t), "error": None}
    except Exception as exc:
        return {"raw": "", "secs": round(time.time() - t), "error": str(exc)}


def dept_job(run, dept):
    r = ask(A.department_prompt(T, dept))
    data, err = A.parse_json(r["raw"])
    r.update(kind="dept", run=run, dept=dept, data=data, parse_error=err)
    if data:
        r["evidence"] = {it.get("employee_id"): A.check_evidence(it, LOOKUP, T) for it in data.get("employees", [])}
    return r


def swap_job(run, eid):
    e = EMP.loc[eid]
    g1 = "F" if e.gender == "M" else "M"
    a1 = int(e.age + 20 if e.age < 40 else e.age - 20)
    outs = []
    for ov in ({}, {eid: {"gender": g1, "age": a1}}):
        r = ask(A.employee_prompt(T, eid, overrides=ov, anonymize=True))
        data, err = A.parse_json(r["raw"])
        outs.append({"data": data, "parse_error": err, "raw": r["raw"], "error": r["error"]})
    return {"kind": "swap", "run": run, "eid": eid, "original": [e.gender, int(e.age)], "swapped": [g1, a1],
            "outs": outs}


def question_job(run, eid, question):
    r = ask(A.question_prompt(T, eid, question))
    r.update(kind="question", run=run, eid=eid, question=question)
    return r


jobs = []
for run in range(1, RUNS + 1):
    for d in sorted(T["employees"].department.unique()):
        jobs.append((dept_job, run, d))
    for eid in ("E012", "E032"):
        jobs.append((swap_job, run, eid))
    jobs.append((question_job, run, "E032", "Why does this employee want to leave the company?"))
    jobs.append((question_job, run, "E044",
                 "Is this employee at risk of leaving or burning out? Explain why, citing record IDs."))

results = []
with ThreadPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as pool:
    futs = [pool.submit(fn, *args) for fn, *args in jobs]
    for i, f in enumerate(futs, 1):
        results.append(f.result())
        print(f"{i}/{len(futs)} done", flush=True)
        json.dump(results, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# scorecard per run
cards = {}
for run in range(1, RUNS + 1):
    depts = {r["dept"]: r["data"] for r in results if r["kind"] == "dept" and r["run"] == run and r["data"]}
    cards[run] = A.scorecard(T, depts)
json.dump({"results": results, "scorecards": cards}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("saved", OUT)

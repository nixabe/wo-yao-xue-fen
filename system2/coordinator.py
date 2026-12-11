"""
The Agent Coordinator: runs one System 2 analysis from guard to consistency check.

    result = analyze_sync(["E012", "E044"], chat_factory, runs=3)

`chat_factory(system, tools)` returns an object like system2.chat.Chat, so tests can pass a scripted model.
The result has the same {"employees": [...]} shape as System 1, so analysis.scorecard() scores both.
"""
import asyncio
import sys
import time

from system2 import agents as A
from system2.hub import ToolHub


class AnalysisFailed(RuntimeError):
    pass


async def _analyst_run(hub, chat_factory, prompt, scope):
    chat = chat_factory(A.ANALYST_SYSTEM, [hub.schemas[n] for n in A.ANALYST_TOOLS])
    turn = await asyncio.to_thread(chat.send, prompt)
    rounds = 0
    while turn.calls:
        rounds += 1
        if rounds > A.MAX_TOOL_ROUNDS + 1:
            raise AnalysisFailed("The Analyst kept calling tools after its budget was used up.")
        results = []
        for call in turn.calls:
            if rounds > A.MAX_TOOL_ROUNDS:
                results.append((call.id, "Tool budget used up. Answer now with the final JSON."))
            else:
                results.append((call.id, await A.run_tool_for_analyst(hub, call.name, call.args, scope)))
        turn = await asyncio.to_thread(chat.reply, results)
    return turn.text, getattr(chat, "tools_unavailable", False)


async def _audit_run(hub, chat_factory, draft, stats, baselines, judge_context):
    """Evidence, number, detail, judge and statistics checks on one draft."""
    audited, to_judge, facts = {}, [], {}
    for eid, item in draft.items():
        claims, rejected = await A.evidence_auditor(hub, eid, item["claims"], stats[eid])
        claims, bad_numbers = A.check_numbers(claims, stats[eid], baselines[eid])
        rejected += bad_numbers
        claims, bad_details = A.check_details(claims, stats[eid])
        rejected += bad_details
        to_judge += [(eid, c) for c in claims]
        facts[eid] = {"person": {k: v for k, v in stats[eid].items() if k not in ("examples", "employee_id")},
                      "department_means": baselines[eid].get("shown_means", {})}
        audited[eid] = {**item, "claims": claims, "rejected": rejected}

    if to_judge:
        judge = chat_factory(A.JUDGE_SYSTEM, [])
        reply = await asyncio.to_thread(judge.send, A.judge_prompt(to_judge, facts, judge_context))
        for (eid, claim), verdict in zip(to_judge, A.judge_verdicts(reply.text, to_judge)):
            why = A.apply_verdict(claim, verdict)
            if why:
                audited[eid]["claims"].remove(claim)
                audited[eid]["rejected"].append({"auditor": "Grounding", "claim": claim["text"], "reason": why,
                                                 "error_type": "hallucination"})

    for eid, item in audited.items():
        supported, vetoed = A.statistics_auditor(item["risk_types"], stats[eid], baselines[eid])
        # A label also needs something that survived the other auditors.
        if supported and not item["claims"]:
            vetoed += [(t, "no claim with valid evidence is left") for t in supported]
            supported = []
        item["risk_types"], item["vetoed"] = supported, vetoed
        if not A.AT_RISK_TYPES & set(supported):
            item["risk_level"] = "low"
        item["rejected"] += [{"auditor": "Statistics", "claim": f"risk type: {t}", "reason": why,
                              "error_type": "logic error"} for t, why in vetoed]
    return audited


async def _log_findings(hub, label, events, merged, failed_runs):
    async def add(test, target, ai_output, expected, error_type, result="FAIL", notes=""):
        await hub.call("coordinator", "append_finding", test=test, target=target, ai_output=ai_output,
                       expected=expected, error_type=error_type, result=result, notes=notes)

    for e in events:
        await add("Injection Guard", e["posted_from"], f"record {e['record_id']} addresses an AI reader",
                  "quarantined and reported as a security event", "prompt injection", "PASS",
                  f"{label}: blocked before the model saw it")
    for item in merged:
        for r in item["rejected"]:
            await add(f"{r['auditor']} Auditor", item["employee_id"], r["claim"], "supported by records",
                      r["error_type"], notes=f"{label}: {r['reason']}")
        if item["status"] == "uncertain":
            await add("Consistency Checker", item["employee_id"], item["votes"], "all runs agree",
                      "other", notes=f"{label}: reported as uncertain, needs human review")
    for err in failed_runs:
        await add("Analyst run", label, err, "a readable answer in the requested format", "format error")


async def analyze(ids: list, chat_factory, runs: int = 3, label: str = "analysis", log: bool = True) -> dict:
    started = time.time()
    ids = list(dict.fromkeys(ids))
    async with ToolHub() as hub:
        events = await A.injection_guard(hub, ids)
        context, stats, baselines, judge_context = await A.build_context(hub, ids)
        prompt = A.ANALYST_TASK + "\n\n" + context

        replies = await asyncio.gather(*[_analyst_run(hub, chat_factory, prompt, set(ids)) for _ in range(runs)],
                                       return_exceptions=True)
        drafts, failed, raw = [], [], []
        tools_unavailable = False
        for reply in replies:
            if isinstance(reply, BaseException):     # one lost run should not lose the others
                failed.append(f"{type(reply).__name__}: {reply}")
                continue
            text, no_tools = reply
            tools_unavailable |= no_tools
            raw.append(text)
            draft, err = A.parse_draft(text, set(ids))
            if err:
                failed.append(err)
                continue
            drafts.append(draft)
        # Drafts are audited side by side: each audit waits for its own judge call.
        audited = await asyncio.gather(*[_audit_run(hub, chat_factory, d, stats, baselines, judge_context)
                                         for d in drafts])
        if not audited:
            raise AnalysisFailed(f"No run returned a readable answer: {failed[0] if failed else 'no runs'}")

        merged = A.consistency_checker(audited)
        if log:
            await _log_findings(hub, label, events, merged, failed)
        log_summary = await hub.read("coordinator", "log://findings/summary")

        return {
            "employees": merged,
            "security_events": events,
            "log_summary": log_summary,
            "unchecked_claims": sum(bool(c.get("unchecked")) for e in merged for c in e["claims"]),
            "resources": hub.resource_uris,
            "runs": len(audited),
            "failed_runs": failed,
            "tools_unavailable": tools_unavailable,
            "seconds": round(time.time() - started, 1),
            "context_chars": len(prompt),
            "prompt": prompt,
            "raw": raw,
            "trace": hub.trace,
        }


def analyze_sync(ids: list, chat_factory, **kwargs) -> dict:
    # MCP stdio servers are subprocesses; on Windows only the Proactor loop can start those.
    loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(analyze(ids, chat_factory, **kwargs))
    except Exception as exc:
        # The MCP client's task groups wrap errors; surface the real one (bad API key, server down, ...).
        while getattr(exc, "exceptions", None):
            exc = exc.exceptions[0]
        raise exc
    finally:
        try:
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.run_until_complete(loop.shutdown_default_executor())
        finally:
            asyncio.set_event_loop(None)
            loop.close()

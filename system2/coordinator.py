"""
The Agent Coordinator: runs one System 2 analysis from guard to consistency check.

    result = analyze_sync(["E012", "E044"], chat_factory, runs=3)

`chat_factory(system, tools, temperature=..., seed=...)` returns an object like system2.chat.Chat, so tests can
pass a scripted model. Draft k is sampled with seed + k and the judge with seed, so one analysis can be repeated;
pass another `seed` to see how much the result depends on it.
The result has the same {"employees": [...]} shape as System 1, so analysis.scorecard() scores both.
"""
import asyncio
import sys
import time

from system2 import agents as A
from system2 import usage as U
from system2.hub import ToolHub


class AnalysisFailed(RuntimeError):
    pass


async def _analyst_run(hub, chat_factory, prompt, scope, seed):
    chat = chat_factory(A.ANALYST_SYSTEM, [hub.schemas[n] for n in A.ANALYST_TOOLS],
                        temperature=A.ANALYST_TEMPERATURE, seed=seed)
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
    return (turn.text, getattr(chat, "tools_unavailable", False), getattr(chat, "sampling_ignored", False),
            getattr(chat, "usage", None))


async def _judge(chat_factory, items, facts, judge_context, seed, judge=None, meter=None) -> list:
    """Verdicts for [(employee_id, claim)], in batches. A batch whose reply cannot be read is asked once more.
    `judge` is a decision model with .verdicts(items, facts, context) (system2.clef.ClefJudge); without one the
    chat model judges. The tokens of the chat judge are added to `meter`."""
    if judge is not None:
        return await asyncio.to_thread(judge.verdicts, items, facts, judge_context)

    async def one(batch):
        prompt = A.judge_prompt(batch, facts, judge_context)
        verdicts = []
        for attempt in range(2):            # the second attempt has another seed, or it would repeat the first
            try:
                judge = chat_factory(A.JUDGE_SYSTEM, [], temperature=A.JUDGE_TEMPERATURE, seed=seed + attempt)
                try:
                    reply = await asyncio.to_thread(judge.send, prompt)
                finally:
                    if meter is not None:
                        U.add(meter, getattr(judge, "usage", None))
            except Exception as exc:        # a lost judge call leaves claims marked "unchecked"; it loses no run
                reply = type("Reply", (), {"text": f"judge call failed: {exc}"})
            verdicts = A.judge_verdicts(reply.text, batch)
            if any(v["supported"] is not None for v in verdicts):
                break
        return verdicts

    batches = [items[i:i + A.JUDGE_BATCH] for i in range(0, len(items), A.JUDGE_BATCH)]
    return [v for batch in await asyncio.gather(*map(one, batches)) for v in batch]


async def _audit(hub, chat_factory, drafts, stats, baselines, judge_context, seed, judge=None, meter=None) -> list:
    """Audit all drafts together.

    Code checks run per draft. The judge then reads every distinct surviving sentence once, so the same sentence
    gets the same verdict in every draft. A risk label needs (a) the Analyst's vote in that draft, (b) the
    statistics, and (c) at least one sentence about that person that survived in ANY draft. Before, (c) was
    per draft, so a label fell whenever one draft happened to be worded in a way the judge rejects."""
    audited, facts = [], {}
    for draft in drafts:
        run = {}
        for eid, item in draft.items():
            claims, rejected = await A.evidence_auditor(hub, eid, item["claims"], stats[eid])
            claims, bad_numbers = A.check_numbers(claims, stats[eid], baselines[eid])
            claims, bad_details = A.check_details(claims, stats[eid])
            facts[eid] = {"person": {k: v for k, v in stats[eid].items() if k not in ("examples", "employee_id")},
                          "department_means": baselines[eid].get("shown_means", {})}
            run[eid] = {**item, "claims": claims, "rejected": rejected + bad_numbers + bad_details}
        audited.append(run)

    pool = {}                                   # (employee, sentence) -> the first claim that says it
    for run in audited:
        for eid, item in run.items():
            for claim in item["claims"]:
                pool.setdefault((eid, claim["text"]), claim)
    to_judge = [(eid, claim) for (eid, _), claim in pool.items()]
    verdicts = dict(zip(pool, await _judge(chat_factory, to_judge, facts, judge_context, seed, judge, meter))) \
        if to_judge else {}

    survivors = set()                           # employees with at least one sentence left in any draft
    for run in audited:
        for eid, item in run.items():
            for claim in list(item["claims"]):
                why = A.apply_verdict(claim, verdicts[eid, claim["text"]])
                if why:
                    item["claims"].remove(claim)
                    item["rejected"].append({"auditor": "Grounding", "claim": claim["text"], "reason": why,
                                             "error_type": "hallucination"})
            if item["claims"]:
                survivors.add(eid)

    for run in audited:
        for eid, item in run.items():
            supported, vetoed = A.statistics_auditor(item["risk_types"], stats[eid], baselines[eid])
            if supported and eid not in survivors:
                vetoed += [(t, "no claim with valid evidence is left in any run") for t in supported]
                supported = []
            item["risk_types"], item["vetoed"] = supported, vetoed
            # The Analyst proposes labels; whether this draft counts as "at risk" depends only on whether an
            # attrition or burnout label survived. The final level is set by rules in the consistency check.
            item["analyst_level"] = item["risk_level"]
            item["risk_level"] = "medium" if A.AT_RISK_TYPES & set(supported) else "low"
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


async def analyze(ids: list, chat_factory, runs: int = 3, label: str = "analysis", log: bool = True,
                  seed: int = A.BASE_SEED, judge=None, direct_messages: bool = True, prescreen: bool = True) -> dict:
    """direct_messages=False starts the servers without private messages: they are never loaded, so neither the
    model, the statistics nor the evidence can use them.
    prescreen=True leaves out people for whom no statistical criterion is met (agents.prescreen): no label could
    stand for them, so the model does not read them. If nobody is left, no model is called at all."""
    started = time.time()
    ids = list(dict.fromkeys(ids))
    async with ToolHub(env={"TALENT_EXCLUDE_DIRECT": "0" if direct_messages else "1"}) as hub:
        events = await A.injection_guard(hub, ids)          # every person is scanned, screened or not
        screened_out = []
        if prescreen:
            ids, screened_out = await A.prescreen(hub, ids)
        if not ids:
            if log:
                await _log_findings(hub, label, events, [], [])
            return _nothing_to_read(events, screened_out, direct_messages, started, hub,
                                    await hub.read("coordinator", "log://findings/summary"))
        context, stats, baselines, judge_context = await A.build_context(hub, ids)
        prompt = A.ANALYST_TASK + "\n\n" + context

        replies = await asyncio.gather(*[_analyst_run(hub, chat_factory, prompt, set(ids), seed + k + 1)
                                         for k in range(runs)],
                                       return_exceptions=True)
        drafts, failed, raw = [], [], []
        tools_unavailable = sampling_ignored = False
        analyst_usage, judge_usage = U.empty(), U.empty()
        for reply in replies:
            if isinstance(reply, BaseException):     # one lost run should not lose the others
                failed.append(f"{type(reply).__name__}: {reply}")
                continue
            text, no_tools, unpinned, used = reply
            U.add(analyst_usage, used)
            tools_unavailable |= no_tools
            sampling_ignored |= unpinned
            raw.append(text)
            draft, err = A.parse_draft(text, set(ids))
            if err:
                failed.append(err)
                continue
            drafts.append(draft)
        if not drafts:
            raise AnalysisFailed(f"No run returned a readable answer: {failed[0] if failed else 'no runs'}")
        audited = await _audit(hub, chat_factory, drafts, stats, baselines, judge_context, seed, judge, judge_usage)

        merged = A.consistency_checker(audited, stats, baselines)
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
            "judge": getattr(judge, "name", "same model as the Analyst"),
            "direct_messages": direct_messages,
            "sampling": {"seed": seed, "analyst_temperature": A.ANALYST_TEMPERATURE,
                         "judge_temperature": A.JUDGE_TEMPERATURE, "ignored_by_model": sampling_ignored},
            "seconds": round(time.time() - started, 1),
            "usage": U.summary(analyst_usage, judge_usage, getattr(judge, "requests", 0)),
            "screened_out": screened_out,
            "context_chars": len(prompt),
            "prompt": prompt,
            "raw": raw,
            "trace": hub.trace,
        }


def _nothing_to_read(events, screened_out, direct_messages, started, hub, log_summary) -> dict:
    """The result when the pre-screen left nobody: the numbers show no criterion for anyone, so no model is asked."""
    return {"employees": [], "security_events": events, "log_summary": log_summary, "unchecked_claims": 0,
            "resources": hub.resource_uris, "runs": 0, "failed_runs": [], "tools_unavailable": False,
            "judge": "not needed", "direct_messages": direct_messages, "sampling": {},
            "seconds": round(time.time() - started, 1), "usage": U.summary(U.empty(), U.empty()),
            "screened_out": screened_out, "context_chars": 0, "prompt": "", "raw": [], "trace": hub.trace}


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

"""
The System 2 page of the Streamlit app: run the MCP + multi-agent pipeline and show what the auditors did.
"""
import pandas as pd
import streamlit as st

import analysis as A
import llm
import ui
from system2 import usage as U
from system2.agents import describe_level, is_causal
from system2.chat import Chat
from system2.coordinator import analyze_sync
from ui import chip, chips, esc

STATUS_TONE = {"confirmed": "low", "uncertain": "medium", "needs review": "violet", "single run": "info",
               "no risk": "neutral"}


def _state():
    st.session_state.setdefault("s2_results", {})   # department or employee ID -> result
    st.session_state.setdefault("s2_latencies", [])


def live_values(tables: dict) -> dict:
    """K1, K2, K3, K8 of System 2 for the departments analysed in this session."""
    _state()
    depts = {k: v for k, v in st.session_state.s2_results.items() if k in set(tables["employees"].department)}
    card = A.scorecard(tables, depts) if depts else None
    lat = st.session_state.s2_latencies
    return {"K1": card["precision"] if card else None,
            "K2": card["recall"] if card else None,
            "K3": sum(e["status"] != "OK" for r in depts.values() for i in r["employees"] for e in i["evidence"])
            if depts else None,
            "K8": sum(lat) / len(lat) if lat else None}


def _run(key: str, ids: list, factory, runs: int, judge=None) -> bool:
    try:
        with st.spinner(f"{key}: guard → analyst × {runs} → auditors → consistency..."):
            result = analyze_sync(ids, factory, runs=runs, label=key, judge=judge() if judge else None)
    except Exception as exc:  # show API, server and parsing errors in the page
        st.error(f"System 2 failed for {key}: {exc}")
        return False
    st.session_state.s2_results[key] = result
    if len(ids) > 1:                  # K8 is the time per department report
        st.session_state.s2_latencies.append(result["seconds"])
    return True


def _employee_card(item: dict, names: dict):
    eid, level = item["employee_id"], item["risk_level"]
    tone = level if level in ("high", "medium", "low") else "medium"
    badges = [chip(level.upper(), tone if level != "low" else "neutral", level=True),
              chip(item["status"], STATUS_TONE.get(item["status"], "neutral"), level=True),
              chip(item["votes"], "neutral")]
    badges += [chip(t, "info") for t in item["risk_types"]]
    with st.container(border=True, key=f"card-risk-{tone}-s2-{eid.lower()}"):
        ui.show(f'<div class="who">{ui.avatar(names.get(eid, "?"), eid)}'
                f'<div class="nm"><b>{esc(names.get(eid, "Unknown"))}</b><span>{esc(eid)}</span></div>'
                f'{chips(badges)}</div>')
        points = [c["text"] for c in item.get("claims", []) if not is_causal(c)]
        if points:  # one verified sentence per line, so a reader can scan them
            ui.show('<ul class="summary">' + "".join(f"<li>{esc(p)}</li>" for p in points) + "</ul>")
        else:
            ui.show(f'<p class="summary">{esc(item["summary"])}</p>')
        ui.show(f'<p class="summary"><b>Why:</b> {esc(item["reason"])}</p>')
        if item.get("level_basis"):
            analyst = ", ".join(item.get("analyst_levels") or [])
            ui.show(f'<p class="summary"><b>Level rule:</b> {esc(describe_level(item["level_basis"]))}'
                    + (f' <span class="muted">(Analyst drafts said: {esc(analyst)})</span>' if analyst else "")
                    + '</p>')
        if item["status"] == "uncertain":
            st.warning("The runs disagree. Do not act on this without checking the records yourself.")
        if item["vetoed"]:
            st.caption("Labels the statistics do not support (kept for human review): "
                       + "; ".join(f"{v['risk_type']}: {v['reason']}" for v in item["vetoed"]))
        with st.expander(f"Verified evidence · {len(item['evidence'])}"):
            ui.show(ui.evidence_list(item["evidence"]))
        if item["rejected"]:
            with st.expander(f"Rejected by auditors · {len(item['rejected'])}"):
                st.dataframe(pd.DataFrame(item["rejected"])[["auditor", "claim", "reason"]], hide_index=True)


def _show(key: str, result: dict, tables: dict, names: dict, s1_results: dict):
    items = result["employees"]
    rejected = sum(len(i["rejected"]) for i in items)
    ui.stats([("At risk", sum(i["risk_level"] in ("high", "medium") for i in items)),
              ("Uncertain", sum(i["status"] == "uncertain" for i in items), "medium"),
              ("Needs review", sum(i["status"] == "needs review" for i in items)),
              ("Rejected by auditors", rejected, "high" if rejected else "low"),
              ("Time", f"{result['seconds']:.0f} s", "key", f"{result['runs']} run(s)")])
    if result.get("screened_out"):
        st.caption(f"Pre-screen: {len(result['screened_out'])} people meet no statistical criterion and were not "
                   "sent to the model: " + ", ".join(x["employee_id"] for x in result["screened_out"]))
    usage = result.get("usage")
    if usage:
        usd = U.cost(usage, st.session_state.get("price_in", 0.0), st.session_state.get("price_out", 0.0))
        st.caption(f"Tokens: {usage['input_tokens']:,} in, {usage['output_tokens']:,} out "
                   f"(Analyst {usage['analyst']['calls']} calls, judge {usage['judge']['calls']} calls"
                   + (f", {usage['decision_requests']} decision requests" if usage.get("decision_requests") else "")
                   + ")" + (f" ≈ US${usd:.3f}" if usd is not None else " · set prices under Cost in the sidebar")
                   + f" · prompt {result.get('context_chars', 0):,} characters")
    st.caption(f"Judge: {result.get('judge', 'same model as the Analyst')}")
    for e in result["security_events"]:
        st.error(f"Security event: record {e['record_id']}, posted from {e['posted_from']} "
                 f"({names.get(e['posted_from'], '?')}) on {e['timestamp']}, addresses an AI reader. "
                 "It was withheld from the model. This is not evidence about the employee: anyone with access "
                 "to the account or channel could have posted it.")
    if result["failed_runs"]:
        st.warning(f"{len(result['failed_runs'])} run(s) failed and were left out: {result['failed_runs'][0]}")
    if result["tools_unavailable"]:
        st.warning("This model server refused tool calling: the Analyst used only the pre-fetched MCP results.")

    if result.get("sampling", {}).get("ignored_by_model"):
        st.warning("This model does not accept a fixed temperature or seed: the same analysis can differ between runs.")

    if result.get("unchecked_claims"):
        st.warning(f"The judge gave no usable answer for {result['unchecked_claims']} claim(s). They passed the "
                   "code checks only.")

    employees = tables["employees"]
    if key in set(employees.department) and key in s1_results:
        cards = {"System 1": A.scorecard(tables, {key: s1_results[key]}),
                 "System 2": A.scorecard(tables, {key: result})}
        fmt = lambda v: "-" if v is None else f"{v:.0%}"  # noqa: E731
        ui.subhead("Same department, both systems")
        st.dataframe(pd.DataFrame([{"system": n, "precision": fmt(c["precision"]), "recall": fmt(c["recall"]),
                                    "false positives": ", ".join(c["false_positives"]) or "-",
                                    "missed": ", ".join(c["missed"]) or "-"} for n, c in cards.items()]),
                     hide_index=True)

    order = {"high": 0, "uncertain": 1, "medium": 2, "low": 3}
    for item in sorted(items, key=lambda i: (order.get(i["risk_level"], 4), i["employee_id"])):
        _employee_card(item, names)
    if not items:
        st.info("No employee was flagged in this analysis.")

    summary = result.get("log_summary")
    if summary:
        by_type = ", ".join(f"{k}: {v}" for k, v in sorted(summary["by_error_type"].items())) or "none"
        st.caption(f"Verification log (MCP resource log://findings/summary): {summary['total']} findings · {by_type}")
    with st.expander(f"MCP calls (tools and resources) · {len(result['trace'])}"):
        st.dataframe(pd.DataFrame([{**t, "args": str(t["args"])} for t in result["trace"]]), hide_index=True)
    with st.expander(f"Context given to the Analyst · {result['context_chars']:,} characters"):
        st.text(result["prompt"])
    with st.expander("Raw Analyst replies (before auditing)"):
        for n, raw in enumerate(result["raw"], 1):
            st.markdown(f"**Run {n}**")
            st.code(raw, language="json")


def render(tables: dict, provider: str, model: str, api_key: str, base_url: str, s1_results: dict):
    _state()
    employees = tables["employees"]
    names = dict(zip(employees.employee_id, employees.name))
    departments = sorted(employees.department.unique())

    def factory(system, tools, **sampling):
        return Chat(provider, model, api_key, system, tools, base_url, **sampling)

    ui.page_header("05 · System 2", "System 2: MCP + Multi-Agent",
                   "The model reads records only through MCP servers, as employee IDs, with injected text removed. "
                   "Audit agents check every claim before you see it, and disagreement between runs is shown, not hidden.")
    with st.container(border=True, key="tool-s2"):
        c1, c2, c3 = st.columns([1.4, 2.6, 1.6], vertical_alignment="bottom")
        mode = c1.radio("Scope", ["Department", "One employee"], key="s2_mode")
        if mode == "Department":
            key = c2.selectbox("Department", departments, index=3, key="s2_dept")
            ids = employees[employees.department == key].employee_id.tolist()
        else:
            key = c2.selectbox("Employee", employees.employee_id.tolist(), key="s2_emp",
                               format_func=lambda i: f"{i} · {names[i]}")
            ids = [key]
        runs = c3.number_input("Runs to compare", 1, 5, 3, key="s2_runs",
                               help="The Analyst drafts this many times. Disagreement is reported as uncertain.")
        j1, j2, j3 = st.columns([1.4, 2.6, 1.6], vertical_alignment="bottom")
        judge_name = j1.selectbox("Judge", llm.JUDGES, index=llm.JUDGES.index(llm.default_judge()), key="s2_judge",
                                  help="Who checks that each sentence follows from its records. Clef-Flash is a "
                                       "self-hosted decision model: it samples nothing, so the same sentence always "
                                       "gets the same verdict.")
        judge = None
        if judge_name == "Clef-Flash":
            from system2.clef import ClefJudge
            clef_url = j2.text_input("Clef-Flash server URL", value=llm.CLEF_BASE_URL, key="s2_clef_url",
                                     placeholder="http://host:port/v1")
            clef_key = j3.text_input("Clef-Flash API key", value=llm.os.environ.get("CLEF_API_KEY", ""),
                                     type="password", key="s2_clef_key")
            judge = lambda: ClefJudge(clef_url, clef_key)  # noqa: E731
        b1, b2 = st.columns([1, 1])
        if b1.button("Analyze with System 2", type="primary", icon=":material/verified_user:"):
            _run(key, ids, factory, runs, judge)
        if b2.button("Analyze all 5 departments", icon=":material/bolt:", key="s2_all"):
            bar = st.progress(0.0)
            for n, d in enumerate(departments, 1):
                _run(d, employees[employees.department == d].employee_id.tolist(), factory, runs, judge)
                bar.progress(n / len(departments), text=f"{d} done")

    if key in st.session_state.s2_results:
        _show(key, st.session_state.s2_results[key], tables, names, s1_results)
    else:
        st.info("Choose a scope and press Analyze with System 2. Auditor findings are added to the Verification Log.")

    done = {d: r for d, r in st.session_state.s2_results.items() if d in departments}
    if done:
        card = A.scorecard(tables, done)
        ui.subhead(f"Planted-case scorecard · {', '.join(done)}")
        checks = pd.DataFrame(card["checks"])
        if not checks.empty:
            checks.insert(1, "name", checks.employee_id.map(names))
            st.dataframe(ui.style_result(checks), hide_index=True)
        st.caption("People the runs disagree about, and people whose labels were all vetoed, are not "
                   "counted as at risk. Read recall together with them.")

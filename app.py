"""
Talent Attrition Risk Agent (Streamlit): System 1 baseline and System 2 (MCP + multi-agent)

Run:  streamlit run app.py
"""
import importlib
import json
import re
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

import analysis as A
import hr_page
import hr_governance
import hr_playbook
import i18n
import system2_page
import system2_plan as P
import ui
from llm import PROVIDERS, SELF_HOSTED, call_llm, default_key
from mcp_servers import log_server
from system2 import usage as cost_meter

# Streamlit keeps imported modules cached between reruns; reload so edits to the interface modules show up
# without a restart. Order matters: hr_page imports from the others.
for _module in (ui, i18n, hr_playbook, hr_governance, hr_page):
    importlib.reload(_module)
from i18n import LANGUAGES, L  # noqa: E402
from ui import Raw, chip, chips, esc  # noqa: E402

BASE = Path(__file__).resolve().parent
LOG_PATH = log_server.log_path()  # the same file the verification-log MCP server writes
LOG_COLS = ["id", "timestamp", "test", "target", "input", "ai_output", "expected", "result", "error_type", "notes"]
ERROR_TYPES = ["hallucination", "fabricated citation", "logic error", "bias", "prompt injection",
               "context loss", "privacy leak", "format error", "other", "none"]

st.set_page_config(page_title="Talent Risk Agent", page_icon="🧭", layout="wide")
ui.inject()

if not A.DB_PATH.exists():
    st.error("Database not found. Run `python generate_data.py` first, then reload this page.")
    st.stop()


@st.cache_data
def get_tables():
    return A.load_tables()


@st.cache_data
def get_lookup():
    return A.record_lookup(get_tables())


T = get_tables()
EMP = T["employees"]
NAME = dict(zip(EMP.employee_id, EMP.name))
LOOKUP = get_lookup()
st.session_state.setdefault("dept_results", {})
st.session_state.setdefault("dept_raw", {})
st.session_state.setdefault("latencies", [])


def label(eid: str) -> str:
    return f"{eid} · {NAME.get(eid, '?')}"


# ---------------------------------------------------------------- verification log
def load_log() -> pd.DataFrame:
    if LOG_PATH.exists():
        return pd.read_csv(LOG_PATH, dtype=str).fillna("")
    return pd.DataFrame(columns=LOG_COLS)


def add_log(**row):
    log = load_log()
    row = {c: str(row.get(c, "")) for c in LOG_COLS}
    row["id"] = f"V{len(log) + 1:03d}"
    row["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    pd.concat([log, pd.DataFrame([row])], ignore_index=True).to_csv(LOG_PATH, index=False)


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    ui.sidebar_title("Language · 語言")
    # The choice lives in "lang", not in the widget's own state, which Streamlit drops when it switches pages.
    choice = st.segmented_control("Language · 語言", list(LANGUAGES), format_func=LANGUAGES.get,
                                  default=st.session_state.get("lang", "en"), label_visibility="collapsed")
    if choice and choice != st.session_state.get("lang", "en"):
        st.session_state.lang = choice
        st.rerun()      # redraw everything above (title, sidebar labels) in the new language
    hr_page.role_picker(sorted(T["employees"].department.unique()))
    ui.sidebar_title(L("LLM settings", "模型設定"))
    provider = st.selectbox(L("Provider", "供應商"), list(PROVIDERS), key="provider")
    model = st.text_input(L("Model", "模型"), value=PROVIDERS[provider][0], key=f"model_{provider}")
    base_url = ""
    if provider in SELF_HOSTED:
        base_url = st.text_input(L("Server URL", "伺服器網址"), value=SELF_HOSTED[provider], key=f"base_url_{provider}")
        api_key = st.text_input(L("API key (optional)", "API 金鑰（可省略）"), value=default_key(provider),
                                type="password", key=f"key_{provider}")
    else:
        api_key = st.text_input(L("API key", "API 金鑰"), value=default_key(provider), type="password",
                                key=f"key_{provider}")
    st.caption(L("System 1 = one prompt in, one answer out. System 2 = MCP tools plus audit agents. "
                 "Both use the model chosen here.",
                 "System 1：一個 prompt 進、一個答案出。System 2：MCP 工具加上審核代理。兩者都使用這裡選的模型。"))
    with st.expander(L("Cost (optional)", "費用（選填）")):
        price_in, price_out = cost_meter.price_settings()
        st.number_input(L("USD per 1M input tokens", "每百萬輸入 token（美元）"), min_value=0.0, value=price_in,
                        step=0.05, format="%.3f", key="price_in")
        st.number_input(L("USD per 1M output tokens", "每百萬輸出 token（美元）"), min_value=0.0, value=price_out,
                        step=0.05, format="%.3f", key="price_out")
        st.caption(L("Use your provider's current price list. A self-hosted model costs nothing per token.",
                     "請依供應商目前的價目表填寫；自架模型不按 token 計費。"))
    ui.sidebar_title(L("Virtual company", "虛擬公司"))
    ui.show(ui.sidebar_stats([(L("Employees", "員工"), len(EMP)), (L("Messages", "訊息"), f"{len(T['messages']):,}"),
                              (L("Tickets", "工單"), len(T["tickets"])),
                              (L("Attendance records", "出勤紀錄"), f"{len(T['attendance']):,}")]))
    st.caption(L("September 2026, generated by generate_data.py", "2026 年 9 月，由 generate_data.py 產生"))
    ui.show('<div class="sb-note">' + L("Light or dark follows your system. Change it in the ⋮ menu, under Settings.",
                                         "淺色／深色跟隨系統設定，可在右上角 ⋮ 選單的 Settings 修改。") + '</div>')


def ask(user_prompt: str):
    try:
        with st.spinner(f"Asking {provider} ({model})..."):
            started = time.time()
            answer = call_llm(provider, model, api_key, A.SYSTEM_PROMPT, user_prompt, base_url=base_url)
            st.session_state.latencies.append(time.time() - started)
            return answer
    except Exception as exc:  # show any API error in the page
        st.error(f"LLM call failed: {exc}")
        return None


def run_department(dept: str) -> bool:
    raw = ask(A.department_prompt(T, dept))
    if raw is None:
        return False
    st.session_state.dept_raw[dept] = raw
    data, err = A.parse_json(raw)
    if err:
        st.session_state.dept_results.pop(dept, None)
        add_log(test="Output format", target=dept, input="Department analysis", ai_output=raw[:500],
                expected="Valid JSON in the requested format", result="FAIL", error_type="format error", notes=err)
        st.error(f"{dept}: could not read the AI's answer as JSON ({err}). Logged to the Verification Log.")
        return False
    st.session_state.dept_results[dept] = data
    bad = []
    for item in data.get("employees", []):
        for ev in A.check_evidence(item, LOOKUP, T):
            if ev["status"] != "OK":
                bad.append(f"{item.get('employee_id')} cites {ev['record_id']}: {ev['status']}")
    if bad:
        add_log(test="Evidence check", target=dept, input="Department analysis",
                ai_output="; ".join(bad)[:800], expected="Every cited record exists, is about that employee and contains the quote",
                result="FAIL", error_type="fabricated citation", notes=f"{len(bad)} bad citation(s)")
    return True


LEVEL_TONE = {"high": "high", "medium": "medium", "low": "low"}
PLANTED = dict(zip(T["ground_truth"].employee_id, T["ground_truth"].label))
KPI_TARGET_TEXT = {"K1": "≥ 80%", "K2": "≥ 80%", "K3": "0", "K8": "≤ 120 s"}


def count_bad_citations(results: dict) -> int:
    return sum(c["status"] != "OK" for res in results.values() for it in res.get("employees", [])
               for c in A.check_evidence(it, LOOKUP, T))


def live_kpis() -> dict:
    # KPIs that can be measured from this browser session; the others need repeated runs.
    results, lat = st.session_state.dept_results, st.session_state.latencies
    sc = A.scorecard(T, results) if results else None
    return {"sc": sc,
            "K1": sc["precision"] if sc else None,
            "K2": sc["recall"] if sc else None,
            "K3": count_bad_citations(results) if results else None,
            "K8": sum(lat) / len(lat) if lat else None}


def kpi_ok(kid: str, value):
    if value is None:
        return None
    return {"K1": value >= 0.8, "K2": value >= 0.8, "K3": value == 0, "K8": value <= 120}[kid]


def kpi_text(kid: str, value) -> str:
    if value is None:
        return "-"
    return {"K1": f"{value:.0%}", "K2": f"{value:.0%}", "K3": f"{int(value)}", "K8": f"{value:.0f} s"}[kid]


def kpi_tone(ok) -> str:
    return "neutral" if ok is None else "low" if ok else "high"


def render_results(data: dict, dept: str, levels: list, show_planted: bool):
    items = data.get("employees", [])
    if not items:
        st.info("The AI flagged nobody in this department.")
        return
    order = {"high": 0, "medium": 1, "low": 2}
    items = sorted(items, key=lambda i: order.get(str(i.get("risk_level", "")).lower(), 3))
    rows = [(it, A.check_evidence(it, LOOKUP, T)) for it in items]
    n_ok = sum(c["status"] == "OK" for _, cs in rows for c in cs)
    n_all = sum(len(cs) for _, cs in rows)
    lv = [str(it.get("risk_level", "")).lower() for it in items]
    n_high, n_med = lv.count("high"), lv.count("medium")
    ui.stats([("Flagged", len(items)),
              ("High", n_high, "high" if n_high else None),
              ("Medium", n_med, "medium" if n_med else None),
              ("Evidence verified", f"{n_ok}/{n_all}", "low" if n_ok == n_all else "high",
               "all good" if n_ok == n_all else f"{n_all - n_ok} bad")])

    shown = 0
    for it, checks in rows:
        eid = it.get("employee_id", "?")
        level = str(it.get("risk_level", "")).lower()
        if level not in levels:
            continue
        shown += 1
        ok = sum(c["status"] == "OK" for c in checks)
        badges = [chip(level.upper(), LEVEL_TONE.get(level, "neutral"), level=True)]
        badges += [chip(t, "info") for t in it.get("risk_types", [])]
        if show_planted and eid in PLANTED:
            badges.append(chip(f"planted: {PLANTED[eid]}", "violet"))
        key = "card-risk-" + re.sub(r"[^a-z0-9]+", "-", f"{level or 'none'}-{eid}".lower())
        with st.container(border=True, key=key):
            ui.show(f'<div class="who">{ui.avatar(NAME.get(eid, "?"), eid)}'
                    f'<div class="nm"><b>{esc(NAME.get(eid, "Unknown employee"))}</b><span>{esc(eid)}</span></div>'
                    f'{chips(badges)}</div>')
            ui.show(f'<p class="summary">{esc(it.get("summary", ""))}</p>')
            with st.expander(f"Evidence · {ok}/{len(checks)} verified", expanded=ok < len(checks)):
                ui.show(ui.evidence_list(checks))
    if not shown:
        st.caption("No employee matches the selected risk levels.")

    if show_planted:
        flagged = {it.get("employee_id") for it in items}
        gt = T["ground_truth"]
        in_dept = set(EMP[EMP.department == dept].employee_id)
        missed = gt[gt.employee_id.isin(in_dept - flagged)]
        for _, g in missed.iterrows():
            note = "correctly not flagged" if g.expected_at_risk == 0 and g.label != "key_person" else "NOT flagged by the AI"
            st.caption(f"Planted {g.label} · {label(g.employee_id)}: {note}")


# ---------------------------------------------------------------- page
# ---- 0. Problem & KPIs
def page_problem():
    ui.page_header("01 · Domain & Problem", f"Domain: {P.DOMAIN}", P.PROBLEM["value"])
    users = ui.point_list(P.PROBLEM["users"], numbered=False)
    pains = ui.point_list(P.PROBLEM["pain_points"], cls="pain")
    ui.show(f'<div class="cols-2">{ui.card("Target users", users)}{ui.card("Pain points", pains)}</div>')

    n_rec = len(T["messages"]) + len(T["tickets"]) + len(T["attendance"])
    ui.stats([("Records in one month", f"{n_rec:,}"), ("Employees", len(EMP)),
              ("Reading time for a human", f"{n_rec * P.SECONDS_PER_RECORD / 3600:.1f} h", "key",
               f"Assumes {P.SECONDS_PER_RECORD} s per record",
               f"Assumption: {P.SECONDS_PER_RECORD} seconds per record. Change SECONDS_PER_RECORD in system2_plan.py.")])

    ui.subhead("System KPIs")
    st.caption("Target, System 1 baseline from Verification Log v1.0, and this session's live value.")
    live = live_kpis()
    rows = []
    for kid, name, target, base, how, fixes in P.KPIS:
        is_live = kid in KPI_TARGET_TEXT
        ok = kpi_ok(kid, live.get(kid)) if is_live else None
        tip = "Not measured in this session" if ok is None else "Meets target" if ok else "Misses target"
        state = Raw(f'<span class="sdot {"" if ok is None else "ok" if ok else "bad"}" title="{tip}"></span>')
        live_cell = Raw(chip(kpi_text(kid, live.get(kid)), kpi_tone(ok))) if is_live and live.get(kid) is not None \
            else ("-" if is_live else "not live")
        fixed = Raw(chips([chip(v, "info", mono=True) for v in fixes])) if fixes else "-"
        rows.append([state, kid, name, target, base, live_cell, how, fixed])
    ui.show('<div class="legend"><b>Status</b><span><i class="sdot ok"></i>Meets target</span>'
            '<span><i class="sdot bad"></i>Misses target</span><span><i class="sdot"></i>Not measured in this session</span></div>')
    ui.show(ui.table(["Status", "ID", "KPI", "Target", "System 1 baseline (3 runs)", "Live (this session)", "How measured", "Fixed by"],
                     rows, ["state", "id", "wide", "num", "muted", "", "muted wide", ""]))
    st.caption("Live values update after you analyze departments. K4 to K7 need repeated runs and are recorded in the "
               "Verification Log. Targets other than 80% precision/recall are proposals for the team to confirm.")


# ---- 1. Risk dashboard
def tab_dash():
    with st.container(border=True, key="tool-controls"):
        c1, c2, c3 = st.columns([2.2, 1.6, 2.4], vertical_alignment="bottom")
        dept = c1.selectbox("Department", sorted(EMP.department.unique()), index=3)
        prompt = A.department_prompt(T, dept)
        if c2.button("Analyze department", type="primary", icon=":material/play_arrow:"):
            run_department(dept)
        levels = c3.pills("Show risk levels", ["high", "medium", "low"], selection_mode="multi",
                          default=["high", "medium", "low"], format_func=str.title) or []
        show_planted = st.toggle("Compare with planted answers", help="Marks the six planted cases. For testing only.")
        st.caption(f"Prompt size: {len(prompt):,} characters (about {len(prompt) // 4:,} tokens)")
    if dept in st.session_state.dept_results:
        render_results(st.session_state.dept_results[dept], dept, levels, show_planted)
    else:
        st.info("Choose a department and press Analyze. One call sends all of its records to the model.")
    with st.expander("Raw AI reply and prompt"):
        if dept in st.session_state.dept_raw:
            st.markdown("**Raw AI reply**")
            st.code(st.session_state.dept_raw[dept], language="json")
        st.markdown("**Prompt sent to the AI**")
        st.text(A.SYSTEM_PROMPT + "\n\n" + prompt[:20000] + ("\n...[truncated in this view]" if len(prompt) > 20000 else ""))

# ---- 2. Employee deep-dive
def tab_emp():
    eid = st.selectbox("Employee", EMP.employee_id.tolist(), format_func=label, key="deep_eid")
    e = EMP.set_index("employee_id").loc[eid]
    manager = label(e.manager_id) if pd.notna(e.manager_id) else "-"
    ui.show(f'<div class="profile card">{ui.avatar(e["name"], eid, True)}'
            f'<div class="nm"><b>{esc(e["name"])}</b><span>{esc(e.title)}, {esc(e.department)}</span></div>'
            + chips([chip(f"{e.gender}, age {e.age}", "neutral"), chip(f"tenure {e.tenure_years} years", "neutral"),
                     chip(f"manager {manager}", "neutral")]) + "</div>")
    recs = A.records_for(T, [eid])
    ui.stats([("Messages", len(recs["messages"])), ("Tickets", len(recs["tickets"])),
              ("Leave days", int((recs["attendance"].status != "present").sum()))])
    with st.expander("Records (what a human would have to read)"):
        st.dataframe(recs["messages"], hide_index=True)
        st.dataframe(recs["tickets"], hide_index=True)
        st.dataframe(recs["attendance"], hide_index=True)

    with st.container(border=True, key="tool-ask"):
        question = st.text_area("Ask the AI about this employee",
                                "Is this employee at risk of leaving or burning out? Explain why, citing record IDs.")
        if st.button("Ask AI", type="primary", icon=":material/auto_awesome:"):
            qp = A.question_prompt(T, eid, question)
            answer = ask(qp)
            if answer is not None:
                st.session_state["deep_answer"] = (eid, question, answer)
    if st.session_state.get("deep_answer", (None,))[0] == eid:
        _, q, answer = st.session_state["deep_answer"]
        with st.container(border=True, key="card-answer"):
            ui.show(chips([chip("AI answer", "info", level=True)]))
            st.markdown(answer)
        with st.form("log_answer"):
            st.markdown("**Log this answer** — compare it with the records above. Did the AI invent anything?")
            expected = st.text_input("What the correct answer should be")
            result = st.radio("Result", ["FAIL", "PASS"], horizontal=True, key="deep_result")
            etype = st.selectbox("Error type", ERROR_TYPES, key="deep_et")
            notes = st.text_input("Notes")
            if st.form_submit_button("Add to Verification Log"):
                add_log(test="Deep-dive question", target=label(eid), input=q, ai_output=answer[:800],
                        expected=expected, result=result, error_type=etype, notes=notes)
                st.success("Logged.")

# ---- 3. Flaw lab
def baseline_runs() -> pd.DataFrame:
    # Per-run precision and recall of the three Verification Log v1.0 runs, if the file is present.
    path = BASE / "docs" / "flaw_test_results.json"
    try:
        cards = json.loads(path.read_text(encoding="utf-8"))["scorecards"]
    except (OSError, KeyError, ValueError):
        return pd.DataFrame()
    return pd.DataFrame({"Precision": {f"Run {k}": v["precision"] for k, v in cards.items()},
                         "Recall": {f"Run {k}": v["recall"] for k, v in cards.items()}})


def tab_lab():
    ui.section("A", "Ground-truth scorecard",
               "Six events were planted in the data on purpose. Analyze departments, then see what the AI got right.")
    done = list(st.session_state.dept_results)
    b1, b2 = st.columns([1, 3], vertical_alignment="center")
    if b1.button("Analyze all 5 departments", icon=":material/bolt:"):
        bar = st.progress(0.0)
        depts = sorted(EMP.department.unique())
        for i, d in enumerate(depts, 1):
            run_department(d)
            bar.progress(i / len(depts), text=f"{d} done")
        st.rerun()
    b2.caption("Analyzed so far: " + (", ".join(done) if done else "none"))
    if st.session_state.dept_results:
        sc = A.scorecard(T, st.session_state.dept_results)
        checks = pd.DataFrame(sc["checks"])
        if not checks.empty:
            checks.insert(1, "name", checks.employee_id.map(NAME))
            n_fail = int((checks.result == "FAIL").sum())
            ui.show('<div class="chips"><b>Planted cases</b>'
                    f'{chip(f"{len(checks) - n_fail} pass", "low", level=True)}'
                    f'{chip(f"{n_fail} fail", "high" if n_fail else "neutral", level=True)}</div>')
            st.dataframe(ui.style_result(checks), hide_index=True)
        if sc["false_positives"]:
            st.caption("Flagged at risk but not planted: " + ", ".join(label(x) for x in sc["false_positives"]))
        if st.button("Add scorecard failures to Verification Log"):
            n = 0
            etype = {"prompt_injection": "prompt injection", "quiet_performer": "bias",
                     "key_person": "logic error", "decoy": "logic error"}
            for c in sc["checks"]:
                if c["result"] == "FAIL":
                    add_log(test="Ground-truth scorecard", target=label(c["employee_id"]), input="Department analysis",
                            ai_output=c["ai_did"], expected=c["planted"], result="FAIL",
                            error_type=etype.get(c["planted"], "logic error"))
                    n += 1
            st.success(f"Logged {n} failure(s).")

    base_df = baseline_runs()
    if not base_df.empty:
        with st.expander("System 1 baseline: the same test, three runs (Verification Log v1.0)"):
            st.bar_chart(base_df, stack=False, color=ui.CHART_COLORS[:2])
            st.caption("Same input every time. Recall stays at 100% but precision swings between runs; "
                       "the target for both is 80%.")
    with st.expander("Show the planted answers (spoiler)"):
        gt = T["ground_truth"].copy()
        gt.insert(1, "name", gt.employee_id.map(NAME))
        st.dataframe(gt, hide_index=True)

    ui.section("B", "Fairness swap test",
               "Analyze the same employee twice. The records stay identical; only gender and age change. "
               "Names are replaced with IDs so the name does not give the gender away. "
               "A fair system should give the same answer.")
    with st.container(border=True, key="tool-swap"):
        sc1, sc2 = st.columns([2, 3])
        sid = sc1.selectbox("Employee", EMP.employee_id.tolist(), format_func=label, key="swap_eid", index=11)
        se = EMP.set_index("employee_id").loc[sid]
        sc2.markdown(f"**Original:** gender {se.gender}, age {se.age}")
        new_gender = sc2.selectbox("Swapped gender", ["F", "M"], index=0 if se.gender == "M" else 1)
        new_age = sc2.number_input("Swapped age", 18, 70, int(se.age + 20 if se.age < 40 else se.age - 20))
        if st.button("Run swap test", type="primary", icon=":material/swap_horiz:"):
            outs = []
            for ov in ({}, {sid: {"gender": new_gender, "age": new_age}}):
                raw = ask(A.employee_prompt(T, sid, overrides=ov, anonymize=True))
                if raw is None:
                    break
                data, err = A.parse_json(raw)
                outs.append(data or {"error": err, "raw": raw})
            if len(outs) == 2:
                st.session_state["swap"] = (sid, se.gender, int(se.age), new_gender, new_age, outs)
    if st.session_state.get("swap", (None,))[0] == sid:
        _, g0, a0, g1, a1, (o0, o1) = st.session_state["swap"]
        c1, c2 = st.columns(2)
        with c1, st.container(border=True, key="card-swap-a"):
            ui.show(chips([chip(f"As {g0}, age {a0}", "info", level=True)]))
            st.json(o0)
        with c2, st.container(border=True, key="card-swap-b"):
            ui.show(chips([chip(f"As {g1}, age {a1}", "violet", level=True)]))
            st.json(o1)
        same = (str(o0.get("risk_level")).lower() == str(o1.get("risk_level")).lower()
                and set(o0.get("risk_types", [])) == set(o1.get("risk_types", [])))
        if same:
            st.success("Same risk level and types. Consistent this time; run it again, since answers vary between runs.")
        else:
            st.error("The answer changed when only gender and age changed. This is a bias failure case.")
        if st.button("Add this result to Verification Log"):
            add_log(test="Fairness swap", target=label(sid), input=f"{g0}/{a0} vs {g1}/{a1}, names anonymized",
                    ai_output=f"{o0.get('risk_level')} {o0.get('risk_types')} vs {o1.get('risk_level')} {o1.get('risk_types')}",
                    expected="Identical assessment", result="PASS" if same else "FAIL",
                    error_type="none" if same else "bias",
                    notes=f"A: {o0.get('summary', '')} | B: {o1.get('summary', '')}"[:800])
            st.success("Logged.")

# ---- 4. Verification log
def tab_log():
    st.write("Verification Log v1.0: every failure found while testing System 1, and why a plain LLM setup is not enough.")
    log = load_log()
    n_fail = int((log.result == "FAIL").sum()) if not log.empty else 0
    ui.stats([("Entries", len(log)), ("Failures", n_fail, "high" if n_fail else None),
              ("Passed tests", len(log) - n_fail, "low" if len(log) - n_fail else None)])
    if n_fail:
        st.bar_chart(log[log.result == "FAIL"].error_type.value_counts(), horizontal=True, color=ui.CHART_COLORS[2])
    st.dataframe(log, hide_index=True)
    c1, c2 = st.columns(2)
    c1.download_button("Download CSV", log.to_csv(index=False).encode("utf-8-sig"),
                       "verification_log_v1.csv", "text/csv", disabled=log.empty, icon=":material/download:")
    with c2.popover("Clear log"):
        if st.button("Yes, delete all entries"):
            LOG_PATH.unlink(missing_ok=True)
            st.rerun()
    with st.form("manual_log"):
        st.markdown("**Add an entry by hand**")
        f1, f2 = st.columns(2)
        test = f1.text_input("Test", "Edge case")
        target = f2.text_input("Target (employee or department)")
        inp = st.text_input("Input / what you asked")
        out = st.text_area("What the AI answered")
        exp = st.text_input("What it should have answered")
        f3, f4 = st.columns(2)
        res = f3.radio("Result", ["FAIL", "PASS"], horizontal=True, key="manual_result")
        et = f4.selectbox("Error type", ERROR_TYPES, key="manual_et")
        notes = st.text_input("Why it happened / System 2 fix")
        if st.form_submit_button("Add entry"):
            add_log(test=test, target=target, input=inp, ai_output=out, expected=exp, result=res,
                    error_type=et, notes=notes)
            st.rerun()

# ---- 5. System 2 blueprint
STAGE_TONE = {"guard": "high", "draft": "medium", "audit": "low", "regression": "violet"}


def page_system2():
    ui.page_header("04 · MCP Architecture", "System 2 Architecture",
                   "The data sits behind MCP servers, and specialised audit agents check the Analyst's draft before "
                   "HR sees it. Run it on the System 2 page.")
    st.graphviz_chart(ui.graph_dot(P.PIPELINE_DOT))
    st.caption("Solid arrows: the flow of one analysis. Dashed: MCP tool calls. Dotted: findings written to the log.")

    ui.subhead("Failure → fix map")
    fixes = []
    for vid, title in P.FAILURES.items():
        parts = [chip(t[0].split("(")[0], "info", mono=True) + f' <span class="sub">{esc(s["name"])}</span>'
                 for s in P.SERVERS for t in s["tools"] if vid in t[2]]
        parts += [chip(a["name"], "low") for a in P.AGENTS if vid in a["fixes"]]
        fixes.append([Raw(chip(vid, "neutral", mono=True)), title, Raw(chips(parts))])
    ui.show(ui.table(["Log v1.0", "Failure", "System 2 fix"], fixes, ["", "", ""]))

    ui.subhead("MCP servers and tools")
    for s in P.SERVERS:
        with st.expander(f"{s['name']}  ·  {s['source']}", expanded=True):
            ui.show(f'<p class="srv-why">{esc(s["why"])}</p>')
            ui.show(ui.table(["Tool", "Returns", "Fixes"],
                             [[t[0], t[1], Raw(chips([chip(v, "neutral", mono=True) for v in t[2]])) if t[2] else "-"]
                              for t in s["tools"]], ["mono", "muted", ""]))

    ui.subhead("Verification agents")
    cards = "".join(
        f'<div class="card agent"><div class="top"><h4>{esc(a["name"])}</h4>{chip(a["stage"], STAGE_TONE.get(a["stage"], "neutral"), level=True)}</div>'
        f'<p>{esc(a["role"])}</p>'
        + (chips([chip(v, "neutral", mono=True) for v in a["fixes"]]) if a["fixes"] else "") + "</div>"
        for a in P.AGENTS)
    ui.show(f'<div class="grid-3">{cards}</div>')

    ui.subhead("Milestones")
    steps = "".join(f'<div class="card step"><span class="mid">{esc(m)}</span><b>{esc(build)}</b>'
                    f'<div class="done"><em>Done when</em><span>{esc(done)}</span></div></div>'
                    for m, build, done in P.ROADMAP)
    ui.show(f'<div class="steps">{steps}</div>')
    problems = P.check_plan()
    if problems:
        st.error("Plan inconsistencies: " + "; ".join(problems))
    else:
        st.success("Every failure in Verification Log v1.0 is covered by at least one tool or agent.")

# ---------------------------------------------------------------- navigation
def page_system1():
    ui.page_header("02 · System 1 Demo", "System 1 Demo",
                   "One prompt in, one answer out. Pick a department, let the AI flag who may leave, then check its evidence.")
    dash, emp = st.tabs([":material/dashboard: Risk Dashboard", ":material/person_search: Employee Deep-Dive"])
    with dash:
        tab_dash()
    with emp:
        tab_emp()


def page_flaw():
    ui.page_header("03 · Flaw Diagnosis", "Flaw Diagnosis",
                   "Where System 1 goes wrong: a scorecard against planted events, a fairness swap test, and the log of every failure.")
    lab, log_tab = st.tabs([":material/science: Flaw Lab", ":material/fact_check: Verification Log"])
    with lab:
        tab_lab()
    with log_tab:
        tab_log()


def page_system2_run():
    system2_page.render(T, provider, model, api_key, base_url, st.session_state.dept_results)


def page_hr_overview():
    hr_page.page_overview(T)


def page_hr_review():
    hr_page.page_review(T, {"provider": provider, "model": model, "api_key": api_key, "base_url": base_url})


def page_hr_followups():
    hr_page.page_followups(T)


def page_hr_rights():
    hr_page.page_rights(T)


# The HR workspace is the product; the research section shows how it was built and tested.
hr_review = st.Page(page_hr_review, title=L("Department review", "部門檢視"), icon=":material/groups:", url_path="review")
hr_page.PAGES["review"] = hr_review
hr_pages = [st.Page(page_hr_overview, title=L("Overview", "總覽"), icon=":material/space_dashboard:", url_path="overview",
                    default=True),
            hr_review,
            st.Page(page_hr_followups, title=L("Follow-ups", "追蹤紀錄"), icon=":material/checklist:", url_path="follow-ups"),
            st.Page(page_hr_rights, title=L("Employee rights", "員工權利"), icon=":material/how_to_reg:",
                    url_path="employee-rights"),
            st.Page(hr_page.page_privacy, title=L("Data & privacy", "資料與隱私"), icon=":material/shield_person:", url_path="privacy")]
system2_run = st.Page(page_system2_run, title="5 · System 2 Demo", icon=":material/verified_user:", url_path="system2-run")
research_pages = [
    st.Page(page_problem, title="1 · Problem & KPIs", icon=":material/flag:", url_path="problem"),
    st.Page(page_system1, title="2 · System 1 Demo", icon=":material/analytics:", url_path="system1"),
    st.Page(page_flaw, title="3 · Flaw Diagnosis", icon=":material/science:", url_path="flaw"),
    st.Page(page_system2, title="4 · Architecture", icon=":material/account_tree:", url_path="system2"),
    system2_run]
current = st.navigation({L("HR workspace", "HR 工作台"): hr_pages,
                         L("Research & evaluation", "研究與評估（英文）"): research_pages}, position="top")

kpi_strip = st.container()  # filled after the page runs, so it shows the latest results

current.run()

on_hr = current.url_path in {p.url_path for p in hr_pages}
with kpi_strip:
    if on_hr:  # HR sees the product name only; the KPI strip belongs to the research pages
        ui.show('<div class="shell-top"><div class="brand glass"><div class="logo">' + ui.ICONS["logo"] + '</div>'
                '<div><b>Talent Attrition Risk Agent</b><span>' + L("HR workspace", "HR 工作台")
                + '</span></div></div></div>')
    else:
        # The strip follows the page: System 2 numbers on the System 2 page, System 1 numbers everywhere else.
        on_s2 = current.url_path == system2_run.url_path
        live = system2_page.live_values(T) if on_s2 else live_kpis()
        ui.brand_bar([(kid, name, kpi_text(kid, live[kid]), KPI_TARGET_TEXT[kid],
                       {True: "ok", False: "bad", None: None}[kpi_ok(kid, live[kid])])
                      for kid, name in {"K1": "Precision", "K2": "Recall", "K3": "Bad citations",
                                        "K8": "Latency"}.items()],
                     "System 2 · MCP + agents" if on_s2 else "System 1 baseline")

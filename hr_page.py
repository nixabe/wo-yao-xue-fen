"""
The HR workspace: the pages an HR partner works in. Team overview, a follow-up queue, person cards with suggested
next steps, follow-up records, and the data-use settings. The research pages (System 1, flaws, architecture)
live in their own section of the app.

Interface text is in English or Traditional Chinese (i18n.L). What the AI wrote (claims, evidence, auditor reasons)
is shown as written.
"""
import json
import os
from datetime import date

import pandas as pd
import streamlit as st

import hr_governance as G
import hr_playbook as H
import llm
import ui
from i18n import L, dept, lang, zh
from mcp_servers.analytics_server import department_baseline
from system2.agents import is_causal
from system2.chat import Chat
from system2 import usage as U
from system2.coordinator import analyze_sync
from ui import chip, chips, esc  # Raw is read from ui at call time: app.py reloads ui

PAGES = {}          # filled by app.py: "review" -> the Department review page, for jumps from the queue

LEVEL_TONE = {"high": "high", "medium": "medium", "low": "neutral"}
STATUS_TONE = {"confirmed": "low", "uncertain": "medium", "needs review": "violet", "single run": "info"}
FOLLOW_TONE = {"Not started": "high", "Conversation planned": "medium", "In progress": "info",
               "Resolved": "low", "No action needed": "neutral"}


def _pct(v):
    return f"{v:.0%}"


def team_metrics() -> list:
    """metric, column title, format, "elevated" test against the company mean."""
    return [
        ("late_checkout_ratio", L("Late check-outs", "晚下班比例"), _pct, lambda d, c: d >= 0.02 and d > 1.5 * c),
        ("night_message_ratio", L("Night messages", "深夜訊息"), _pct, lambda d, c: d >= 0.01 and d > 1.5 * c),
        ("personal_leave_days", L("Personal leave", "事假"),
         lambda v: f"{v:.1f} " + L("days / person", "天／人"), lambda d, c: d >= 0.3 and d > 1.5 * c),
        ("reply_length_change", L("Reply length", "回覆長度變化"),
         lambda v: f"{(round(v, 2) or 0):+.0%}", lambda d, c: d <= -0.05 and d < c - 0.05),
    ]


def text() -> dict:
    return {**H.localized(zh()), **{f"g_{k}": v for k, v in G.localized(zh()).items()}}


# ---------------------------------------------------------------- who is looking
def role() -> str:
    return st.session_state.get("hr_role", "hr")


def own_department() -> str:
    return st.session_state.get("hr_own_dept", "Sales")


def role_picker(departments: list) -> None:
    """Sidebar: the role whose view the workspace shows. Simulated: the prototype has no sign-in."""
    words = text()
    ui.sidebar_title(L("Viewing as (simulated)", "目前身分（模擬）"))
    current = role()
    chosen = st.selectbox(L("Role", "身分"), G.ROLES, index=G.ROLES.index(current), format_func=words["g_roles"].get,
                          label_visibility="collapsed", key=f"role-{lang()}")
    st.session_state.hr_role = chosen
    if chosen == "manager":
        mine = own_department()
        st.session_state.hr_own_dept = st.selectbox(
            L("Manager of", "所屬部門"), departments, format_func=dept, key=f"own-{lang()}",
            index=departments.index(mine) if mine in departments else 0)
    st.caption(words["g_scope"][chosen] + L(" No sign-in in this prototype: real use sets the role from the "
                                             "company login.", "此原型沒有登入功能，實際使用時由公司帳號決定身分。"))


def departments_for_role(departments: list) -> list:
    return G.visible_departments(role(), own_department(), departments)


def _run_date(result: dict) -> str:
    return result.get("run_at") or H.SAVED_RUN_DATE


def workspace_results(departments: list) -> tuple:
    """({department: result} as the workspace may show it, notes). Results past their retention date are left
    out, people who opted out are removed, and signals the workspace never shows are stripped."""
    data = G.load()
    out_people = G.opted_out(data)
    days = data.get("retention_days", G.RETENTION_DAYS)
    shown, notes = {}, {"expired": [], "opted_out": 0}
    stored = H.load_analyses()
    gone = [d for d, r in stored.items() if G.expired(_run_date(r), retention_days=days)]
    if gone:                                    # past the retention date: delete the stored analysis itself
        H.write_analyses({d: r for d, r in stored.items() if d not in gone})
    for d, r in results(departments).items():
        if d not in departments:
            continue
        if G.expired(_run_date(r), retention_days=days):
            notes["expired"].append(d)
            continue
        people = [i for i in r["employees"] if i["employee_id"] not in out_people]
        notes["opted_out"] += len(r["employees"]) - len(people)
        shown[d] = {**r, "employees": [H.hr_view(i) for i in people],
                    "expires": G.expires_on(_run_date(r), days).isoformat()}
    return shown, notes


def followups() -> dict:
    """Follow-up records, after deleting those past the retention date."""
    kept, _, counts = G.purge(H.load_followups())
    if counts["followups"]:
        H.write_followups(kept)
    return kept


def _workspace_notes(notes: dict) -> None:
    if notes["opted_out"] and G.sees_people(role()):
        st.caption(L(f"{notes['opted_out']} result(s) not shown: the employee asked to be left out.",
                     f"有 {notes['opted_out']} 筆結果不顯示：當事人已申請退出分析。"))
    if notes["expired"]:
        st.caption(L("Past the retention limit and no longer shown: ", "已超過保存期限、不再顯示：")
                   + L(", ", "、").join(dept(d) for d in notes["expired"]))


# ---------------------------------------------------------------- data
@st.cache_data
def _saved_run() -> dict:
    return H.load_saved_run()


@st.cache_data
def team_baselines(departments: tuple) -> dict:
    """Department means, computed in this process by the same code the analytics MCP server runs."""
    return {d: department_baseline(d) for d in departments}


def results(departments: list) -> dict:
    """{department: result}: the latest analysis run in the workspace (kept in data/analyses.json), or the saved
    live run as demo data for a department not analysed yet."""
    out = dict(_saved_run())
    for department, result in H.load_analyses().items():     # saved before the rule-based levels: same rules now
        out[department] = {**result, "employees": H.with_rule_levels(result.get("employees", []))}
    return out


def source_of(result: dict) -> str:
    if result.get("source") == H.SAVED_RUN_LABEL:
        return L("demo data: live run of 2026-12-11", "示範資料（2026-12-11 實測）")
    who = G.localized(zh())["roles"].get(result.get("run_by", ""), "")
    return (L(f"analysis of {result['run_at']}", f"{result['run_at']} 的分析")
            + (L(f", run by {who}", f"，由{who}執行") if who else ""))


def queue(res: dict) -> list:
    """[(department, item)] of everyone who needs attention, most urgent first."""
    rows = [(d, i) for d, r in res.items() for i in r["employees"] if H.needs_attention(i)]
    return sorted(rows, key=lambda x: (H.priority(x[1]), x[0], x[1]["employee_id"]))


def _company_means(base: dict) -> dict:
    people = sum(b["people"] for b in base.values())
    return {m: sum(b["metrics"][m]["mean"] * b["people"] for b in base.values()) / people
            for m, *_ in team_metrics()}


def _status_name(status: str) -> str:
    return {"uncertain": L("uncertain", "結果不一致"), "needs review": L("needs review", "需人工複查")}.get(status, status)


def _signal_chips(item: dict) -> list:
    level = item.get("risk_level")
    out = [chip(L(level.upper(), {"high": "高風險", "medium": "中風險"}[level]), LEVEL_TONE[level], level=True)] \
        if level in ("high", "medium") else []
    out += [chip(text()["signals"].get(t, t), "info") for t in item.get("risk_types", [])]
    if item.get("status") in H.STATUS_GUIDANCE:
        out.append(chip(_status_name(item["status"]), STATUS_TONE.get(item["status"], "neutral"), level=True))
    return out


def _security_notice(e: dict) -> str:
    return L(f"Security notice: record {e['record_id']} ({e['timestamp']}) addressed an AI reader and was withheld "
             "from the analysis. It says nothing about the employee: anyone with access to the account or channel "
             "could have posted it. Pass it to IT security.",
             f"資安提醒：紀錄 {e['record_id']}（{e['timestamp']}）是寫給 AI 看的指令，已在分析前攔下。"
             "它不能當作對這位員工的判斷依據：任何能使用該帳號或頻道的人都可能發出這則訊息。請轉交資安人員。")


def _open(department: str, eid: str | None = None):
    st.session_state.hr_sel = department
    st.session_state.hr_focus = eid
    st.switch_page(PAGES["review"])


def _ai_text_note():
    if zh():
        st.caption("AI 寫的句子、引用的紀錄與審核理由保留英文原文，以便和紀錄逐字對照。")


# ---------------------------------------------------------------- overview
def _team_actions(departments: list, base: dict, company: dict) -> None:
    """Recommendations for department heads, from team averages only: no names."""
    words = text()
    shown = 0
    for d in departments:
        elevated = [(m, t) for m, t, _, high in team_metrics() if high(base[d]["metrics"][m]["mean"], company[m])]
        if not elevated:
            continue
        shown += 1
        with st.container(border=True, key=f"tool-team-{d.lower().replace(' ', '-')}"):
            ui.show(f'<div class="nsteps"><p class="nsteps-head">{esc(dept(d))}</p>'
                    f'<p class="nsteps-who">{L("Above the company average: ", "高於全公司平均：")}'
                    f'{esc(L(", ", "、").join(t for _, t in elevated))} · {L("for the department head", "給部門主管")}</p>'
                    + ui.point_list([words["team"][m] for m, _ in elevated]) + "</div>")
    if not shown:
        st.caption(L("No team stands out from the company average.", "沒有部門明顯高於全公司平均。"))


def page_overview(tables: dict):
    employees = tables["employees"]
    names = dict(zip(employees.employee_id, employees.name))
    titles = dict(zip(employees.employee_id, employees.title))
    all_departments = sorted(employees.department.unique())
    departments = departments_for_role(all_departments)
    res, notes = workspace_results(departments)
    res = {d: r for d, r in res.items() if d in departments}
    follow = followups()
    todo = queue(res)
    states = text()["states"]
    people_view = G.sees_people(role())

    ui.page_header(L("HR workspace", "HR 工作台"), L("This month's people signals", "本月人員訊號"),
                   L("Signals for a conversation, never a verdict. Every point below links to the records it rests "
                     "on, and a person decides what happens next.",
                     "這些是開啟對話的線索，不是判決。每一點都連到它依據的紀錄，下一步由人決定。"))
    if role() == "manager":
        st.info(L(f"Department manager view: only {dept(own_department())} is shown.",
                  f"部門主管視角：只顯示{dept(own_department())}。"))
    elif role() == "executive":
        st.info(L("Executive view: team figures and team recommendations only. No individual is shown.",
                  "高階主管視角：只顯示部門數字與部門建議，不顯示任何個人。"))
    if res:
        sources = sorted({source_of(r) for r in res.values()})
        expiry = min(r["expires"] for r in res.values())
        st.caption(L("Showing: ", "資料來源：") + "; ".join(sources)
                   + L(f" · {len(res)} of {len(departments)} departments analysed · kept until {expiry}",
                       f" · 已分析 {len(res)}／{len(departments)} 個部門 · 保存至 {expiry}"))
    _workspace_notes(notes)

    if people_view and res:
        at_risk = sum(i["risk_level"] in ("high", "medium") for _, i in todo)
        to_check = sum(i["status"] in H.STATUS_GUIDANCE for _, i in todo)
        open_items = sum(H.followup_status(follow, i["employee_id"]) in H.OPEN_STATES for _, i in todo)
        events = [e for r in res.values() for e in r.get("security_events", [])]
        ui.stats([(L("Need a conversation", "需要談話"), at_risk, "high" if at_risk else "low",
                   L("high or medium risk", "高或中風險")),
                  (L("Key people", "關鍵人物"), sum(i["risk_types"] == ["key_person"] for _, i in todo), None,
                   L("continuity risk", "業務延續風險")),
                  (L("To check by hand", "需人工確認"), to_check, "medium" if to_check else None,
                   L("runs disagree or numbers do not support", "結果不一致或統計不支持")),
                  (L("Open follow-ups", "未結案追蹤"), open_items, "key",
                   L(f"of {len(todo)} in the queue", f"名單共 {len(todo)} 人")),
                  (L("Security notices", "資安提醒"), len(events), "high" if events else None,
                   L("not about any employee", "與員工表現無關"))])

    if res:
        digest = H.weekly_digest(res, follow, date.today().isoformat(), zh(), people_view)
        c1, c2 = st.columns([1, 2], vertical_alignment="center")
        c1.download_button(L("Weekly digest", "本週摘要"), digest.encode("utf-8"), f"digest-{date.today()}.md",
                           "text/markdown", icon=":material/mail:", width="stretch")
        c2.caption(L("Paste it into an email or a Teams or Slack channel. It holds counts and employee IDs only, "
                     "never names or anything written about a person.",
                     "可以直接貼到 email、Teams 或 Slack。只含人數與員工編號，不含姓名或任何關於個人的內容。"))
        with st.expander(L("Preview the digest", "預覽摘要")):
            st.markdown(digest)

    ui.subhead(L("Teams", "團隊"))
    st.caption(L("Department averages, not individuals. Start here: a pattern across a team is a workload or "
                 "management question for the department head, not a list of names.",
                 "這裡是部門平均，不是個人。建議從這裡開始：整個團隊出現的模式，是要和部門主管討論的工作量或管理問題，"
                 "而不是一份名單。"))
    base = team_baselines(tuple(all_departments))
    company = _company_means(base)
    metrics = team_metrics()
    rows = []
    for d in departments:
        items = res.get(d, {}).get("employees", [])
        flagged = [i for i in items if H.needs_attention(i)]
        cells = []
        for metric, _, fmt, high in metrics:
            v = base[d]["metrics"][metric]["mean"]
            cells.append(ui.Raw(chip(fmt(v), "medium")) if high(v, company[metric]) else fmt(v))
        in_queue = (ui.Raw(chip(len(flagged), "high" if flagged else "neutral")) if d in res
                    else L("not analysed", "未分析"))
        rows.append([dept(d), base[d]["people"], *([in_queue] if people_view else []), *cells])
    ui.show(ui.table([L("Department", "部門"), L("People", "人數"),
                      *([L("In queue", "待追蹤")] if people_view else []), *[t for _, t, *_ in metrics]], rows))
    st.caption(L("Company averages: ", "全公司平均：") + " · ".join(f"{t} {fmt(company[m])}" for m, t, fmt, _ in metrics)
               + L(". Highlighted: well above the company average.", "。標色：明顯高於全公司平均。"))

    ui.subhead(L("Team recommendations", "部門層級建議"))
    st.caption(L("Fix the conditions before talking to individuals: these come from team averages only.",
                 "先改善環境，再找個人談：以下只根據部門平均，不涉及任何個人。"))
    _team_actions(departments, base, company)

    outcomes = H.outcome_counts({e: r for e, r in follow.items()
                                 if e in employees.employee_id.values
                                 and employees.set_index("employee_id").loc[e, "department"] in departments})
    if outcomes:
        ui.subhead(L("What the follow-ups achieved", "追蹤成效"))
        o_names = text()["outcomes"]
        ui.stats([(o_names[o], n, "medium" if o == "Signal was wrong" else ("high" if o == "Left the company"
                                                                             else "low"), "")
                  for o, n in outcomes.items()])
        if outcomes.get("Signal was wrong"):
            st.caption(L("'Signal was wrong' is fed back to the team that maintains the analysis.",
                         "「訊號有誤」會回饋給維護分析的團隊，用來改進判斷。"))
    if people_view:
        _track_record(res, follow)

    if not people_view:
        return
    if not res:
        st.info(L("No analysis yet. Open Department review and run one.", "還沒有分析結果。請到「部門檢視」執行分析。"))
        return
    ui.subhead(L(f"Follow-up queue · {len(todo)}", f"待追蹤名單 · {len(todo)}"))
    st.caption(L("Opening a person asks for the purpose and records the look in the view log.",
                 "開啟個人結果前需選擇用途，並記錄在查閱紀錄中。"))
    if not todo:
        st.success(L("Nobody needs follow-up in the analysed departments.", "已分析的部門中沒有需要追蹤的人。"))
    for d, item in todo:
        eid = item["employee_id"]
        state = H.followup_status(follow, eid)
        tone = item["risk_level"] if item["risk_level"] in ("high", "medium") else "low"
        with st.container(border=True, key=f"card-risk-{tone}-q-{eid.lower()}"):
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            with c1:
                ui.show(f'<div class="who">{ui.avatar(names.get(eid, "?"), eid)}'
                        f'<div class="nm"><b>{esc(names.get(eid, eid))}</b><span>{esc(eid)} · '
                        f'{esc(titles.get(eid, ""))} · {esc(dept(d))}</span></div>'
                        f'{chips(_signal_chips(item) + [chip(states[state], FOLLOW_TONE[state])])}</div>')
            if c2.button(L("Open", "開啟"), key=f"open-{eid}", icon=":material/arrow_forward:", width="stretch"):
                _open(d, eid)

    for e in [e for r in res.values() for e in r.get("security_events", [])]:
        st.error(_security_notice(e))


# ---------------------------------------------------------------- department review
def _run(department: str, ids: list, settings: dict, runs: int) -> None:
    def factory(system, tools, **sampling):
        return Chat(settings["provider"], settings["model"], settings["api_key"], system, tools,
                    settings["base_url"], **sampling)

    judge = None
    if llm.default_judge() == "Clef-Flash":
        from system2.clef import ClefJudge
        judge = ClefJudge(llm.CLEF_BASE_URL, os.environ.get("CLEF_API_KEY", ""))
    direct = st.session_state.get("hr_dm_pref", True)
    ids = [i for i in ids if i not in G.opted_out()]       # an opt-out request takes effect at the next analysis
    try:
        with st.spinner(L(f"Analysing {department}: drafts, then every claim is checked. This takes a few minutes.",
                          f"正在分析{dept(department)}：先產生草稿，再逐句查核，需要幾分鐘。")):
            result = analyze_sync(ids, factory, runs=runs, label=department, judge=judge, direct_messages=direct)
    except Exception as exc:
        st.error(L(f"The analysis failed: {exc}", f"分析失敗：{exc}"))
        return
    H.save_analysis(department, result, role())
    G.log_access(role(), department, "", ids, action="analysis")
    st.toast(L(f"Analysis of {department} saved. It replaces the previous one.",
               f"{dept(department)}的分析已儲存，取代上一次的結果。"))


def _cost_line(result: dict, tables: dict, ids: list) -> None:
    """What the analysis cost next to the reading it replaces. Results saved before tokens were counted say nothing."""
    screened = len(result.get("screened_out") or [])
    if screened:
        read = max(0, len(ids) - screened)
        st.caption(L(f"The AI read {read} of {len(ids)} people. For the other {screened} no statistical criterion is "
                     "met, so no label could stand and no model was needed.",
                     f"AI 只讀了 {len(ids)} 人中的 {read} 人。其他 {screened} 人沒有任何統計條件成立，"
                     "不可能被標記，所以不需要用模型。"))
    usage = result.get("usage")
    if not usage:
        return
    records = U.records_of(tables, ids)
    hours = U.reading_hours(records)
    usd = U.cost(usage, st.session_state.get("price_in", 0.0), st.session_state.get("price_out", 0.0))
    tokens = f"{usage['total_tokens']:,}"
    price = (f" ≈ US${usd:.3f}" if usd is not None
             else L(" (enter prices under Cost in the sidebar to see the amount)", "（在側欄「費用」填入單價即可換算金額）"))
    st.caption(L(f"Cost of this analysis: {tokens} tokens{price}. Reading the {records:,} records by hand takes about "
                 f"{hours:.1f} hours. One analysis covers 30 days, so this is the department's monthly cost.",
                 f"這次分析的成本：{tokens} 個 token{price}。人工讀完這 {records:,} 筆紀錄約需 {hours:.1f} 小時。"
                 "一次分析涵蓋 30 天，所以這也是這個部門每月的成本。"))


SOURCE_NAMES = {"message": ("Chat", "對話"), "statistics": ("Numbers", "統計"), "attendance": ("Attendance", "出勤"),
                "ticket": ("Tickets", "工單")}
SOURCE_TONE = {"message": "violet", "statistics": "info", "attendance": "neutral", "ticket": "neutral"}


def _checked_line(item: dict) -> str:
    """How the card was checked, in one line: what makes it more than one AI answer."""
    votes = (item.get("votes") or "").split(" ")[0]
    parts = []
    if votes and "/" in votes:
        agree, total = votes.split("/")
        parts.append(L(f"{agree} of {total} drafts agree", f"{total} 份草稿中 {agree} 份一致")
                     if item.get("risk_level") in ("high", "medium") else L(f"{total} drafts", f"{total} 份草稿"))
    parts.append(L(f"{len(item.get('claims', []))} sentences confirmed against their records",
                   f"{len(item.get('claims', []))} 句已對照原始紀錄確認"))
    if item.get("rejected"):
        parts.append(L(f"{len(item['rejected'])} removed", f"刪除 {len(item['rejected'])} 句無法證實的內容"))
    if item.get("vetoed"):
        parts.append(L(f"{len(item['vetoed'])} label vetoed by the numbers", f"統計否決 {len(item['vetoed'])} 個標籤"))
    return " · ".join(parts)


def _fact(claim: dict) -> str:
    tags = "".join(chip(L(*SOURCE_NAMES[k]), SOURCE_TONE[k]) for k in H.claim_sources(claim))
    return f'<li>{esc(claim["text"])} <span class="src">{tags}</span></li>'


def _person_card(item: dict, profile: dict, follow: dict, purpose: str, department: str):
    eid = item["employee_id"]
    words = text()
    tone = item["risk_level"] if item["risk_level"] in ("high", "medium") else "low"
    with st.container(border=True, key=f"card-risk-{tone}-hr-{eid.lower()}"):
        ui.show(f'<div class="who">{ui.avatar(profile["name"], eid)}'
                f'<div class="nm"><b>{esc(profile["name"])}</b><span>{esc(eid)} · {esc(profile["title"])} · '
                f'{esc(profile["tenure_years"])} {L("years", "年")}</span></div>{chips(_signal_chips(item))}</div>')
        ui.show(f'<p class="checked">{ui.ICONS["ok"]}<span>{L("How this was checked: ", "查核過程：")}'
                f'{esc(_checked_line(item))}</span></p>')
        reason = H.level_reason(item, zh())
        if reason:
            ui.show(f'<p class="checked">{ui.ICONS["ok"]}<span>{L("Why this level: ", "為什麼是這個等級：")}'
                    f'{esc(reason)}</span></p>')

        left, right = st.columns(2, gap="large")
        with left:          # what the records show
            ui.subhead(L("What the records show", "紀錄顯示的事實"))
            points = [c for c in item.get("claims", []) if not is_causal(c)]
            if points:
                ui.show('<ul class="summary facts">' + "".join(_fact(c) for c in points) + "</ul>")
            else:
                ui.show(f'<p class="summary">{esc(item.get("summary", ""))}</p>')
            from_chat = H.read_from_messages(item)
            if from_chat:
                st.caption(L(f"{from_chat} of these come from reading chat messages: context the numbers alone do "
                             "not show. This is what the AI adds; the numbers only decide which labels may stand.",
                             f"其中 {from_chat} 項來自閱讀對話內容，是光看數字看不出來的情境。這是 AI 的貢獻；"
                             "統計數字只負責決定哪些標籤可以成立。"))

        with right:         # why, and the records behind it
            ui.subhead(L("Why and evidence", "原因與證據"))
            ui.show(f'<p class="summary"><b>{L("Why:", "原因：")}</b> {esc(item.get("reason", ""))}</p>')
            if item.get("vetoed"):
                st.caption(L("Labels the statistics do not support: ", "統計數字不支持的標籤：")
                           + "; ".join(f"{words['signals'].get(v['risk_type'], v['risk_type'])}: {v['reason']}"
                                       for v in item["vetoed"]))
            n = len(item.get("evidence", []))
            with st.expander(L(f"Evidence · {n} records", f"證據 · {n} 筆紀錄")):
                ui.show(ui.evidence_list(item.get("evidence", [])))
            if item.get("rejected"):
                with st.expander(L(f"Removed by the checks · {len(item['rejected'])}",
                                   f"被查核刪除的內容 · {len(item['rejected'])}")):
                    st.caption(L("Sentences the AI wrote that the auditors could not confirm. They are not shown "
                                 "with the facts.", "AI 寫了、但查核無法證實的句子，不會列在事實裡。"))
                    st.dataframe(pd.DataFrame(item["rejected"])[["auditor", "claim", "reason"]], hide_index=True)

        # What to do spans the card, below the facts and the evidence.
        ui.subhead(L("Suggested next steps", "建議的下一步"))
        if item.get("status") in H.STATUS_GUIDANCE:
            st.warning(words["guidance"][item["status"]])
        steps = H.next_steps(item, zh())
        for n, (title, play) in enumerate(steps):
            with st.container(border=True, key=f"tool-steps-{eid.lower()}-{n}"):
                ui.show(f'<div class="nsteps"><p class="nsteps-head">{esc(title)}</p>'
                        f'<p class="nsteps-who">{L("Who: ", "負責：")}{esc(play["who"])}</p>'
                        + ui.point_list(play["steps"])
                        + f'<p class="nsteps-avoid"><b>{L("Avoid: ", "避免：")}</b>{esc(play["avoid"])}</p></div>')
        if not steps and item.get("status") not in H.STATUS_GUIDANCE:
            st.caption(L("No confirmed signal. No step needed.", "沒有經確認的訊號，不需採取行動。"))

        # The follow-up record sits below both columns, in a compact panel of its own.
        entry = follow.get(eid, {})
        ui.subhead(L("Follow-up", "追蹤"))
        with st.container(key=f"tool-follow-{eid.lower()}"), st.form(f"follow-{eid}", border=False):
            c1, c2, c3 = st.columns(3)
            # The language is part of the key: a keyed selectbox keeps showing its old option texts otherwise.
            status = c1.selectbox(L("Status", "狀態"), H.FOLLOWUP_STATES, key=f"fs-{eid}-{lang()}",
                                  format_func=lambda s: words["states"][s],
                                  index=H.FOLLOWUP_STATES.index(entry.get("status", "Not started")))
            owner = c2.text_input(L("Owner", "負責人"), value=entry.get("owner", ""), key=f"fo-{eid}",
                                  placeholder=L("e.g. Sales manager", "例如：業務部主管"))
            when = c3.date_input(L("Next check", "下次檢查"), value=date.fromisoformat(entry["next_date"])
                                 if entry.get("next_date") else None, key=f"fd-{eid}")
            outcome = st.selectbox(L("Outcome (when closing)", "結果（結案時填寫）"), H.OUTCOMES,
                                   key=f"fr-{eid}-{lang()}", format_func=lambda o: words["outcomes"][o],
                                   index=H.OUTCOMES.index(entry.get("outcome", "")))
            note = st.text_area(L("Note", "紀錄"), height=80, key=f"fn-{eid}",
                                placeholder=L("What was agreed. Facts, not judgements.", "雙方約定了什麼。寫事實，不寫評價。"))
            if st.form_submit_button(L("Save follow-up", "儲存追蹤"), icon=":material/save:"):
                H.save_followup(eid, status, owner, when.isoformat() if when else "", note, outcome)
                G.log_access(role(), department, purpose, [eid], action="follow-up")
                st.toast(L(f"Saved follow-up for {profile['name']}", f"已儲存 {profile['name']} 的追蹤紀錄"))
                del st.session_state[f"fn-{eid}"]      # the note is in the history now; start the next one empty
                st.rerun()
        if entry.get("history"):
            with st.expander(L(f"History · {len(entry['history'])}", f"歷程 · {len(entry['history'])}")):
                for h in reversed(entry["history"]):
                    st.markdown(f"**{h['time']}** · {words['states'].get(h['status'], h['status'])}"
                                + (f"  \n{h['note']}" if h["note"] else ""))
        _disagree_panel(eid, department, purpose, item)


def _disagree_panel(eid: str, department: str, purpose: str, item: dict) -> None:
    """HR can say the result is wrong, and why. The result is not changed: the case is kept for the team that
    maintains the analysis and counts in the track record on the Overview."""
    words = text()
    current = H.active_disagreement(H.load_feedback(), eid)
    if current:
        note = f" · {current['note']}" if current.get("note") else ""
        st.info(L(f"HR disagreed with this result on {current['time']}: {words['reasons'][current['reason']]}{note}",
                  f"HR 已於 {current['time']} 表示不同意這個結果：{words['reasons'][current['reason']]}{note}"))
        if st.button(L("Withdraw the disagreement", "撤回不同意"), key=f"dw-{eid}", icon=":material/undo:"):
            H.withdraw_disagreement(eid)
            st.rerun()
        return
    with st.expander(L("Disagree with this result?", "不同意這個判斷？")):
        st.caption(L("Tell the team what the analysis cannot see. The result stays as it is; the case is kept as a "
                     "test case and counts in the signal track record on the Overview.",
                     "告訴維護團隊分析看不到的情況。結果本身不會被改掉；這個案例會存成測試案例，並計入總覽的「訊號準確度」。"))
        with st.form(f"disagree-{eid}", border=False):
            reason = st.selectbox(L("Reason", "原因"), H.DISAGREE_REASONS, key=f"dr-{eid}-{lang()}",
                                  format_func=lambda r: words["reasons"][r])
            note = st.text_area(L("What the records do not show (optional)", "紀錄沒有呈現的情況（選填）"), height=70,
                                key=f"dn-{eid}", placeholder=L("Facts, not judgements. No health details.",
                                                               "寫事實，不寫評價；不要寫健康細節。"))
            if st.form_submit_button(L("Record the disagreement", "記錄不同意"), icon=":material/thumb_down:"):
                H.save_disagreement(eid, department, item, reason, note, role())
                G.log_access(role(), department, purpose, [eid], action="disagreement")
                st.rerun()


def _track_record(res: dict, follow: dict) -> None:
    """How often HR found the signals useful or wrong, per signal, so that trust can follow the record."""
    items = {i["employee_id"]: i for r in res.values() for i in r["employees"] if H.needs_attention(i)}
    feedback = H.load_feedback()
    record = H.track_record(items, follow, feedback)
    judged = {t: v for t, v in record["signals"].items() if v["useful"] + v["wrong"]}
    if not judged and not record["disagreed"]:
        return
    ui.subhead(L("How the signals held up", "訊號準確度"))
    st.caption(L("Useful: the follow-up was closed with an outcome other than 'Signal was wrong'. Wrong: HR disagreed "
                 "or closed it as 'Signal was wrong'. Open cases are not counted. Trust a signal as far as its record.",
                 "有用：追蹤以「訊號有誤」以外的結果結案。有誤：HR 表示不同意，或以「訊號有誤」結案。未結案的不計。"
                 "對每種訊號的信任，應該跟著它的紀錄走。"))
    names = text()["signals"]
    stats = [(L("HR disagreed", "HR 不同意"), f"{record['disagreed']}/{record['flagged']}",
              "medium" if record["disagreed"] else "low", L("of the people flagged", "被標記的人中"))]
    for t, v in judged.items():
        n = v["useful"] + v["wrong"]
        stats.append((names.get(t, t), f"{v['useful']}/{n}", "low" if v["useful"] >= v["wrong"] else "medium",
                      L(f"useful in {v['useful']} of {n} closed cases", f"{n} 件已判斷中 {v['useful']} 件有用")))
    ui.stats(stats)
    rows = H.disagreement_rows(feedback)
    if rows:
        st.download_button(L("Download the disagreements (test cases, CSV)", "下載不同意的案例（測試案例，CSV）"),
                           pd.DataFrame(rows).to_csv(index=False).encode("utf-8-sig"), "disagreements.csv",
                           "text/csv", icon=":material/download:")


def _purpose_gate(department: str, items: list, focus: str | None) -> str | None:
    """Ask why individual results are opened, once per department and session, and log the look at the people
    that purpose shows. Returns the purpose, or None while the HR partner has not chosen one."""
    chosen = st.session_state.setdefault("hr_purpose", {}).get(department)
    words = text()
    if chosen:
        c1, c2 = st.columns([4, 1], vertical_alignment="center")
        c1.caption(L(f"Purpose of this look: {words['g_purposes'][chosen]}. Shown: "
                     f"{words['g_purpose_scope'][chosen][0].lower() + words['g_purpose_scope'][chosen][1:]} "
                     "Recorded in the view log.",
                     f"本次查看用途：{words['g_purposes'][chosen]}。只顯示{words['g_purpose_scope'][chosen]}"
                     "已記錄在查閱紀錄中。"))
        if c2.button(L("Change", "更改用途"), key=f"purpose-reset-{department}", width="stretch"):
            st.session_state.hr_purpose.pop(department, None)
            st.rerun()
        return chosen
    with st.container(border=True, key=f"tool-purpose-{department.lower().replace(' ', '-')}"):
        ui.subhead(L("Why are you opening individual results?", "為什麼要查看個人結果？"))
        st.caption(L("The purpose decides whom you see: only the people that purpose needs. Only supportive purposes "
                     "exist; the results must not be used for performance reviews, pay, promotion or dismissal. Your "
                     "role, the purpose and the people shown are written to the view log, which the employees "
                     "concerned can ask to see.",
                     "用途決定你看得到誰：只顯示這個用途需要的人。只有關心與支持的用途可選；結果不可用於績效考核、"
                     "薪資、升遷或解僱。你的身分、用途和看到的人，會寫入查閱紀錄，當事人可以申請查看。"))
        counts = {p: sum(G.fits_purpose(i, p) for i in items) for p in G.PURPOSES}
        focus_item = next((i for i in items if i["employee_id"] == focus), None)
        default = G.purpose_for(focus_item) if focus_item else next((p for p in G.PURPOSES if counts[p]),
                                                                     G.PURPOSES[0])
        with st.form(f"purpose-{department}", border=False):
            pick = st.radio(L("Purpose", "用途"), G.PURPOSES, index=G.PURPOSES.index(default),
                            format_func=lambda p: words["g_purposes"][p] + L(f"  ·  {counts[p]} "
                                                                              + ("person" if counts[p] == 1 else "people"),
                                                                              f"  ·  {counts[p]} 人"),
                            captions=[words["g_purpose_scope"][p] for p in G.PURPOSES],
                            label_visibility="collapsed", key=f"purpose-pick-{department}-{lang()}-{focus}")
            if st.form_submit_button(L("Show individual results", "顯示個人結果"), icon=":material/visibility:"):
                shown = [i["employee_id"] for i in items if G.fits_purpose(i, pick)]
                if shown:
                    G.log_access(role(), department, pick, shown)
                st.session_state.hr_purpose[department] = pick
                st.rerun()
    return None


def page_review(tables: dict, settings: dict):
    employees = tables["employees"]
    all_departments = sorted(employees.department.unique())
    departments = departments_for_role(all_departments)
    profiles = employees.set_index("employee_id").to_dict("index")

    ui.page_header(L("HR workspace", "HR 工作台"), L("Department review", "部門檢視"),
                   L("Each card shows only sentences the checks confirmed, the records behind them, and what to do next.",
                     "每張卡片只顯示通過查核的句子、背後的紀錄，以及接下來可以怎麼做。"))
    if not G.sees_people(role()):
        st.info(L("The executive view shows no individual results. Team figures and recommendations are on the "
                  "Overview.", "高階主管視角不顯示個人結果。部門數字與建議請見「總覽」。"))
        return
    res, notes = workspace_results(departments)
    with st.container(border=True, key="tool-hr"):
        c1, c2, c3 = st.columns([2.4, 1, 1.6], vertical_alignment="bottom")
        current = st.session_state.get("hr_sel", "Sales")
        chosen = c1.selectbox(L("Department", "部門"), departments, format_func=dept,
                              index=departments.index(current) if current in departments else 0,
                              disabled=len(departments) == 1)
        if chosen != current:
            st.session_state.hr_focus = None
        st.session_state.hr_sel = chosen
        runs = c2.number_input(L("Drafts", "草稿數"), 1, 5, 3,
                               help=L("The AI drafts this many times; disagreement is shown as 'uncertain'.",
                                      "AI 會寫這麼多份草稿；彼此不一致時標示為「結果不一致」。"))
        ids = employees[employees.department == chosen].employee_id.tolist()
        if c3.button(L("Run a new analysis", "重新分析"), icon=":material/refresh:", width="stretch"):
            _run(chosen, ids, settings, runs)
            res, notes = workspace_results(departments)
        direct = st.session_state.get("hr_dm_pref", True)
        st.caption(L(f"Uses the model in the sidebar. Private messages: {'included' if direct else 'excluded'} "
                     "(change under Data & privacy). People who opted out are left out.",
                     f"使用側欄選擇的模型。私訊：{'包含' if direct else '排除'}（可在「資料與隱私」修改）。"
                     "已申請退出的人不會被分析。"))

    result = res.get(chosen)
    _workspace_notes(notes)
    if result is None:
        st.info(L("This department has no analysis within the retention period. Choose a model in the sidebar and "
                  "press Run a new analysis.", "這個部門在保存期限內沒有分析結果。請在側欄選擇模型，再按「重新分析」。"))
        return
    st.caption(L("Showing: ", "資料來源：") + source_of(result)
               + (L(f" · {result['runs']} drafts", f" · {result['runs']} 份草稿") if result.get("runs") else "")
               + ("" if result.get("direct_messages", True) else L(" · private messages excluded", " · 已排除私訊"))
               + L(f" · kept until {result['expires']}", f" · 保存至 {result['expires']}"))
    _cost_line(result, tables, ids)
    if result.get("direct_messages", True) and not st.session_state.get("hr_dm_pref", True):
        st.warning(L("Private messages are switched off, but this result was made with them. Run a new analysis to "
                     "apply the switch.", "私訊已關閉，但目前顯示的結果是包含私訊時產生的。請重新分析，開關才會生效。"))
    for e in result.get("security_events", []):
        st.error(_security_notice(e))
    if result.get("failed_runs"):
        st.warning(L(f"{len(result['failed_runs'])} draft(s) failed and were left out.",
                     f"有 {len(result['failed_runs'])} 份草稿失敗，未納入結果。"))

    base = team_baselines(tuple(all_departments))
    company = _company_means(base)
    ui.stats([(t, fmt(base[chosen]["metrics"][m]["mean"]),
               "medium" if high(base[chosen]["metrics"][m]["mean"], company[m]) else None,
               L("company ", "全公司 ") + fmt(company[m])) for m, t, fmt, high in team_metrics()])

    focus = st.session_state.get("hr_focus")
    items = sorted([i for i in result["employees"] if H.needs_attention(i)],
                   key=lambda i: (i["employee_id"] != focus, H.priority(i), i["employee_id"]))
    quiet = len(ids) - len(items)
    if not items:
        st.success(L(f"No one in {chosen} needs follow-up.", f"{dept(chosen)}沒有需要追蹤的人。"))
        return
    st.caption(L(f"{len(items)} {'person needs' if len(items) == 1 else 'people need'} attention; {quiet} others "
                 "have no signal and are not listed.",
                 f"{len(items)} 人需要關注；其他 {quiet} 人沒有訊號，不列出。"))
    purpose = _purpose_gate(chosen, items, focus)
    if purpose is None:
        return
    in_scope = [i for i in items if G.fits_purpose(i, purpose)]
    if focus and focus not in {i["employee_id"] for i in in_scope} and focus in {i["employee_id"] for i in items}:
        st.info(L(f"{focus} is not covered by this purpose. Change the purpose to see them.",
                  f"{focus} 不在這個用途的範圍內。如需查看，請更改用途。"))
    if not in_scope:
        st.info(L("Nobody in this department is needed for this purpose. Change the purpose if you need another view.",
                  "這個部門沒有這個用途需要查看的人。如需其他資料，請更改用途。"))
        return
    if len(in_scope) < len(items):
        st.caption(L(f"This purpose shows {len(in_scope)} of the {len(items)} people who need attention.",
                     f"此用途顯示需要關注的 {len(items)} 人中的 {len(in_scope)} 人。"))
    _ai_text_note()
    follow = followups()
    for item in in_scope:
        _person_card(item, profiles.get(item["employee_id"], {"name": item["employee_id"], "title": "",
                                                               "tenure_years": ""}),
                     follow, purpose, chosen)


# ---------------------------------------------------------------- follow-ups
def page_followups(tables: dict):
    employees = tables["employees"].set_index("employee_id")
    states = text()["states"]
    ui.page_header(L("HR workspace", "HR 工作台"), L("Follow-ups", "追蹤紀錄"),
                   L("What was agreed with each person and when to check again. Kept on this computer only.",
                     "和每個人約定了什麼、何時再檢查。只存在這台電腦上。"))
    if not G.sees_people(role()):
        st.info(L("The executive view shows no individual follow-ups. Outcomes in total are on the Overview.",
                  "高階主管視角不顯示個人追蹤紀錄。整體成效請見「總覽」。"))
        return
    visible = set(departments_for_role(sorted(employees.department.unique())))
    records = {e: r for e, r in followups().items()
               if e not in employees.index or employees.loc[e, "department"] in visible}
    if not records:
        st.info(L("No follow-up saved yet. Open a person in Department review and save one.",
                  "還沒有追蹤紀錄。請在「部門檢視」開啟一位員工並儲存。"))
        return
    cols = {"employee": L("employee", "員工"), "department": L("department", "部門"), "status": L("status", "狀態"),
            "owner": L("owner", "負責人"), "next": L("next check", "下次檢查"), "outcome": L("outcome", "結果"),
            "note": L("last note", "最新紀錄"),
            "updated": L("updated", "更新時間")}
    rows = []
    for eid, e in records.items():
        rows.append({"employee": f"{eid} · {employees.loc[eid, 'name']}" if eid in employees.index else eid,
                     "department": dept(employees.loc[eid, "department"]) if eid in employees.index else "",
                     "state": e["status"], "status": states.get(e["status"], e["status"]),
                     "owner": e.get("owner", ""), "next": e.get("next_date", ""),
                     "outcome": text()["outcomes"][e["outcome"]] if e.get("outcome") else "",
                     "note": e["history"][-1]["note"] if e.get("history") else "", "updated": e.get("updated", "")})
    df = pd.DataFrame(rows).sort_values(["state", "next"])
    show_open, show_all = L("Open", "未結案"), L("All", "全部")
    if st.segmented_control(L("Show", "顯示"), [show_open, show_all], default=show_open) == show_open:
        df = df[df.state.isin(H.OPEN_STATES)]
    overdue = df[(df["next"] != "") & (df["next"] < date.today().isoformat()) & df.state.isin(H.OPEN_STATES)]
    if len(overdue):
        st.warning(L(f"{len(overdue)} follow-up(s) past their next check date.", f"有 {len(overdue)} 筆追蹤已超過下次檢查日期。"))
    df = df.drop(columns="state").rename(columns=cols)
    st.dataframe(df, hide_index=True, width="stretch")
    st.download_button(L("Download CSV", "下載 CSV"), df.to_csv(index=False).encode("utf-8-sig"), "followups.csv",
                       "text/csv", icon=":material/download:")
    st.caption(L(f"Stored in {H.followup_path().name} in the data folder, which is not committed to the repository. "
                 f"Records not updated for {G.RETENTION_DAYS} days are deleted.",
                 f"存在 data 資料夾的 {H.followup_path().name}，不會上傳到 repository。"
                 f"超過 {G.RETENTION_DAYS} 天未更新的紀錄會自動刪除。"))


# ---------------------------------------------------------------- employee rights
def _notice() -> list:
    """The notice the company publishes to employees before any analysis."""
    return [
        (L("What is analysed", "分析哪些資料"),
         L("Work chat in company channels, tickets and attendance of the past month. Private messages only if the "
           "company has switched them on. Never names, gender or age: the AI sees employee IDs.",
           "過去一個月公司頻道的工作對話、工單與出勤。私訊只有在公司開啟時才分析。不會使用姓名、性別、年齡：AI 只看到員工編號。")),
        (L("Why", "為什麼分析"),
         L("To notice early when someone may be overloaded, thinking of leaving, or carrying a system alone, so that "
           "the company can offer support and fix team conditions.",
           "及早發現有人可能過勞、考慮離職，或獨自扛著某個系統，讓公司能提供支持、改善團隊環境。")),
        (L("What it is never used for", "絕不會用在哪裡"),
         L("Performance reviews, pay, promotion, dismissal or discipline. The workspace does not show performance "
           "signals at all.", "績效考核、薪資、升遷、解僱或懲處。工作台根本不顯示績效相關的訊號。")),
        (L("Who sees results", "誰看得到結果"),
         L("HR partners. Department managers see only their own team. Executives see team figures, never names. "
           "Every look at individual results is logged with its purpose.",
           "HR 夥伴。部門主管只看得到自己的團隊。高階主管只看部門數字，看不到姓名。每次查看個人結果都會記錄用途。")),
        (L("How long it is kept", "保存多久"),
         L(f"{G.RETENTION_DAYS} days for results and follow-ups; {G.ACCESS_LOG_DAYS} days for the view log.",
           f"分析結果與追蹤紀錄保存 {G.RETENTION_DAYS} 天；查閱紀錄保存 {G.ACCESS_LOG_DAYS} 天。")),
        (L("Your rights", "你的權利"),
         L("See what the system holds about you and who looked at it, correct a record, contest a result, or be "
           "left out of future analyses. Ask your HR partner; requests are logged below.",
           "查看系統中關於你的資料與誰看過、更正紀錄、對結果提出異議，或退出之後的分析。請向 HR 夥伴提出，申請會記錄在下方。")),
    ]


def page_rights(tables: dict):
    employees = tables["employees"]
    names = dict(zip(employees.employee_id, employees.name))
    words = text()
    ui.page_header(L("HR workspace", "HR 工作台"), L("Employee rights", "員工權利"),
                   L("What employees are told in advance, and how their requests are handled.",
                     "事先告知員工的內容，以及如何處理員工的申請。"))
    ui.subhead(L("Notice to employees", "給員工的告知"))
    st.caption(L("Published to every employee before the first analysis.", "在第一次分析前公告給所有員工。"))
    with st.container(border=True, key="tool-notice"):
        ui.show("".join(f'<p class="nsteps-head">{esc(h)}</p><p class="nsteps-who">{esc(t)}</p>'
                        for h, t in _notice()))

    if not G.handles_requests(role()):
        st.info(L("Employee requests are handled by HR partners. Switch the role in the sidebar to HR partner.",
                  "員工申請由 HR 夥伴處理。請在側欄把身分切換為「HR 夥伴」。"))
        return
    data = G.load()
    label = lambda e: f"{e} · {names.get(e, '')}"          # noqa: E731

    ui.subhead(L("Log a request", "登記一筆申請"))
    with st.container(key="tool-follow-request"), st.form("request", border=False, clear_on_submit=True):
        c1, c2 = st.columns(2)
        who = c1.selectbox(L("Employee", "員工"), employees.employee_id.tolist(), format_func=label)
        kind = c2.selectbox(L("Request", "申請"), G.REQUEST_TYPES, format_func=words["g_requests"].get,
                            key=f"req-kind-{lang()}")
        note = st.text_area(L("Details", "說明"), height=70,
                            placeholder=L("What the employee asked for, in their words.", "員工提出的內容，盡量用他的原話。"))
        if st.form_submit_button(L("Log request", "登記申請"), icon=":material/add:"):
            req = G.add_request(who, kind, note)
            st.toast(L("Opt-out applied: left out of future analyses and no longer shown.",
                       "已生效：之後不會分析此人，也不再顯示關於他的結果。") if kind == "opt_out"
                     else L("Request logged.", "已登記申請。"))
            st.rerun()

    open_requests = [r for r in data["requests"] if r["status"] == "open"]
    ui.subhead(L(f"Open requests · {len(open_requests)}", f"處理中的申請 · {len(open_requests)}"))
    if not open_requests:
        st.caption(L("None.", "目前沒有。"))
    for r in open_requests:
        with st.container(border=True, key=f"tool-req-{r['id']}"):
            c1, c2 = st.columns([4, 1], vertical_alignment="center")
            c1.markdown(f"**{label(r['employee_id'])}** · {words['g_requests'][r['type']]} · {r['time']}"
                        + (f"  \n{r['note']}" if r["note"] else ""))
            if c2.button(L("Mark done", "標記完成"), key=f"close-{r['id']}", width="stretch"):
                G.close_request(r["id"])
                st.rerun()

    ui.subhead(L(f"Left out of analyses · {len(data['opt_out'])}", f"已退出分析 · {len(data['opt_out'])}"))
    if not data["opt_out"]:
        st.caption(L("Nobody has opted out.", "目前沒有人申請退出。"))
    for e, since in data["opt_out"].items():
        c1, c2 = st.columns([4, 1], vertical_alignment="center")
        c1.markdown(f"{label(e)} · " + L(f"since {since}", f"自 {since}"))
        if c2.button(L("Withdraw", "撤回"), key=f"withdraw-{e}", width="stretch",
                     help=L("Only when the employee asks to be included again.", "只有在員工要求重新納入時使用。")):
            G.withdraw_opt_out(e)
            st.rerun()

    ui.subhead(L("What the system holds about one employee", "系統中關於某位員工的資料"))
    st.caption(L("For an access request: everything the workspace holds about the person, including every logged "
                 "look at their results. Give it to the employee.",
                 "回覆查閱申請用：工作台中關於此人的所有資料，包括每一次查看紀錄。可直接交給員工。"))
    who = st.selectbox(L("Employee", "員工"), employees.employee_id.tolist(), format_func=label, key="report-who")
    every = results(sorted(employees.department.unique()))      # all held data, also what the workspace hides
    report = G.employee_report(who, every, H.load_followups(), data, H.load_feedback())
    held = [(L("Analysis results", "分析結果"), len(report["analysis"])),
            (L("Follow-up record", "追蹤紀錄"), 1 if report["follow_up"] else 0),
            (L("Logged looks at their results", "被查看次數"), len(report["views"])),
            (L("Their requests", "本人的申請"), len(report["requests"]))]
    ui.stats([(t, n, None, "") for t, n in held])
    if report["views"]:
        st.dataframe(pd.DataFrame([{L("time", "時間"): v["time"], L("role", "身分"): words["g_roles"].get(v["role"], v["role"]),
                                    L("purpose", "用途"): words["g_purposes"].get(v["purpose"], v["purpose"]),
                                    L("action", "動作"): words["g_actions"].get(v["action"], v["action"])}
                                   for v in report["views"]]),
                     hide_index=True, width="stretch")
    st.download_button(L("Download for the employee (JSON)", "下載給員工（JSON）"),
                       json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8"),
                       f"employee_data_{who}.json", "application/json", icon=":material/download:")


# ---------------------------------------------------------------- data use
def _safeguards() -> list:
    built, simulated, not_done = "Built", "Simulated", "Not done"
    return [
        (L("The model sees employee IDs, never names, gender or age", "模型只看到員工編號，看不到姓名、性別、年齡"), built),
        (L("Instruction-like text is withheld from the model and shown as a security notice",
           "寫給 AI 的指令文字會被攔下，改以資安提醒顯示"), built),
        (L("Every sentence shown is checked against the records it cites", "顯示的每一句都對照引用的紀錄查核過"), built),
        (L("Performance signals are not shown in the workspace", "工作台不顯示績效相關訊號"), built),
        (L("Private messages can be left out of new analyses", "新的分析可以排除私訊"), built),
        (L("Team recommendations before individual names", "先看部門層級建議，再看個人"), built),
        (L("A purpose must be chosen before individual results open; only supportive purposes exist",
           "查看個人結果前必須選擇用途，且只能選關心與支持的用途"), built),
        (L("Log of who viewed whose results, and why", "記錄誰、為了什麼查看了誰的結果"), built),
        (L(f"Retention limit: results and follow-ups after {G.RETENTION_DAYS} days",
           f"保存期限：分析結果與追蹤紀錄 {G.RETENTION_DAYS} 天"), built),
        (L("Notice to employees; requests to see, correct, contest or opt out", "事先告知員工；查閱、更正、異議、退出申請"),
         built),
        (L("Follow-up outcomes, including 'signal was wrong'", "追蹤成效，包括「訊號有誤」"), built),
        (L("Role-based access: managers see only their team, executives no names",
           "權限分級：主管只看自己團隊，高階主管看不到姓名"), simulated),
        (L("Legal review (Taiwan Personal Data Protection Act, GDPR)", "法規評估（台灣個資法、GDPR）"), not_done),
    ]


def page_privacy():
    words = text()
    ui.page_header(L("HR workspace", "HR 工作台"), L("Data & privacy", "資料與隱私"),
                   L("What the analysis reads, what the results may be used for, who looked at them, and which "
                     "safeguards exist.", "分析會讀哪些資料、結果可以用在哪裡、誰看過，以及有哪些保護措施。"))
    if role() == "hr":
        with st.container(border=True, key="tool-privacy"):
            ui.subhead(L("Private messages", "私訊"))
            st.session_state.hr_dm_pref = st.toggle(
                L("Include private (direct) messages in new analyses", "新的分析包含私訊"),
                value=st.session_state.get("hr_dm_pref", True),
                help=L("Off: the MCP servers do not load direct messages at all, so the model, the statistics and the "
                       "evidence cannot use them.",
                       "關閉時，MCP 伺服器完全不載入私訊，模型、統計和證據都用不到。"))
            st.caption(L("Off is the privacy-first choice. Some signals live only in private messages, such as asking "
                         "a colleague to be a reference, so fewer people may be found. Public channel messages are "
                         "still read. The saved analysis is not changed; run a new one.",
                         "關閉是隱私優先的選擇。有些訊號只出現在私訊裡，例如請同事當推薦人，所以可能會少找到一些人。"
                         "公開頻道的訊息仍會讀取。已存的分析不會改變，需要重新分析。"))
    else:
        st.caption(L("Only HR partners can change what the analysis reads.", "只有 HR 夥伴可以變更分析讀取的資料。"))

    ui.subhead(L("What the analysis reads", "分析會讀的資料"))
    ui.show(ui.point_list([
        L("Chat messages of September 2026 in company channels (private ones only if the switch above is on)",
          "2026 年 9 月公司頻道的聊天訊息（私訊只在上方開關開啟時讀取）"),
        L("Tickets: who owns which system and what was closed", "工單：誰負責哪個系統、完成了哪些"),
        L("Attendance: check-in and check-out times, leave", "出勤：上下班時間、請假"),
        L("Job title, department, tenure, manager and skills", "職稱、部門、年資、主管與技能"),
    ], numbered=False))
    ui.subhead(L("What it never reads or shows", "絕不會讀取或顯示的資料"))
    ui.show(ui.point_list([L("Names, gender and age (removed before the model)", "姓名、性別、年齡（交給模型前移除）"),
                           L("Text addressed to an AI reader (withheld as a security notice)",
                             "寫給 AI 的文字（攔下並列為資安提醒）"),
                           L("Anyone who opted out", "已申請退出的人"),
                           L("Performance signals (shown only in the research pages, for evaluation)",
                             "績效相關訊號（只在研究頁面中顯示，用於評估）")], numbered=False))
    ui.subhead(L("Results may be used for", "結果可以用來"))
    ui.show(ui.point_list([words["g_purposes"][p] for p in G.PURPOSES], numbered=False))
    ui.subhead(L("Results must not be used for", "結果不可以用來"))
    ui.show(ui.point_list([L("Performance reviews, pay, promotion or dismissal", "績效考核、薪資、升遷或解僱"),
                           L("Telling the person that a system flagged them, or confronting them with their messages",
                             "告訴當事人是系統標記了他，或拿他的訊息質問他")],
                          numbered=False, cls="pain"))

    if G.handles_requests(role()):
        log = G.load()["access_log"]
        ui.subhead(L(f"View log · {len(log)}", f"查閱紀錄 · {len(log)}"))
        st.caption(L(f"Every look at individual results: who (role), when, why and whom. Kept {G.ACCESS_LOG_DAYS} days.",
                     f"每一次查看個人結果：誰（身分）、何時、為什麼、看了誰。保存 {G.ACCESS_LOG_DAYS} 天。"))
        if log:
            st.dataframe(pd.DataFrame([{L("time", "時間"): e["time"],
                                        L("role", "身分"): words["g_roles"].get(e["role"], e["role"]),
                                        L("department", "部門"): dept(e["department"]),
                                        L("purpose", "用途"): words["g_purposes"].get(e["purpose"], e["purpose"]),
                                        L("action", "動作"): words["g_actions"].get(e["action"], e["action"]),
                                        L("people", "對象"): ", ".join(e["employees"])} for e in reversed(log)]),
                         hide_index=True, width="stretch")
        else:
            st.caption(L("No look at individual results yet.", "還沒有人查看過個人結果。"))

    ui.subhead(L("Safeguards", "保護措施"))
    tone = {"Built": "low", "Simulated": "medium", "Not done": "high"}
    label = {"Built": L("Built", "已實作"), "Simulated": L("Simulated (no sign-in)", "模擬（無登入）"),
             "Not done": L("Not done", "未進行")}
    ui.show(ui.table([L("Safeguard", "措施"), L("Status", "狀態")],
                     [[s, ui.Raw(chip(label[v], tone[v], level=True))] for s, v in _safeguards()]))
    st.caption(L("This is a research prototype on a synthetic company. Before use with real employees it needs the "
                 "company's sign-in to set roles, a legal review, and consultation with employees or their "
                 "representatives.",
                 "這是以虛擬公司資料建立的研究原型。用在真實員工之前，還需要用公司帳號決定身分、完成法規評估，"
                 "並和員工或員工代表溝通。"))

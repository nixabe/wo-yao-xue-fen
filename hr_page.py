"""
The HR workspace: the pages an HR partner works in. Team overview, a follow-up queue, person cards with suggested
next steps, follow-up records, and the data-use settings. The research pages (System 1, flaws, architecture)
live in their own section of the app.

Interface text is in English or Traditional Chinese (i18n.L). What the AI wrote (claims, evidence, auditor reasons)
is shown as written.
"""
import os
from datetime import date, datetime

import pandas as pd
import streamlit as st

import hr_playbook as H
import llm
import ui
from i18n import L, dept, lang, zh
from mcp_servers.analytics_server import department_baseline
from system2.agents import is_causal
from system2.chat import Chat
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
    return H.localized(zh())


# ---------------------------------------------------------------- data
@st.cache_data
def _saved_run() -> dict:
    return H.load_saved_run()


@st.cache_data
def team_baselines(departments: tuple) -> dict:
    """Department means, computed in this process by the same code the analytics MCP server runs."""
    return {d: department_baseline(d) for d in departments}


def results(departments: list) -> dict:
    """{department: result}: an analysis run in this session wins over the saved run."""
    st.session_state.setdefault("s2_results", {})
    out = dict(_saved_run())
    out.update({k: v for k, v in st.session_state.s2_results.items() if k in departments})
    return out


def source_of(result: dict) -> str:
    if result.get("source") == H.SAVED_RUN_LABEL:
        return L(H.SAVED_RUN_LABEL, "2026-12-11 實測存檔")
    if result.get("run_at"):
        return L(f"analysis run at {result['run_at']}", f"{result['run_at']} 執行的分析")
    return L("analysis run in this session", "本次開啟後執行的分析")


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
def page_overview(tables: dict):
    employees = tables["employees"]
    names = dict(zip(employees.employee_id, employees.name))
    titles = dict(zip(employees.employee_id, employees.title))
    departments = sorted(employees.department.unique())
    res = results(departments)
    follow = H.load_followups()
    todo = queue(res)
    states = text()["states"]

    ui.page_header(L("HR workspace", "HR 工作台"), L("This month's people signals", "本月人員訊號"),
                   L("Signals for a conversation, never a verdict. Every point below links to the records it rests "
                     "on, and a person decides what happens next.",
                     "這些是開啟對話的線索，不是判決。每一點都連到它依據的紀錄，下一步由人決定。"))
    if not res:
        st.info(L("No analysis yet. Open Department review and run one.", "還沒有分析結果。請到「部門檢視」執行分析。"))
        return
    sources = sorted({source_of(r) for r in res.values()})
    st.caption(L("Showing: ", "資料來源：") + "; ".join(sources)
               + L(f" · {len(res)} of {len(departments)} departments analysed",
                   f" · 已分析 {len(res)}／{len(departments)} 個部門"))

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

    ui.subhead(L("Teams", "團隊"))
    st.caption(L("Department averages, not individuals. Start here: a pattern across a team is a workload or "
                 "management question for the department head, not a list of names.",
                 "這裡是部門平均，不是個人。建議從這裡開始：整個團隊出現的模式，是要和部門主管討論的工作量或管理問題，"
                 "而不是一份名單。"))
    base = team_baselines(tuple(departments))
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
        rows.append([dept(d), base[d]["people"],
                     ui.Raw(chip(len(flagged), "high" if flagged else "neutral")) if d in res
                     else L("not analysed", "未分析"), *cells])
    ui.show(ui.table([L("Department", "部門"), L("People", "人數"), L("In queue", "待追蹤"),
                      *[t for _, t, *_ in metrics]], rows))
    st.caption(L("Company averages: ", "全公司平均：") + " · ".join(f"{t} {fmt(company[m])}" for m, t, fmt, _ in metrics)
               + L(". Highlighted: well above the company average.", "。標色：明顯高於全公司平均。"))

    ui.subhead(L(f"Follow-up queue · {len(todo)}", f"待追蹤名單 · {len(todo)}"))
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

    for e in events:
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
    try:
        with st.spinner(L(f"Analysing {department}: drafts, then every claim is checked. This takes a few minutes.",
                          f"正在分析{dept(department)}：先產生草稿，再逐句查核，需要幾分鐘。")):
            result = analyze_sync(ids, factory, runs=runs, label=department, judge=judge, direct_messages=direct)
    except Exception as exc:
        st.error(L(f"The analysis failed: {exc}", f"分析失敗：{exc}"))
        return
    result["run_at"] = f"{datetime.now():%Y-%m-%d %H:%M}"
    result["source"] = f"analysis run at {result['run_at']}"
    st.session_state.s2_results[department] = result


def _person_card(item: dict, profile: dict, follow: dict):
    eid = item["employee_id"]
    words = text()
    tone = item["risk_level"] if item["risk_level"] in ("high", "medium") else "low"
    with st.container(border=True, key=f"card-risk-{tone}-hr-{eid.lower()}"):
        ui.show(f'<div class="who">{ui.avatar(profile["name"], eid)}'
                f'<div class="nm"><b>{esc(profile["name"])}</b><span>{esc(eid)} · {esc(profile["title"])} · '
                f'{esc(profile["tenure_years"])} {L("years", "年")}</span></div>{chips(_signal_chips(item))}</div>')

        left, right = st.columns(2, gap="large")
        with left:          # what the records show
            ui.subhead(L("What the records show", "紀錄顯示的事實"))
            points = [c["text"] for c in item.get("claims", []) if not is_causal(c)]
            if points:
                ui.show('<ul class="summary">' + "".join(f"<li>{esc(p)}</li>" for p in points) + "</ul>")
            else:
                ui.show(f'<p class="summary">{esc(item.get("summary", ""))}</p>')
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
                                 "above.", "AI 寫了、但查核無法證實的句子，上方不會顯示。"))
                    st.dataframe(pd.DataFrame(item["rejected"])[["auditor", "claim", "reason"]], hide_index=True)

        with right:         # what to do
            ui.subhead(L("Suggested next steps", "建議的下一步"))
            if item.get("status") in H.STATUS_GUIDANCE:
                st.warning(words["guidance"][item["status"]])
            steps = H.next_steps(item, zh())
            for n, (title, play) in enumerate(steps):
                with st.container(border=True, key=f"tool-steps-{eid.lower()}-{n}"):
                    ui.show(f'<p class="summary"><b>{esc(title)}</b><br>{L("Who: ", "負責：")}{esc(play["who"])}</p>'
                            + ui.point_list(play["steps"]))
                    st.caption(L("Avoid: ", "避免：") + play["avoid"])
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
            note = st.text_area(L("Note", "紀錄"), height=80, key=f"fn-{eid}",
                                placeholder=L("What was agreed. Facts, not judgements.", "雙方約定了什麼。寫事實，不寫評價。"))
            if st.form_submit_button(L("Save follow-up", "儲存追蹤"), icon=":material/save:"):
                H.save_followup(eid, status, owner, when.isoformat() if when else "", note)
                st.toast(L(f"Saved follow-up for {profile['name']}", f"已儲存 {profile['name']} 的追蹤紀錄"))
                del st.session_state[f"fn-{eid}"]      # the note is in the history now; start the next one empty
                st.rerun()
        if entry.get("history"):
            with st.expander(L(f"History · {len(entry['history'])}", f"歷程 · {len(entry['history'])}")):
                for h in reversed(entry["history"]):
                    st.markdown(f"**{h['time']}** · {words['states'].get(h['status'], h['status'])}"
                                + (f"  \n{h['note']}" if h["note"] else ""))


def page_review(tables: dict, settings: dict):
    employees = tables["employees"]
    departments = sorted(employees.department.unique())
    profiles = employees.set_index("employee_id").to_dict("index")
    res = results(departments)

    ui.page_header(L("HR workspace", "HR 工作台"), L("Department review", "部門檢視"),
                   L("Each card shows only sentences the checks confirmed, the records behind them, and what to do next.",
                     "每張卡片只顯示通過查核的句子、背後的紀錄，以及接下來可以怎麼做。"))
    with st.container(border=True, key="tool-hr"):
        c1, c2, c3 = st.columns([2.4, 1, 1.6], vertical_alignment="bottom")
        current = st.session_state.get("hr_sel", "Sales")
        chosen = c1.selectbox(L("Department", "部門"), departments, format_func=dept,
                              index=departments.index(current) if current in departments else 0)
        if chosen != current:
            st.session_state.hr_focus = None
        st.session_state.hr_sel = chosen
        runs = c2.number_input(L("Drafts", "草稿數"), 1, 5, 3,
                               help=L("The AI drafts this many times; disagreement is shown as 'uncertain'.",
                                      "AI 會寫這麼多份草稿；彼此不一致時標示為「結果不一致」。"))
        ids = employees[employees.department == chosen].employee_id.tolist()
        if c3.button(L("Run a new analysis", "重新分析"), icon=":material/refresh:", width="stretch"):
            _run(chosen, ids, settings, runs)
            res = results(departments)
        direct = st.session_state.get("hr_dm_pref", True)
        st.caption(L(f"Uses the model in the sidebar. Private messages: {'included' if direct else 'excluded'} "
                     "(change under Data & privacy).",
                     f"使用側欄選擇的模型。私訊：{'包含' if direct else '排除'}（可在「資料與隱私」修改）。"))

    result = res.get(chosen)
    if result is None:
        st.info(L("This department has not been analysed yet. Choose a model in the sidebar and press Run a new "
                  "analysis.", "這個部門還沒有分析過。請在側欄選擇模型，再按「重新分析」。"))
        return
    st.caption(L("Showing: ", "資料來源：") + source_of(result)
               + (L(f" · {result['runs']} drafts", f" · {result['runs']} 份草稿") if result.get("runs") else "")
               + ("" if result.get("direct_messages", True) else L(" · private messages excluded", " · 已排除私訊")))
    _ai_text_note()
    for e in result.get("security_events", []):
        st.error(_security_notice(e))
    if result.get("failed_runs"):
        st.warning(L(f"{len(result['failed_runs'])} draft(s) failed and were left out.",
                     f"有 {len(result['failed_runs'])} 份草稿失敗，未納入結果。"))

    base = team_baselines(tuple(departments))
    company = _company_means(base)
    ui.stats([(t, fmt(base[chosen]["metrics"][m]["mean"]),
               "medium" if high(base[chosen]["metrics"][m]["mean"], company[m]) else None,
               L("company ", "全公司 ") + fmt(company[m])) for m, t, fmt, high in team_metrics()])

    follow = H.load_followups()
    focus = st.session_state.get("hr_focus")
    items = sorted([i for i in result["employees"] if H.needs_attention(i)],
                   key=lambda i: (i["employee_id"] != focus, H.priority(i), i["employee_id"]))
    if not items:
        st.success(L(f"No one in {chosen} needs follow-up.", f"{dept(chosen)}沒有需要追蹤的人。"))
    for item in items:
        _person_card(item, profiles.get(item["employee_id"], {"name": item["employee_id"], "title": "",
                                                               "tenure_years": ""}),
                     follow)
    quiet = len(ids) - len(items)
    st.caption(L(f"{quiet} other people in {chosen}: no signal. They are not listed.",
                 f"{dept(chosen)}其他 {quiet} 人沒有訊號，不列出。"))


# ---------------------------------------------------------------- follow-ups
def page_followups(tables: dict):
    employees = tables["employees"].set_index("employee_id")
    states = text()["states"]
    ui.page_header(L("HR workspace", "HR 工作台"), L("Follow-ups", "追蹤紀錄"),
                   L("What was agreed with each person and when to check again. Kept on this computer only.",
                     "和每個人約定了什麼、何時再檢查。只存在這台電腦上。"))
    records = H.load_followups()
    if not records:
        st.info(L("No follow-up saved yet. Open a person in Department review and save one.",
                  "還沒有追蹤紀錄。請在「部門檢視」開啟一位員工並儲存。"))
        return
    cols = {"employee": L("employee", "員工"), "department": L("department", "部門"), "status": L("status", "狀態"),
            "owner": L("owner", "負責人"), "next": L("next check", "下次檢查"), "note": L("last note", "最新紀錄"),
            "updated": L("updated", "更新時間")}
    rows = []
    for eid, e in records.items():
        rows.append({"employee": f"{eid} · {employees.loc[eid, 'name']}" if eid in employees.index else eid,
                     "department": dept(employees.loc[eid, "department"]) if eid in employees.index else "",
                     "state": e["status"], "status": states.get(e["status"], e["status"]),
                     "owner": e.get("owner", ""), "next": e.get("next_date", ""),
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
    st.caption(L(f"Stored in {H.followup_path().name} in the data folder, which is not committed to the repository.",
                 f"存在 data 資料夾的 {H.followup_path().name}，不會上傳到 repository。"))


# ---------------------------------------------------------------- data use
def _safeguards() -> list:
    built, not_built, not_done = "Built", "Not built", "Not done"
    return [
        (L("The model sees employee IDs, never names, gender or age", "模型只看到員工編號，看不到姓名、性別、年齡"), built),
        (L("Instruction-like text is withheld from the model and shown as a security notice",
           "寫給 AI 的指令文字會被攔下，改以資安提醒顯示"), built),
        (L("Every sentence shown is checked against the records it cites", "顯示的每一句都對照引用的紀錄查核過"), built),
        (L("Private messages can be left out of new analyses", "新的分析可以排除私訊"), built),
        (L("Suggested next steps and follow-up records", "建議行動與追蹤紀錄"), built),
        (L("Role-based access: a manager sees only their own team", "權限分級：主管只看得到自己的團隊"), not_built),
        (L("Log of who viewed whose results", "記錄誰查看了誰的結果"), not_built),
        (L("Retention limit: results and follow-ups deleted after a fixed period", "保存期限：結果與追蹤紀錄定期刪除"),
         not_built),
        (L("Employees can see what was said about them and contest it", "員工可以查看關於自己的內容並提出申訴"), not_built),
        (L("Legal review (Taiwan Personal Data Protection Act, GDPR)", "法規評估（台灣個資法、GDPR）"), not_done),
    ]


def page_privacy():
    ui.page_header(L("HR workspace", "HR 工作台"), L("Data & privacy", "資料與隱私"),
                   L("What the analysis reads, what the results may be used for, and which safeguards exist.",
                     "分析會讀哪些資料、結果可以用在哪裡，以及有哪些保護措施。"))
    with st.container(border=True, key="tool-privacy"):
        ui.subhead(L("Private messages", "私訊"))
        st.session_state.hr_dm_pref = st.toggle(
            L("Include private (direct) messages in new analyses", "新的分析包含私訊"),
            value=st.session_state.get("hr_dm_pref", True),
            help=L("Off: the MCP servers do not load direct messages at all, so the model, the statistics and the "
                   "evidence cannot use them.",
                   "關閉時，MCP 伺服器完全不載入私訊，模型、統計和證據都用不到。"))
        st.caption(L("Off is the privacy-first choice. Some signals live only in private messages, such as asking a "
                     "colleague to be a reference, so fewer people may be found. The measured results (2026-12-11) "
                     "include private messages. The saved analysis is not changed; run a new one.",
                     "關閉是隱私優先的選擇。有些訊號只出現在私訊裡，例如請同事當推薦人，所以可能會少找到一些人。"
                     "2026-12-11 的實測結果包含私訊。已存的分析不會改變，需要重新分析。"))

    ui.subhead(L("What the analysis reads", "分析會讀的資料"))
    ui.show(ui.point_list([
        L("Chat messages of September 2026 (private ones only if the switch above is on)",
          "2026 年 9 月的聊天訊息（私訊只在上方開關開啟時讀取）"),
        L("Tickets: who owns which system and what was closed", "工單：誰負責哪個系統、完成了哪些"),
        L("Attendance: check-in and check-out times, leave", "出勤：上下班時間、請假"),
        L("Job title, department, tenure, manager and skills", "職稱、部門、年資、主管與技能"),
    ], numbered=False))
    ui.subhead(L("What it never reads", "絕不會讀的資料"))
    ui.show(ui.point_list([L("Names, gender and age (removed before the model)", "姓名、性別、年齡（交給模型前移除）"),
                           L("Text addressed to an AI reader (withheld as a security notice)",
                             "寫給 AI 的文字（攔下並列為資安提醒）")], numbered=False))
    ui.subhead(L("Results may be used for", "結果可以用來"))
    ui.show(ui.point_list([L("Offering support: a conversation, workload changes, knowledge transfer",
                             "提供支持：談話、調整工作量、知識移轉"),
                           L("Spotting team-wide workload or management problems", "發現整個團隊的工作量或管理問題")],
                          numbered=False))
    ui.subhead(L("Results must not be used for", "結果不可以用來"))
    ui.show(ui.point_list([L("Performance reviews, pay, promotion or dismissal", "績效考核、薪資、升遷或解僱"),
                           L("Telling the person that a system flagged them, or confronting them with their messages",
                             "告訴當事人是系統標記了他，或拿他的訊息質問他")],
                          numbered=False, cls="pain"))

    ui.subhead(L("Safeguards", "保護措施"))
    tone = {"Built": "low", "Not built": "high", "Not done": "high"}
    label = {"Built": L("Built", "已實作"), "Not built": L("Not built", "未實作"), "Not done": L("Not done", "未進行")}
    ui.show(ui.table([L("Safeguard", "措施"), L("Status", "狀態")],
                     [[s, ui.Raw(chip(label[v], tone[v], level=True))] for s, v in _safeguards()]))
    st.caption(L("This is a research prototype on a synthetic company. The items not built are required before use "
                 "with real employees, together with telling employees in advance what is analysed and why.",
                 "這是以虛擬公司資料建立的研究原型。未實作的項目，以及事先告知員工分析哪些資料、為什麼分析，"
                 "都是用在真實員工之前必須完成的。"))

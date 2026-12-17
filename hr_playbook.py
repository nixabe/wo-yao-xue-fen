"""
What HR does with a System 2 result: suggested next steps per signal, follow-up records, and the saved analysis
the workspace opens with. No Streamlit here, so it can be tested on its own.
"""
import json
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# The live run of 2026-12-11 on data/company.db (docs/final_report.md, section 7). The workspace shows it until a
# department is analysed again in the session, so HR has something to work with without waiting minutes.
SAVED_RUN = ROOT / "docs" / "system2_results_v4.json"
SAVED_RUN_LABEL = "saved live run of 2026-12-11"
SAVED_RUN_DATE = "2026-12-11"

SIGNALS = {
    "attrition": "May be preparing to leave",
    "burnout": "Signs of overload",
    "key_person": "Key-person dependency",
    "low_performance": "Output well below colleagues",
}

PLAYBOOK = {
    "attrition": {
        "who": "Direct manager, with the HR partner",
        "steps": [
            "Hold a stay interview within two weeks: ask what keeps them here and what would make them leave.",
            "Review pay against the market, growth path and recent workload. Fix what is in your control.",
            "Offer options such as an internal move, a new project or a development plan, if they fit.",
        ],
        "avoid": "Do not say a system flagged them, and do not ask whether they are interviewing elsewhere.",
    },
    "burnout": {
        "who": "Direct manager",
        "steps": [
            "Check in privately about workload and wellbeing; listen before proposing anything.",
            "Rebalance work: move or delay tasks, review overtime and on-call, encourage taking leave.",
            "Mention the employee assistance programme. Check whether colleagues on the team show the same pattern.",
        ],
        "avoid": "Do not treat late hours as commitment to reward, or as a problem to discipline.",
    },
    "key_person": {
        "who": "Department head",
        "steps": [
            "Name a second owner for the systems only this person handles, and plan pairing time.",
            "Ask for short handover notes or runbooks, with time set aside for them.",
            "Add the role to succession planning. Watch that the extra work does not cause overload.",
        ],
        "avoid": "This is a risk to the organisation, not about the person's intentions: do not frame it as distrust.",
    },
    "low_performance": {
        "who": "Direct manager",
        "steps": [
            "Hold a supportive check-in about blockers: tools, unclear priorities, training, health or personal matters.",
            "Agree on one or two concrete supports and look at them again in a month.",
        ],
        "avoid": "Never start a disciplinary or performance process on this signal alone.",
    },
}

STATUS_GUIDANCE = {
    "uncertain": "The analysis runs disagree about this person. Read the cited records yourself before any step.",
    "needs review": "The statistics do not support the AI's label. Read the evidence; usually no action is needed.",
}

FOLLOWUP_STATES = ["Not started", "Conversation planned", "In progress", "Resolved", "No action needed"]
OPEN_STATES = FOLLOWUP_STATES[:3]

# What happened after a follow-up was closed. "Signal was wrong" is how HR tells the team the analysis erred.
OUTCOMES = ["", "Stayed and engaged", "Workload or role adjusted", "Second owner in place", "Left the company",
            "Signal was wrong"]

# Signals the HR workspace never shows. Output compared with colleagues reads as a performance rating, and the
# results must not be used for performance reviews. The research pages still show the label and its veto.
HIDDEN_IN_WORKSPACE = {"low_performance"}

# A pattern across a whole team is a question for the department head, not a list of names.
TEAM_PLAYBOOK = {
    "late_checkout_ratio": "Review workload with the department head: staffing, deadlines, on-call and overtime.",
    "night_message_ratio": "Agree on after-hours norms: who may be contacted at night and for what.",
    "personal_leave_days": "Check the team climate: skip-level conversations or an anonymous pulse survey.",
    "reply_length_change": "Check morale and priorities in a team retrospective; look for unclear or shifting goals.",
}

# ---------------------------------------------------------------- 繁體中文
# Same content as above. Stored values (follow-up status, risk types) stay in English; only the display changes.
SIGNALS_ZH = {
    "attrition": "可能正在準備離職",
    "burnout": "出現過勞跡象",
    "key_person": "關鍵人物依賴",
    "low_performance": "產出明顯低於同事",
}

PLAYBOOK_ZH = {
    "attrition": {
        "who": "直屬主管，搭配 HR 夥伴",
        "steps": [
            "兩週內安排一次留任面談：問他是什麼讓他留在這裡、什麼會讓他想離開。",
            "對照市場檢視薪資、發展路徑和最近的工作量，能改的先改。",
            "視情況提供選項，例如內部轉調、新專案或發展計畫。",
        ],
        "avoid": "不要說是系統標記了他，也不要問他是不是在外面面試。",
    },
    "burnout": {
        "who": "直屬主管",
        "steps": [
            "私下關心工作量和身心狀況；先聽，再提方案。",
            "重新分配工作：移走或延後任務、檢視加班與待命、鼓勵休假。",
            "告知員工協助方案（EAP）。也看看同團隊的人是否有相同狀況。",
        ],
        "avoid": "不要把晚下班當成值得獎勵的投入，也不要當成要懲處的問題。",
    },
    "key_person": {
        "who": "部門主管",
        "steps": [
            "為只有他負責的系統指定第二位負責人，並安排共同作業時間。",
            "請他撰寫簡短的交接文件或操作手冊，並為此保留時間。",
            "把這個職位納入接班規劃，同時留意額外工作不要造成過勞。",
        ],
        "avoid": "這是組織的風險，與他的意圖無關：不要讓他覺得被懷疑。",
    },
    "low_performance": {
        "who": "直屬主管",
        "steps": [
            "以支持的方式了解阻礙：工具、優先順序不清、訓練、健康或私人因素。",
            "約定一兩項具體的支援，一個月後再一起檢視。",
        ],
        "avoid": "絕不可只憑這個訊號啟動懲處或績效改善程序。",
    },
}

STATUS_GUIDANCE_ZH = {
    "uncertain": "多次分析的結果不一致。採取任何行動前，請先親自閱讀引用的紀錄。",
    "needs review": "統計數字不支持 AI 給的標籤。請閱讀證據；通常不需要採取行動。",
}

FOLLOWUP_STATES_ZH = {"Not started": "尚未開始", "Conversation planned": "已安排面談", "In progress": "處理中",
                      "Resolved": "已解決", "No action needed": "不需處理"}

OUTCOMES_ZH = {"": "（尚未填寫）", "Stayed and engaged": "留任且投入", "Workload or role adjusted": "已調整工作量或職務",
               "Second owner in place": "已有第二負責人", "Left the company": "已離職", "Signal was wrong": "訊號有誤"}

TEAM_PLAYBOOK_ZH = {
    "late_checkout_ratio": "和部門主管一起檢視工作量：人力、時程、待命與加班。",
    "night_message_ratio": "訂定下班後聯繫的規範：什麼情況、可以找誰。",
    "personal_leave_days": "了解團隊氛圍：跨級面談或匿名意見調查。",
    "reply_length_change": "用團隊回顧檢視士氣與優先順序，看看目標是否不清楚或常變動。",
}


def localized(zh: bool) -> dict:
    """The display texts in one language: signals, playbook, status guidance, follow-up state names."""
    if zh:
        return {"signals": SIGNALS_ZH, "playbook": PLAYBOOK_ZH, "guidance": STATUS_GUIDANCE_ZH,
                "states": FOLLOWUP_STATES_ZH, "outcomes": OUTCOMES_ZH, "team": TEAM_PLAYBOOK_ZH}
    return {"signals": SIGNALS, "playbook": PLAYBOOK, "guidance": STATUS_GUIDANCE,
            "states": {s: s for s in FOLLOWUP_STATES}, "outcomes": {o: o or "(not set)" for o in OUTCOMES},
            "team": TEAM_PLAYBOOK}


# ---------------------------------------------------------------- the saved analysis
def load_saved_run(path: Path = SAVED_RUN) -> dict:
    """{department: result} from the first repeat of a run_system2_eval.py result file, or {} if it is missing."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    repeats = data.get("repeats") or []
    if not repeats:
        return {}
    out = {}
    for dept, r in repeats[0].get("departments", {}).items():
        out[dept] = {"employees": r.get("employees", []), "security_events": r.get("security_events", []),
                     "seconds": r.get("seconds"), "runs": data.get("runs"), "source": SAVED_RUN_LABEL,
                     "direct_messages": True}
    return out


# ---------------------------------------------------------------- what the workspace shows
def hr_view(item: dict) -> dict:
    """The item without the signals the workspace never shows. Someone whose only label was hidden is no longer
    at risk; someone left for a human only because a hidden label was vetoed has nothing left to review."""
    hidden = HIDDEN_IN_WORKSPACE
    types = [t for t in item.get("risk_types", []) if t not in hidden]
    vetoed = [v for v in item.get("vetoed", []) if v["risk_type"] not in hidden]
    out = {**item, "risk_types": types, "vetoed": vetoed}
    if item.get("risk_types") and not types and not set(item["risk_types"]) & {"attrition", "burnout"}:
        out["risk_level"] = "low"
    if item.get("status") == "needs review" and not vetoed and not types:
        out["status"] = "no risk"
    return out


SOURCE_KINDS = {"M": "message", "S": "statistics", "A": "attendance", "T": "ticket"}


def claim_sources(claim: dict) -> list:
    """Kinds of record a claim rests on, in a fixed order: message, statistics, attendance, ticket."""
    kinds = {SOURCE_KINDS.get(e["record_id"][:1].upper(), "statistics") for e in claim.get("evidence", [])}
    return [k for k in SOURCE_KINDS.values() if k in kinds]


def read_from_messages(item: dict) -> int:
    """Confirmed statements that rest on a chat message: what the AI read that the numbers alone do not show."""
    return sum("message" in claim_sources(c) for c in item.get("claims", []))


# ---------------------------------------------------------------- analyses run in the workspace
# What HR needs from a System 2 result. The prompt, raw replies and tool trace stay out: they are large and
# hold record text the workspace does not need to keep.
KEPT_FIELDS = ("employees", "security_events", "runs", "failed_runs", "judge", "direct_messages", "seconds")


def analyses_path() -> Path:
    return Path(os.environ.get("TALENT_ANALYSES_PATH") or ROOT / "data" / "analyses.json")


def load_analyses() -> dict:
    """{department: the latest analysis run in the workspace}."""
    path = analyses_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def save_analysis(department: str, result: dict, run_by: str) -> dict:
    """Keep the latest analysis of a department, so it survives a reload. Returns what was stored."""
    stored = {k: result[k] for k in KEPT_FIELDS if k in result}
    stored.update(run_at=datetime.now().strftime("%Y-%m-%d %H:%M"), run_by=run_by,
                  source=f"analysis run at {datetime.now():%Y-%m-%d %H:%M}")
    stored.setdefault("direct_messages", True)
    records = load_analyses()
    records[department] = stored
    write_analyses(records)
    return stored


def write_analyses(records: dict) -> None:
    path = analyses_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


def latest_results() -> dict:
    """{department: result}: the latest workspace analysis of each department, or the saved live run (demo data)
    for a department not analysed in the workspace yet."""
    out = load_saved_run()
    out.update(load_analyses())
    return out


# ---------------------------------------------------------------- who needs attention
def needs_attention(item: dict) -> bool:
    """At risk, a key person, or a case the checks left for a human."""
    return (item.get("risk_level") in ("high", "medium") or bool(item.get("risk_types"))
            or item.get("status") in STATUS_GUIDANCE)


def priority(item: dict) -> int:
    if item.get("risk_level") == "high":
        return 0
    if item.get("status") == "uncertain":
        return 1
    if item.get("risk_level") == "medium":
        return 2
    if item.get("risk_types"):
        return 3
    return 4


def next_steps(item: dict, zh: bool = False) -> list:
    """[(signal title, playbook entry)] for the person's confirmed signals."""
    text = localized(zh)
    return [(text["signals"].get(t, t), text["playbook"][t]) for t in item.get("risk_types", [])
            if t in PLAYBOOK and t not in HIDDEN_IN_WORKSPACE]


# ---------------------------------------------------------------- follow-up records
def followup_path() -> Path:
    return Path(os.environ.get("TALENT_FOLLOWUP_PATH") or ROOT / "data" / "followups.json")


def load_followups() -> dict:
    """{employee_id: {"status", "owner", "next_date", "updated", "history": [{"time", "status", "note"}]}}"""
    path = followup_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def save_followup(employee_id: str, status: str, owner: str = "", next_date: str = "", note: str = "",
                  outcome: str = "") -> dict:
    if status not in FOLLOWUP_STATES:
        raise ValueError(f"Unknown follow-up status {status!r}")
    if outcome not in OUTCOMES:
        raise ValueError(f"Unknown outcome {outcome!r}")
    records = load_followups()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = records.get(employee_id, {"history": []})
    entry.update({"status": status, "owner": owner.strip(), "next_date": next_date, "updated": now,
                  "outcome": outcome})
    if note.strip() or not entry["history"] or entry["history"][-1]["status"] != status:
        entry["history"].append({"time": now, "status": status, "note": note.strip()})
    records[employee_id] = entry
    write_followups(records)
    return entry


def write_followups(records: dict) -> None:
    path = followup_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


def followup_status(records: dict, employee_id: str) -> str:
    return records.get(employee_id, {}).get("status", "Not started")


def outcome_counts(records: dict) -> dict:
    """{outcome: number of people} over closed follow-ups that have an outcome."""
    out = {}
    for r in records.values():
        if r.get("outcome"):
            out[r["outcome"]] = out.get(r["outcome"], 0) + 1
    return out

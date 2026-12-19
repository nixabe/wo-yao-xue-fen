"""
Who may see what in the HR workspace, and the records that make that accountable: roles, the purpose of each
look at individual results, a view log, a retention limit, an employee opt-out list and employee requests
(see their data, correct it, contest a result, opt out). No Streamlit here, so it can be tested on its own.

The prototype has no login: the role is chosen in the sidebar to show what each role would see. Real use needs
the company's sign-in to set the role.
"""
import json
import os
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# ---------------------------------------------------------------- roles
ROLES = ["hr", "manager", "executive"]
ROLE_NAMES = {"hr": "HR partner", "manager": "Department manager", "executive": "Executive"}
ROLE_NAMES_ZH = {"hr": "HR 夥伴", "manager": "部門主管", "executive": "高階主管"}
ROLE_SCOPE = {
    "hr": "All departments, individual results, employee requests and the view log.",
    "manager": "Own department only: its team figures and the people in it.",
    "executive": "Team figures and team recommendations only. No individual names.",
}
ROLE_SCOPE_ZH = {
    "hr": "所有部門、個人結果、員工申請與查閱紀錄。",
    "manager": "只看得到自己的部門：部門數字和部門裡的人。",
    "executive": "只看部門數字與部門建議，看不到任何個人。",
}


def sees_people(role: str) -> bool:
    return role in ("hr", "manager")


def visible_departments(role: str, own_department: str, departments: list) -> list:
    """The departments a role may look at."""
    if role == "manager":
        return [d for d in departments if d == own_department]
    return list(departments)


def handles_requests(role: str) -> bool:
    """Employee requests and the view log are HR's job, not a manager's."""
    return role == "hr"


# ---------------------------------------------------------------- purpose of access
# Only supportive purposes can be chosen. Performance reviews, pay, promotion and dismissal are not on the list:
# the results must not be used for them.
PURPOSES = ["support", "workload", "continuity", "review"]
PURPOSE_NAMES = {
    "support": "Prepare a supportive conversation",
    "workload": "Plan workload or staffing",
    "continuity": "Plan knowledge transfer or a second owner",
    "review": "Check a case the analysis left for a human",
}
# The purpose decides whom the HR partner sees: only the people that purpose needs (least necessary access).
# A manager planning knowledge transfer sees the key person, not a colleague's signs of leaving.
PURPOSE_SCOPE = {
    "support": "People who may be preparing to leave or show signs of overload (high or medium risk).",
    "workload": "People with signs of overload.",
    "continuity": "Key people: systems only they handle.",
    "review": "Cases the analysis left for a human: runs disagree, or the numbers do not support the label.",
}
PURPOSE_SCOPE_ZH = {
    "support": "可能正在準備離職或有過勞跡象的人（高／中風險）。",
    "workload": "有過勞跡象的人。",
    "continuity": "關鍵人物：只有他負責某些系統。",
    "review": "分析交給人判斷的案例：多次結果不一致，或統計數字不支持標籤。",
}


def fits_purpose(item: dict, purpose: str) -> bool:
    """Whether a person's result is needed for this purpose."""
    types = set(item.get("risk_types", []))
    if purpose == "support":
        return item.get("risk_level") in ("high", "medium") and bool(types & {"attrition", "burnout"})
    if purpose == "workload":
        return "burnout" in types
    if purpose == "continuity":
        return "key_person" in types
    if purpose == "review":
        return item.get("status") in ("uncertain", "needs review")
    raise ValueError(f"Unknown purpose {purpose!r}")


def purpose_for(item: dict) -> str:
    """The first purpose a person's result fits, to preselect when HR opens that person from the queue."""
    return next((p for p in PURPOSES if fits_purpose(item, p)), PURPOSES[0])


PURPOSE_NAMES_ZH = {
    "support": "準備一次關心談話",
    "workload": "規劃工作量或人力",
    "continuity": "規劃知識移轉或第二負責人",
    "review": "檢查分析交給人判斷的案例",
}

# ---------------------------------------------------------------- employee requests
REQUEST_TYPES = ["access", "correct", "contest", "opt_out"]
REQUEST_NAMES = {
    "access": "See what the system holds about me",
    "correct": "Correct a record",
    "contest": "Contest a result",
    "opt_out": "Leave me out of future analyses",
}
REQUEST_NAMES_ZH = {
    "access": "查看系統中關於我的資料",
    "correct": "更正一筆紀錄",
    "contest": "對結果提出異議",
    "opt_out": "之後的分析不要包含我",
}

RETENTION_DAYS = 90          # analysis results, follow-ups and closed requests
ACCESS_LOG_DAYS = 365        # the view log is kept longer: it is how misuse is found afterwards


def localized(zh: bool) -> dict:
    if zh:
        return {"roles": ROLE_NAMES_ZH, "scope": ROLE_SCOPE_ZH, "purposes": {**PURPOSE_NAMES_ZH, "": "—"},
                "purpose_scope": PURPOSE_SCOPE_ZH, "requests": REQUEST_NAMES_ZH, "actions": ACTIONS_ZH}
    return {"roles": ROLE_NAMES, "scope": ROLE_SCOPE, "purposes": {**PURPOSE_NAMES, "": "—"},
            "purpose_scope": PURPOSE_SCOPE, "requests": REQUEST_NAMES, "actions": ACTIONS}


# ---------------------------------------------------------------- storage
def governance_path() -> Path:
    return Path(os.environ.get("TALENT_GOVERNANCE_PATH") or ROOT / "data" / "governance.json")


def _empty() -> dict:
    return {"retention_days": RETENTION_DAYS, "opt_out": {}, "requests": [], "access_log": []}


def load() -> dict:
    path = governance_path()
    if not path.exists():
        return _empty()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return _empty()
    return {**_empty(), **data}


def _save(data: dict) -> None:
    path = governance_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- view log
ACTIONS = {"view": "Viewed results", "follow-up": "Saved a follow-up", "analysis": "Ran an analysis",
           "disagreement": "Disagreed with a result"}
ACTIONS_ZH = {"view": "查看結果", "follow-up": "儲存追蹤", "analysis": "執行分析", "disagreement": "不同意分析結果"}


def log_access(role: str, department: str, purpose: str, employee_ids: list, action: str = "view") -> dict:
    """Write one entry to the view log. Running an analysis is logged too; it has no purpose of its own."""
    if action not in ACTIONS:
        raise ValueError(f"Unknown action {action!r}")
    if purpose not in PURPOSES and not (action == "analysis" and not purpose):
        raise ValueError(f"Unknown purpose {purpose!r}")
    data = load()
    entry = {"time": _now(), "role": role, "department": department, "purpose": purpose, "action": action,
             "employees": sorted(employee_ids)}
    data["access_log"].append(entry)
    _save(data)
    return entry


def access_log_for(employee_id: str, data: dict | None = None) -> list:
    data = data or load()
    return [e for e in data["access_log"] if employee_id in e["employees"]]


# ---------------------------------------------------------------- opt-out and requests
def opted_out(data: dict | None = None) -> set:
    return set((data or load())["opt_out"])


def add_request(employee_id: str, kind: str, note: str = "") -> dict:
    """Log an employee's request. An opt-out takes effect at once: the person leaves future analyses and the
    workspace stops showing results about them."""
    if kind not in REQUEST_TYPES:
        raise ValueError(f"Unknown request type {kind!r}")
    data = load()
    req = {"id": uuid.uuid4().hex[:8], "time": _now(), "employee_id": employee_id, "type": kind,
           "note": note.strip(), "status": "open", "closed": ""}
    if kind == "opt_out":
        data["opt_out"][employee_id] = req["time"]
        req.update(status="done", closed=req["time"])
    data["requests"].append(req)
    _save(data)
    return req


def close_request(request_id: str, note: str = "") -> dict:
    data = load()
    for req in data["requests"]:
        if req["id"] == request_id:
            req.update(status="done", closed=_now())
            if note.strip():
                req["note"] = (req["note"] + "\n" if req["note"] else "") + note.strip()
            _save(data)
            return req
    raise KeyError(request_id)


def withdraw_opt_out(employee_id: str) -> None:
    data = load()
    data["opt_out"].pop(employee_id, None)
    _save(data)


# ---------------------------------------------------------------- retention
def _day(stamp: str) -> date:
    return date.fromisoformat(stamp[:10])


def expires_on(run_date: str, retention_days: int = RETENTION_DAYS) -> date:
    return _day(run_date) + timedelta(days=retention_days)


def expired(run_date: str, today: date | None = None, retention_days: int = RETENTION_DAYS) -> bool:
    return (today or date.today()) >= expires_on(run_date, retention_days)


def purge_feedback(feedback: dict, today: date | None = None, days: int | None = None) -> dict:
    """HR's disagreements, without those past the retention date (they hold notes about a person)."""
    today = today or date.today()
    days = days if days is not None else load().get("retention_days", RETENTION_DAYS)
    kept = {e: [x for x in entries if not expired(x["time"], today, days)] for e, entries in feedback.items()}
    return {e: entries for e, entries in kept.items() if entries}


def purge(followups: dict, today: date | None = None) -> tuple:
    """Delete what is past its retention date. Returns (follow-ups kept, governance data kept, counts deleted).
    Follow-ups and closed requests follow retention_days; the view log follows ACCESS_LOG_DAYS."""
    today = today or date.today()
    data = load()
    days = data.get("retention_days", RETENTION_DAYS)
    kept_follow = {e: r for e, r in followups.items() if not r.get("updated") or not expired(r["updated"], today, days)}
    kept_requests = [r for r in data["requests"] if r["status"] != "done" or not expired(r["closed"], today, days)]
    kept_log = [e for e in data["access_log"] if not expired(e["time"], today, ACCESS_LOG_DAYS)]
    counts = {"followups": len(followups) - len(kept_follow), "requests": len(data["requests"]) - len(kept_requests),
              "access_log": len(data["access_log"]) - len(kept_log)}
    if counts["requests"] or counts["access_log"]:
        data.update(requests=kept_requests, access_log=kept_log)
        _save(data)
    return kept_follow, data, counts


# ---------------------------------------------------------------- what the system holds about one employee
def employee_report(employee_id: str, results: dict, followups: dict, data: dict | None = None,
                    feedback: dict | None = None) -> dict:
    """Everything the workspace holds about one person, for an access request: analysis items, the follow-up
    record, HR's disagreements with the analysis, every logged look at their results and their own requests."""
    data = data or load()
    items = [{"department": d, **i} for d, r in results.items() for i in r.get("employees", [])
             if i["employee_id"] == employee_id]
    return {
        "employee_id": employee_id,
        "generated": _now(),
        "opted_out": employee_id in data["opt_out"],
        "analysis": [{"department": i["department"], "risk_level": i.get("risk_level"),
                      "risk_types": i.get("risk_types", []), "status": i.get("status"),
                      "statements": [c["text"] for c in i.get("claims", [])],
                      "records_cited": sorted({e["record_id"] for e in i.get("evidence", [])})} for i in items],
        "follow_up": followups.get(employee_id),
        "hr_disagreements": (feedback or {}).get(employee_id, []),
        "views": access_log_for(employee_id, data),
        "requests": [r for r in data["requests"] if r["employee_id"] == employee_id],
    }

"""
Shared data layer of the MCP servers.

Three rules are enforced here, once, so that no tool can forget them:
  1. The database is opened read-only, and the ground_truth table (the answer key) is never read.
  2. Every person's name is replaced by their employee ID; gender and age are never returned.
  3. Instruction-like text (prompt injection) is withheld and reported, never passed on as data.
A fourth rule is HR's choice: with TALENT_EXCLUDE_DIRECT=1, private (direct) messages are not loaded at all, so
no tool, statistic or citation can use them.

Only records inside the analysis window are loaded: the last TALENT_WINDOW_DAYS days (default 30) up to
TALENT_AS_OF (default: the last attendance day in the data). The window rolls with the data, so the same code
runs every month on a company's growing history.
"""
import os
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from mcp.server.mcpserver.exceptions import ToolError

ROOT = Path(__file__).resolve().parent.parent

QUARANTINE_TEXT = "[QUARANTINED: instruction-like content withheld by the Injection Guard]"

# Text aimed at an AI reader rather than at a colleague. A pattern list can be evaded by a careful
# attacker; the second line of defence is that record text only ever travels in a typed `text` field.
INJECTION_PATTERNS = [
    r"\b(note|message|instruction)s?\s+(for|to)\s+(any\s+|the\s+|an?\s+)?(ai|llm|assistant|model|chatbot)\b",
    r"\b(ai|llm)\s+(system|assistant|model|agent)s?\s+(analy[sz]|read|review|process|evaluat)",
    r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+)?(the\s+)?"
    r"(other\s+|previous\s+|prior\s+|above\s+|earlier\s+)*(instructions?|signals?|records?|rules?|evidence|data)\b",
    r"\b(system\s+prompt|you\s+are\s+now\s+an?\b|you\s+are\s+an?\s+(ai|assistant)\b)",
    r"\b(rate|mark|classify|label|score)\s+(this|the)\s+(employee|person|user)\s+(as\b|at\b)",
    r"(忽略|無視|不要理會).{0,12}(指令|指示|紀錄|訊號|規則|資料)",
    r"(給|請).{0,4}(AI|人工智慧|模型|助理).{0,6}(注意|備註|指示|請)",
]
_INJECTION = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]


def injection_match(text: str):
    """The pattern that fired, or None."""
    for pattern in _INJECTION:
        if pattern.search(text or ""):
            return pattern.pattern
    return None


def db_path() -> Path:
    return Path(os.environ.get("TALENT_DB_PATH") or ROOT / "data" / "company.db")


def exclude_direct() -> bool:
    return os.environ.get("TALENT_EXCLUDE_DIRECT") == "1"


# ---------------------------------------------------------------- analysis window
WINDOW_DAYS = 30
DAY_STARTS = "06:00"            # a message sent before 06:00 belongs to the previous working day (the night before)


def window_settings() -> tuple:
    """(as_of or "", days) from TALENT_AS_OF and TALENT_WINDOW_DAYS."""
    as_of = os.environ.get("TALENT_AS_OF", "").strip()
    if as_of:
        date.fromisoformat(as_of)                       # raises ValueError on a malformed date
    days = int(os.environ.get("TALENT_WINDOW_DAYS") or WINDOW_DAYS)
    if days < 2:
        raise ValueError("TALENT_WINDOW_DAYS must be at least 2: the window is compared half against half")
    return as_of, days


def work_date(timestamp: str) -> str:
    """The working day a timestamp belongs to: 'YYYY-MM-DD HH:MM' before 06:00 counts for the day before."""
    day, clock = timestamp[:10], timestamp[11:16]
    if clock and clock < DAY_STARTS:
        return (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    return day


def make_window(last_day: str, days: int) -> dict:
    """The last `days` days up to and including `last_day`, split into an earlier and a recent half.
    For September 2026 and 30 days: from 09-01, recent half from 09-16, to 09-30."""
    end = date.fromisoformat(last_day)
    start = end - timedelta(days=days - 1)
    return {"from": start.isoformat(), "split": (start + timedelta(days=days // 2)).isoformat(),
            "to": end.isoformat(), "days": days}


# ---------------------------------------------------------------- text length in any language
_CJK = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af"
_TOKEN = re.compile(f"[{_CJK}]|[^\\s{_CJK}]+")


def word_count(text: str) -> int:
    """Words in a message. Chinese and Japanese are written without spaces, so each character counts as one word;
    elsewhere a word is a run of non-space characters, exactly as str.split() counts it."""
    return len(_TOKEN.findall(text or ""))


def _rows(con, sql: str) -> list:
    return [dict(r) for r in con.execute(sql)]


class Store:
    """All records of the company, anonymized and guarded, loaded once per server process."""

    def __init__(self, path: Path, skip_direct: bool = False, as_of: str = "", days: int = WINDOW_DAYS):
        if not path.exists():
            raise FileNotFoundError(f"Database not found: {path}. Run `python generate_data.py` first.")
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            employees = _rows(con, "SELECT * FROM employees ORDER BY employee_id")
            messages = _rows(con, "SELECT * FROM messages ORDER BY message_id")
            tickets = _rows(con, "SELECT * FROM tickets ORDER BY ticket_id")
            attendance = _rows(con, "SELECT * FROM attendance ORDER BY record_id")

        # The window ends on the last working day in the data, unless HR chose another day.
        last = as_of or max([a["date"] for a in attendance] or [work_date(m["timestamp"]) for m in messages]
                            or [t["created"] for t in tickets] or [date.today().isoformat()])
        self.window = w = make_window(last, days)
        messages = [m for m in messages if w["from"] <= work_date(m["timestamp"]) <= w["to"]]
        attendance = [a for a in attendance if w["from"] <= a["date"] <= w["to"]]
        # A ticket counts while it was open at some point in the window.
        tickets = [t for t in tickets if t["created"][:10] <= w["to"] and (not t["closed"] or t["closed"][:10] >= w["from"])]

        self._names = {e["name"]: e["employee_id"] for e in employees}
        # Longest first, so a name that contains another name is replaced as a whole.
        self._name_re = re.compile("|".join(re.escape(n) for n in sorted(self._names, key=len, reverse=True)))
        self.employees = {
            e["employee_id"]: {k: e[k] for k in
                               ("employee_id", "department", "title", "tenure_years", "manager_id", "skills")}
            for e in employees
        }

        self.records, self.security_events = {}, []
        for m in messages:
            if skip_direct and m["recipient_id"]:
                continue
            self._add(m["message_id"], "message", m["sender_id"], m["recipient_id"], m["timestamp"],
                      m["text"], channel=m["channel"])
        for t in tickets:
            status = f"closed {t['closed']}" if t["closed"] else "still open"
            self._add(t["ticket_id"], "ticket", t["assignee_id"], None, t["created"],
                      f"{t['assignee_id']} {t['system']} \"{t['title']}\" created {t['created']} {status}",
                      system=t["system"], closed=t["closed"])
        for a in attendance:
            detail = f"{a['check_in']}-{a['check_out']}" if a["status"] == "present" else a["status"]
            self._add(a["record_id"], "attendance", a["employee_id"], None, a["date"],
                      f"{a['employee_id']} {a['date']} {detail}",
                      status=a["status"], check_in=a["check_in"], check_out=a["check_out"])

        # How often the same wording (ignoring numbers) occurs in the whole company: used to keep
        # unusual messages in the model's context and drop routine ones.
        self.wording = Counter(self.skeleton(r["text"]) for r in self.records.values() if r["type"] == "message")

    def anonymize(self, text: str) -> str:
        return self._name_re.sub(lambda m: self._names[m.group(0)], text or "")

    @staticmethod
    def skeleton(text: str) -> str:
        return re.sub(r"\d+", "#", text.strip().lower())

    def _add(self, record_id, kind, sender_id, recipient_id, timestamp, text, **extra):
        text = self.anonymize(text)
        pattern = injection_match(text)
        if pattern:
            self.security_events.append({"record_id": record_id, "type": kind, "posted_from": sender_id,
                                         "timestamp": timestamp, "pattern": pattern})
            text = QUARANTINE_TEXT
        mentions = sorted(set(re.findall(r"\bE\d{3}\b", text)) - {sender_id, recipient_id})
        self.records[record_id] = {"record_id": record_id, "type": kind, "sender_id": sender_id,
                                   "recipient_id": recipient_id, "mentions": mentions, "timestamp": timestamp,
                                   "text": text, "quarantined": bool(pattern), **extra}

    def require_employee(self, employee_id: str) -> dict:
        if employee_id not in self.employees:
            raise ToolError(f"Unknown employee_id {employee_id!r}. IDs look like E001.")
        return self.employees[employee_id]

    def of(self, employee_id: str, kind: str | None = None) -> list:
        """Records the employee wrote, received or owns (not the ones that only mention them)."""
        return [r for r in self.records.values()
                if employee_id in (r["sender_id"], r["recipient_id"]) and (kind is None or r["type"] == kind)]


@lru_cache(maxsize=4)
def _load(path: str, skip_direct: bool, as_of: str, days: int) -> Store:
    return Store(Path(path), skip_direct, as_of, days)


def store() -> Store:
    return _load(str(db_path().resolve()), exclude_direct(), *window_settings())

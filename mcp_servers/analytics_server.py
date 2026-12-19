"""
hr-analytics-server: exact counts and department baselines, so "unusual" is a number and not a tone.

Run (stdio):  python -m mcp_servers.analytics_server
"""
from datetime import date
from statistics import mean, pstdev
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from mcp_servers.common import store, word_count

mcp = MCPServer("hr-analytics-server", instructions="Exact counts computed from company records.",
                log_level="WARNING")

LATE_CHECKOUT = "20:00"
NIGHT_FROM, NIGHT_TO = "21:00", "06:00"
SOLE_OWNER_MIN = 3             # a system needs this many tickets before "only one person handles it" means anything
SAMPLE = 6                     # record IDs returned as examples, so a claim about a count can be cited

METRICS = ["tickets_assigned", "tickets_closed", "personal_leave_days", "leave_days",
           "late_checkout_ratio", "night_message_ratio", "messages_sent", "reply_length_change"]


def _ratio(part: list, whole: list) -> float:
    return round(len(part) / len(whole), 2) if whole else 0.0


def _stats(employee_id: str) -> dict:
    s = store()
    s.require_employee(employee_id)
    split = s.window["split"]             # earlier half / recent half of the analysis window
    sent = [r for r in s.of(employee_id, "message") if r["sender_id"] == employee_id and not r["quarantined"]]
    tickets = s.of(employee_id, "ticket")
    days = s.of(employee_id, "attendance")
    present = [r for r in days if r["status"] == "present"]
    leave = [r for r in days if r["status"] != "present"]
    personal = [r for r in leave if r["status"] == "personal_leave"]
    late = [r for r in present if r["check_out"] >= LATE_CHECKOUT]
    night = [r for r in sent if r["timestamp"][11:] >= NIGHT_FROM or r["timestamp"][11:] < NIGHT_TO]
    first = [len(r["text"]) for r in sent if r["timestamp"][:10] < split]
    second = [len(r["text"]) for r in sent if r["timestamp"][:10] >= split]
    # Too few messages in either half would make the trend noise.
    change = round(mean(second) / mean(first) - 1, 2) if len(first) >= 5 and len(second) >= 5 else 0.0

    def words(first_half: bool):
        counts = [word_count(r["text"]) for r in sent if (r["timestamp"][:10] < split) == first_half]
        return round(mean(counts), 1) if counts else 0.0

    every_system = [r for r in s.records.values() if r["type"] == "ticket"]
    sole = []
    for system in sorted({t["system"] for t in tickets}):
        owners = [t["sender_id"] for t in every_system if t["system"] == system]
        if len(owners) >= SOLE_OWNER_MIN and set(owners) == {employee_id}:
            sole.append(system)

    def ids(records):
        return [r["record_id"] for r in records[:SAMPLE]]

    return {
        "employee_id": employee_id,
        "tickets_assigned": len(tickets),
        "tickets_closed": sum(1 for t in tickets if t["closed"]),
        "leave_days": len(leave),
        "personal_leave_days": len(personal),
        "present_days": len(present),
        "late_checkout_days": len(late),
        "late_checkout_ratio": _ratio(late, present),
        "late_checkout_weeks": len({date.fromisoformat(r["timestamp"][:10]).isocalendar()[:2] for r in late}),
        "messages_sent": len(sent),
        "night_messages": len(night),
        "night_message_ratio": _ratio(night, sent),
        "reply_length_change": change,
        "avg_words_first_half": words(True),
        "avg_words_second_half": words(False),
        "sole_owner_systems": sole,
        "window": dict(s.window),
        "examples": {
            "leave": ids(leave),
            "late_checkout": ids(late),
            "night_message": ids(night),
            "sole_owner_ticket": ids([t for t in tickets if t["system"] in sole]),
        },
    }


@mcp.tool()
def employee_stats(employee_id: str) -> dict[str, Any]:
    """Ticket load, leave days, late check-outs (and how many weeks they are spread over), night messages,
    reply-length trend and systems only this person handles, with example record IDs."""
    return _stats(employee_id)


@mcp.tool()
def department_baseline(department: str, exclude_employee_id: str = "") -> dict[str, Any]:
    """Mean and spread of the same metrics for a department, optionally leaving one person out so that an
    outlier does not raise their own baseline."""
    people = [e["employee_id"] for e in store().employees.values()
              if e["department"] == department and e["employee_id"] != exclude_employee_id]
    if not people:
        raise ToolError(f"Unknown or empty department {department!r}")
    rows = [_stats(eid) for eid in people]
    out = {"department": department, "people": len(rows), "metrics": {}}
    for m in METRICS:
        values = sorted(r[m] for r in rows)
        out["metrics"][m] = {"mean": round(mean(values), 2), "std": round(pstdev(values), 2),
                             "median": values[len(values) // 2]}
    return out


@mcp.tool()
def count_events(employee_id: str, kind: str, date_from: str = "", date_to: str = "") -> dict[str, Any]:
    """Exact count and dates of one kind of event: "leave", "personal_leave", "late_checkout",
    "ticket_created", "ticket_closed" or "message_sent"."""
    s = store()
    s.require_employee(employee_id)
    pick = {
        "leave": ("attendance", lambda r: r["status"] != "present", "timestamp"),
        "personal_leave": ("attendance", lambda r: r["status"] == "personal_leave", "timestamp"),
        "late_checkout": ("attendance", lambda r: r["status"] == "present" and r["check_out"] >= LATE_CHECKOUT,
                          "timestamp"),
        "ticket_created": ("ticket", lambda r: True, "timestamp"),
        "ticket_closed": ("ticket", lambda r: bool(r["closed"]), "closed"),
        "message_sent": ("message", lambda r: r["sender_id"] == employee_id, "timestamp"),
    }
    if kind not in pick:
        raise ToolError(f"kind must be one of {sorted(pick)}")
    table, keep, date_field = pick[kind]
    hits = [r for r in s.of(employee_id, table) if keep(r)]
    hits = [r for r in hits
            if (not date_from or r[date_field][:10] >= date_from) and (not date_to or r[date_field][:10] <= date_to)]
    return {"employee_id": employee_id, "kind": kind, "count": len(hits),
            "dates": [r[date_field][:10] for r in hits][:60], "record_ids": [r["record_id"] for r in hits][:60]}


@mcp.resource("hr://metrics/definitions", mime_type="application/json")
def metric_definitions() -> dict[str, str]:
    """What each metric means, so the client can put the same definitions in front of the model."""
    w = store().window
    split = w["split"]
    return {
        "window": f"all metrics cover {w['from']} to {w['to']} ({w['days']} days); the recent half starts {split}",
        "late_checkout_ratio": f"share of present days with check-out at {LATE_CHECKOUT} or later",
        "late_checkout_weeks": "number of calendar weeks with at least one such late check-out",
        "night_message_ratio": f"share of sent messages between {NIGHT_FROM} and {NIGHT_TO}",
        "reply_length_change": f"mean message length from {split} compared with before it (-0.5 = half as long)",
        "avg_words_first_half": f"mean words per sent message before {split} (a Chinese character counts as a word)",
        "avg_words_second_half": f"mean words per sent message from {split}",
        "sole_owner_systems": f"systems whose tickets (at least {SOLE_OWNER_MIN}) all go to this person",
    }


@mcp.resource("hr://departments/{department}/baseline", mime_type="application/json")
def baseline_resource(department: str) -> dict[str, Any]:
    """Whole-department baseline. Use the department_baseline tool to leave one person out."""
    return department_baseline(department)


if __name__ == "__main__":
    mcp.run("stdio")

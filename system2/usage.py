"""
What an analysis cost, next to what it replaces.

Tokens are counted by system2.chat.Chat for every completion. The price per million tokens is not built in: it
changes and depends on the provider, so HR enters it (sidebar) or sets TALENT_PRICE_IN_PER_M and
TALENT_PRICE_OUT_PER_M (USD). A self-hosted model costs nothing per token.

One analysis covers the 30-day window, so the cost of one department's analysis is also its monthly cost.
"""
import os

READING_SECONDS = 5             # the final report's assumption: about 5 seconds for a person to read one record


def empty() -> dict:
    return {"input_tokens": 0, "output_tokens": 0, "calls": 0}


def add(total: dict, part: dict | None) -> dict:
    for k in empty():
        total[k] += int((part or {}).get(k, 0) or 0)
    return total


def summary(analyst: dict, judge: dict, decision_requests: int = 0) -> dict:
    """{"analyst", "judge", "decision_requests", "input_tokens", "output_tokens", "total_tokens"}."""
    both = add(add(empty(), analyst), judge)
    return {"analyst": analyst, "judge": judge, "decision_requests": decision_requests,
            "input_tokens": both["input_tokens"], "output_tokens": both["output_tokens"],
            "total_tokens": both["input_tokens"] + both["output_tokens"]}


def price_settings() -> tuple:
    """(USD per million input tokens, USD per million output tokens) from the environment; 0 when not set."""
    def read(name):
        try:
            return max(0.0, float(os.environ.get(name) or 0))
        except ValueError:
            return 0.0
    return read("TALENT_PRICE_IN_PER_M"), read("TALENT_PRICE_OUT_PER_M")


def cost(usage: dict | None, price_in: float, price_out: float):
    """USD for the tokens of an analysis, or None when no price is set (it would read as "free")."""
    if not usage or not (price_in or price_out):
        return None
    return usage["input_tokens"] / 1e6 * price_in + usage["output_tokens"] / 1e6 * price_out


def records_of(tables: dict, ids: list) -> int:
    """Records a person would have to read to review these employees by hand: messages they sent or received,
    their tickets and their attendance days."""
    ids = set(ids)
    m, t, a = tables["messages"], tables["tickets"], tables["attendance"]
    return int((m.sender_id.isin(ids) | m.recipient_id.isin(ids)).sum() + t.assignee_id.isin(ids).sum()
               + a.employee_id.isin(ids).sum())


def reading_hours(records: int) -> float:
    return records * READING_SECONDS / 3600

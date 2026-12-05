"""
verification-log-server: every auditor rejection is stored, in the same CSV the app's Verification Log tab reads.

Run (stdio):  python -m mcp_servers.log_server
Set TALENT_LOG_PATH to write somewhere else (tests and evaluation runs do).
"""
import csv
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from mcp_servers.common import ROOT

mcp = MCPServer("verification-log-server", instructions="Append-only log of verification findings.",
                log_level="WARNING")

COLUMNS = ["id", "timestamp", "test", "target", "input", "ai_output", "expected", "result", "error_type", "notes"]


def log_path() -> Path:
    return Path(os.environ.get("TALENT_LOG_PATH") or ROOT / "data" / "verification_log.csv")


def _read() -> list:
    path = log_path()
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _cell(value: str) -> str:
    """Model output ends up in a CSV that people open in Excel: stop it from being read as a formula."""
    value = str(value)[:800]
    return "'" + value if value[:1] in ("=", "+", "-", "@") else value


@mcp.tool()
def append_finding(test: str, target: str, ai_output: str, expected: str, error_type: str,
                   result: str = "FAIL", notes: str = "") -> dict[str, Any]:
    """Store one verification finding. Returns its ID."""
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    finding_id = f"V{len(_read()) + 1:03d}"
    row = {"id": finding_id, "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"), "test": _cell(test),
           "target": _cell(target), "input": "System 2 pipeline", "ai_output": _cell(ai_output),
           "expected": _cell(expected), "result": _cell(result), "error_type": _cell(error_type),
           "notes": _cell(notes)}
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            writer.writeheader()
        writer.writerow(row)
    return {"id": finding_id}


@mcp.tool()
def query_findings(error_type: str = "", since: str = "") -> dict[str, Any]:
    """Findings filtered by error type and by date (YYYY-MM-DD or later)."""
    rows = [r for r in _read()
            if (not error_type or r["error_type"] == error_type) and (not since or r["timestamp"] >= since)]
    return {"count": len(rows), "findings": rows[-100:]}


@mcp.resource("log://findings/summary", mime_type="application/json")
def findings_summary() -> dict[str, Any]:
    """Counts of stored findings by error type and by the check that produced them."""
    rows = _read()
    return {"total": len(rows), "by_error_type": dict(Counter(r["error_type"] for r in rows)),
            "by_check": dict(Counter(r["test"] for r in rows))}


if __name__ == "__main__":
    mcp.run("stdio")

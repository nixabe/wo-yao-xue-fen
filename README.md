# Talent Attrition Risk Agent

Early warning of attrition, burnout and key-person risk, where **every claim is checked before you see it**.
MCP servers and multi-agent verification. Course project, *AI Language Model System Integration*, Fall 2026.
中文說明（僅供參考）：[README.zh-TW.md](README.zh-TW.md)

## Problem and core pain points

A 50-person software company produces about **4,200 chat messages, tickets and attendance records a month**
(about six hours of reading), so nobody reads them.

- Resignations and burnout are noticed too late.
- A wrong flag can harm an innocent person, so an answer nobody can check is worse than none.
- A single LLM call credits messages to the wrong person, invents motives and can be talked to by the data.

**Target users:** HR partners, line managers, executives. The output is a set of **signals with evidence**, never
a verdict.

The data is a **synthetic** company with six planted cases (`generate_data.py`, `data/company.db`).

## Two systems

| | System 1 (midterm baseline) | System 2 (final) |
| --- | --- | --- |
| How | One prompt, one answer | MCP servers, an analyst agent, auditor agents, three runs compared |
| Verification | None | Every claim checked; rejected items and disagreement are shown |
| Precision of at-risk flags | 27–60% | 75–100% (below the 80% target in 2 of 6 rounds) |
| Recall | 100% | 33–100% (below the 80% target in some rounds) |
| Bad citations shown | 4–9 per round | 0 of 513 |
| Seconds per department | 92–97 | 152 average (misses the 120 s target) |

System 2 was measured on 2026-12-05 with a self-hosted OpenAI-compatible model on two synthetic companies, three
rounds each (System 1 on the first one only). People it missed were still listed as "uncertain".

**Read with care:** results vary between runs. On the company the rules had never seen, an innocent employee who worked
late for one release was flagged in 2 of 3 rounds; on the first company, some real cases ended as "uncertain". The
auditor thresholds were chosen on the first company. Details:
[verification log](VERIFICATION_LOG.md#third-live-run-2026-12-05-giving-the-judge-what-it-lacked), [final report](docs/final_report.md).

## MCP module architecture

![MCP architecture](docs/architecture.svg)

**MCP client:** the Agent Coordinator (`system2/coordinator.py`, `system2/hub.py`). It starts the servers over
stdio, discovers their tools and resources, and traces every call and read.

**MCP servers** (tools the model or agents call, and resources the client loads as context):

| Server | Module | Tools | Resources | Guarantees |
| --- | --- | --- | --- | --- |
| `hr-records-server` | `mcp_servers/records_server.py` | `get_record`, `list_records`, `get_employee`, `list_employees`, `scan_security_events` | `hr://employees` | Read-only; names become IDs; no gender or age; instruction-like text withheld |
| `hr-analytics-server` | `mcp_servers/analytics_server.py` | `employee_stats`, `department_baseline`, `count_events` | `hr://metrics/definitions`, `hr://departments/{department}/baseline` | Exact counts and department baselines |
| `verification-log-server` | `mcp_servers/log_server.py` | `append_finding`, `query_findings` | `log://findings/summary` | Audit trail of every rejection |

**Agents** (`system2/agents.py`):

| # | Agent | Type | Job |
| --- | --- | --- | --- |
| 1 | Injection Guard | code | Withholds text addressed to the AI and raises a security event |
| 2 | Analyst × 3 | LLM | Drafts claims with record IDs and quotes; may call 4 read-only tools |
| 3 | Evidence Auditor | code | The record exists, is about this person, and contains the quote |
| 4 | Grounding Auditor | code + judge LLM | Numbers, times, dates and each sentence must follow from the records; a cause must be written down, otherwise "reason unknown" |
| 5 | Statistics Auditor | code | Vetoes risk labels the numbers do not support (it never adds one) |
| 6 | Consistency Checker | code | Runs that disagree are reported as "uncertain" |

External services: only the LLM API (llama.cpp-compatible server, OpenAI, Claude or Gemini). The database is a
local SQLite file.

## Install and run

Needs Python 3.10 or newer (developed on 3.12).

```bash
git clone https://github.com/nixabe/wo-yao-xue-fen.git
cd wo-yao-xue-fen
pip install -r requirements.txt
streamlit run app.py
```

The app opens at `http://localhost:8501`. Choose a provider in the sidebar, then open page
**5 · System 2 Demo**, pick a department or one employee and press **Analyze with System 2**.

**API keys:** type the key in the sidebar, or set an environment variable listed in [`.env.example`](.env.example).
Never commit real keys.

**Local model:** start `llama-server` with tool calling enabled and a large enough context, then choose
`llama.cpp` in the sidebar.

```bash
llama-server -m your-model.gguf -c 32768 --jinja --port 8080
```

If the server refuses tool calls, System 2 still runs with pre-fetched MCP results and says so.

### Without any model or key

```bash
python -m unittest discover -s tests    # real MCP servers over stdio, scripted model that reproduces the failures
python replay_audit.py                  # runs the auditors on the saved System 1 outputs
python holdout_eval.py                  # Statistics Auditor on 90 new synthetic companies
```

### MCP servers on their own

The coordinator starts them automatically. Another MCP client can start any of them over stdio from the
repository root:

```bash
python -m mcp_servers.records_server
python -m mcp_servers.analytics_server
python -m mcp_servers.log_server
```

### Measure the KPIs again

```bash
python run_system2_eval.py --provider llama.cpp --repeats 3

# the same on a company the thresholds have never seen
python holdout_eval.py --make 5001 medium holdout.db
python run_system2_eval.py --db holdout.db --out docs/system2_holdout_live.json
```

## Repository map

| Path | Contents |
| --- | --- |
| `app.py`, `system2_page.py`, `ui.py` | Streamlit interface |
| `mcp_servers/` | The three MCP servers |
| `system2/` | MCP client, coordinator, agents, tool-calling chat |
| `analysis.py`, `llm.py` | System 1 and shared scoring |
| `tests/` | Automated tests |
| `docs/` | [Architecture diagram](docs/architecture.svg), [final report](docs/final_report.md), raw results, midterm logs |
| `poster/` | A3 poster and its build script (`python poster/build.py`, needs Edge or Chrome) |

## Limitations

- Event order and "does this follow?" rest on an LLM judge that is sometimes too strict and sometimes misses errors.
- A reworded injection can get past the pattern guard.
- Synthetic data only. Innocent look-alikes (family leave, release week) pass the Statistics Auditor.
- Latency is above target.
- No access control or employee consent process. Both are required before any real use.

## Member contributions

*To be completed by the team.*

| Member | Main responsibilities | Contribution (%) |
| --- | --- | --- |
| Member 1 (name) | | |
| Member 2 (name) | | |
| Member 3 (name) | | |

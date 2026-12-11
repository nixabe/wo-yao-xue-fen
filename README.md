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

**After the stability changes (live run of 2026-12-11):** precision 100% and recall 100% in all 6 rounds, on the
original company and on a new one that no rule had seen. The same people were flagged in every round (before: 33–75%
of them), nobody ended as "uncertain", 0 of 345 citations shown were bad, and a department took 86 and 100 seconds on
average. Analyst: self-hosted `echo`; judge: Clef-Flash; a different seed in every round. Small numbers: three people
at risk per company. The "needs review" list still changed between rounds, and 5 of 12 single-employee analyses lost
one draft to a server timeout. See
[the verification log](VERIFICATION_LOG.md#fourth-live-run-2026-12-11-the-stability-changes-with-the-real-model).

**Read with care:** the table above is the live run of 2026-12-05, where results varied between runs. On the company the rules had never seen, an innocent employee who worked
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
| 2 | Analyst × 3 | LLM | Drafts claims with record IDs and quotes; may call 4 read-only tools; one fixed seed per draft |
| 3 | Evidence Auditor | code | The record exists, is about this person, and contains the quote; a cited statistic must exist |
| 4 | Grounding Auditor | code + judge (the Analyst's model, or the decision model Clef-Flash) | Numbers, times, dates and each sentence must follow from the records; a cause must be written down, otherwise "reason unknown" |
| 5 | Statistics Auditor | code | Vetoes risk labels the numbers do not support, including overtime that falls in a single week (it never adds one) |
| 6 | Consistency Checker | code | Runs that disagree are reported as "uncertain" |

A risk label stands when the Analyst voted for it in that draft, the statistics support it, and at least one sentence
about the person survived the auditors in **any** draft. The judge reads each distinct sentence once.

External services: only the LLM API (a self-hosted llama.cpp server, OpenAI, Claude or Gemini) and, as an optional
judge, a self-hosted Clef-Flash server. The database is a local SQLite file.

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

**Clef-Flash as the judge:** Clef-Flash is a self-hosted *decision* model. It writes no text, so it cannot be the
Analyst, but it answers "do the records show this sentence?" with a probability and samples nothing: the same
sentence always gets the same verdict. Set the address and key, then choose it under **Judge** on the System 2 page.

```bash
export CLEF_BASE_URL=http://host:port/v1 CLEF_API_KEY=your-key
python run_system2_eval.py --provider llama.cpp --judge clef-flash
```

### Without any model or key

```bash
python -m unittest discover -s tests    # real MCP servers over stdio, scripted model that reproduces the failures
python replay_audit.py                  # runs the auditors on the saved System 1 outputs
python holdout_eval.py                  # Statistics Auditor on 90 new synthetic companies
python replay_drafts.py --judge none    # current auditors on the saved live drafts (drop --judge none to use Clef-Flash)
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
| `system2/` | MCP client, coordinator, agents, tool-calling chat, Clef-Flash judge |
| `analysis.py`, `llm.py` | System 1 and shared scoring |
| `tests/` | Automated tests |
| `docs/` | [Architecture diagram](docs/architecture.svg), [final report](docs/final_report.md), raw results, midterm logs |
| `poster/` | A3 poster and its build script (`python poster/build.py`, needs Edge or Chrome) |

## Limitations

- Event order and "does this follow?" rest on a judge model that is sometimes too strict and sometimes misses errors.
  Clef-Flash is repeatable, not infallible: in a small test it accepted a wrong comparison with the department mean.
- The live run after the stability changes is small: two synthetic companies from one generator, three people at
  risk each, one Analyst model. People whose label is vetoed ("needs review") still differ between runs.
- A model request that never answers holds an analysis for 30 minutes before the draft is dropped.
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

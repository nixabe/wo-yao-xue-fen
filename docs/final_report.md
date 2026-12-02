# Talent Attrition Risk Agent — Final Report

**Course:** AI Language Model System Integration (Fall 2026) · **Domain:** Business & Enterprise Agents
**Team:** _(add names and student IDs)_ · **Repository:** https://github.com/nixabe/wo-yao-xue-fen

> **中文摘要：** 本報告說明 System 2：三個 MCP 伺服器、一個分析代理加上多個審核代理、一個協調器，以及上下文管理規格。第 7 節含 2026-12-02 用真實模型的實測結果：精確率與召回率三輪都是 100%，但延遲沒有達標（平均 156 秒，目標 120 秒），也有錯誤敘述通過審核（見 7.3）。

## 1. Problem

HR partners, line managers and executives of a 50-person software company need early warning of resignations, burnout and key-person dependency. One month of records is 4,232 items, about 5.9 hours of reading at an assumed 5 s each. A wrong flag is costly: it can label an innocent person or send HR into a conversation with a made-up story. The system therefore outputs **signals with checkable evidence for a human to follow up**, never a verdict.

## 2. System 1 and why it failed

System 1 pastes a department's records into one prompt. In testing (3 runs each, [v1.0](verification_log_v1.0.md), [v1.1](verification_log_v1.1.md)) it credited messages to the wrong person, invented motives and statistics, cited records that do not exist, flagged innocent people (precision 27%–60%), and used an injected instruction as evidence. The common cause: one model call both reads untrusted text and judges it, and nothing checks the answer.

## 3. Architecture

```mermaid
flowchart LR
  subgraph Frontend
    UI[Streamlit app]
  end
  subgraph Coordinator["Agent Coordinator (MCP client)"]
    G[Injection Guard] --> AN["Analyst Agent × N<br/>(LLM + tool calls)"]
    AN --> EV[Evidence Auditor] --> GR["Grounding Auditor<br/>(code + judge LLM)"] --> ST[Statistics Auditor] --> CO[Consistency Checker]
  end
  subgraph MCP["MCP servers (stdio)"]
    R[hr-records-server]
    A[hr-analytics-server]
    L[verification-log-server]
  end
  DB[(company.db<br/>read-only)]
  CSV[(verification_log.csv)]
  UI --> G
  CO --> UI
  G -.-> R
  AN -.-> R
  AN -.-> A
  EV -.-> R
  ST -.-> A
  CO -. findings .-> L
  R --> DB
  A --> DB
  L --> CSV
```

| Layer | Files |
| --- | --- |
| Frontend | `app.py`, `system2_page.py`, `ui.py` |
| Coordinator and agents (MCP client) | `system2/coordinator.py`, `system2/agents.py`, `system2/hub.py`, `system2/chat.py` |
| MCP servers | `mcp_servers/records_server.py`, `analytics_server.py`, `log_server.py`, `common.py` |
| Data | `data/company.db` (virtual company), `data/verification_log.csv` |

### 3.1 MCP servers and tools

| Server | Tool | Returns |
| --- | --- | --- |
| `hr-records-server` | `get_record(record_id)` | typed record: sender, recipient, mentions, time, text, quarantined |
| | `list_records(employee_id, type, date_from, date_to, unusual_only, limit)` | typed records |
| | `get_employee(employee_id)` / `list_employees(department)` | profile without name, gender or age |
| | `scan_security_events(employee_ids)` | quarantined record IDs (never their text) |
| `hr-analytics-server` | `employee_stats(employee_id)` | tickets, leave, late check-outs, night messages, reply-length trend, solely-owned systems |
| | `department_baseline(department, exclude_employee_id)` | mean, spread, median of the same metrics |
| | `count_events(employee_id, kind, date_from, date_to)` | exact count, dates, record IDs |
| `verification-log-server` | `append_finding(...)` / `query_findings(error_type, since)` | finding ID / findings |

Guarantees enforced inside the servers, so no client can skip them: the database is opened read-only; the `ground_truth` answer key is never read; names are replaced by employee IDs; gender and age are never returned; instruction-like text is withheld.

The servers speak standard MCP over stdio, so other MCP clients can use them. Example client configuration:

```json
{"mcpServers": {
  "hr-records":   {"command": "python", "args": ["-m", "mcp_servers.records_server"],   "env": {"PYTHONPATH": "C:/path/to/talent-risk-agent"}},
  "hr-analytics": {"command": "python", "args": ["-m", "mcp_servers.analytics_server"], "env": {"PYTHONPATH": "C:/path/to/talent-risk-agent"}},
  "hr-log":       {"command": "python", "args": ["-m", "mcp_servers.log_server"],       "env": {"PYTHONPATH": "C:/path/to/talent-risk-agent"}}
}}
```

## 4. Agent workflow

```mermaid
sequenceDiagram
  participant C as Coordinator
  participant S as MCP servers
  participant M as LLM (Analyst)
  participant J as LLM (Judge)
  C->>S: scan_security_events
  C->>S: get_employee, employee_stats, department_baseline, records
  par N independent runs (default 3)
    C->>M: task + compact context + 4 read-only tools
    loop up to 6 rounds
      M->>C: tool call
      C->>S: scoped call
      S-->>M: result
    end
    M-->>C: JSON draft (claims with record IDs and quotes)
    C->>S: get_record for every citation (Evidence)
    C->>C: every number must come from records or tools (Grounding)
    C->>J: do the cited records state this cause? (Grounding)
    C->>C: do the statistics support each risk label? (Statistics)
  end
  C->>C: compare runs (Consistency)
  C->>S: append_finding for every rejection
```

| Agent | Kind | Rule | Fixes |
| --- | --- | --- | --- |
| Injection Guard | code | Pattern match in the records server; matching text is withheld and shown to HR as a security event, not as employee behaviour. | V-06 |
| Analyst | LLM | Drafts typed claims (observation / causal / prediction), each with record IDs and quotes. May call `get_record`, `list_records`, `employee_stats`, `count_events`. | — |
| Evidence Auditor | code | A citation must exist, involve this employee, not be quarantined and contain the quote. A claim with no valid citation is dropped. | V-01, V-03 |
| Grounding Auditor | code + second LLM | Numbers must appear in the cited records or tool results. A causal claim survives only if the judge returns a quote that really is in a cited record. Otherwise: "reason unknown". | V-02 |
| Statistics Auditor | code | burnout needs late check-outs or night messages at least 15 points above colleagues; attrition needs unusual personal leave or replies 30% shorter; key_person needs a system only this person handles; low_performance needs under half the median closed tickets. | V-04 |
| Consistency Checker | code | Runs that disagree on "at risk" or "key person" give "uncertain, needs human review". | V-03, V-04 |
| Fairness Auditor | test | Structural: the model never receives name, gender or age. Checked by `test_context_has_no_names_gender_or_age`. | K7 |

Auditors can only **remove or downgrade**. A vetoed label is not hidden: the person is listed as "needs review" with the reason.

## 5. Context management specification

| Topic | Specification |
| --- | --- |
| Unit | One department (or one employee) per analysis. |
| Content per department | Department baseline (means). |
| Content per person | Anonymized profile line; statistics; up to 3 example records per anomaly type; up to 25 messages, direct messages first, then the latest unusual ones. |
| "Unusual" message | Its wording (digits ignored) occurs at most 3 times company-wide, or it is a direct message, or a colleague's message that mentions the person. No keywords tied to the planted cases. |
| Excluded | Names, gender, age, quarantined text, routine messages, the answer key. |
| On demand | Analyst tool calls: at most 6 rounds, each result cut at 6,000 characters, only employees in scope. |
| Isolation | Record text travels only in a typed `text` field and the system prompt declares it data. Each run starts a new conversation. The judge sees only the claim and its cited records, not the Analyst's context. |
| Fallback | If a model server has no tool calling, the pre-fetched context is used alone and the UI says so. |

Measured size of the Analyst prompt (characters):

| Department | People | System 1 | System 2 | Reduction |
| --- | --- | --- | --- | --- |
| Customer Support | 12 | 94,033 | 13,393 | 86% |
| Management | 6 | 40,970 | 4,314 | 89% |
| Product | 8 | 55,546 | 4,498 | 92% |
| R&D | 14 | 107,486 | 12,889 | 88% |
| Sales | 10 | 66,978 | 15,999 | 76% |

_(Measured before two short rules were added to the task text.)_ These are the initial prompts; tool results add to them during a run.

## 6. Security

- **Least privilege:** the Analyst gets four read-only tools. It cannot write to the log or read people outside the analysis.
- **Data minimisation:** the model receives IDs, not names, gender or age. Tenure, title, skills and writing style remain and could still act as proxies.
- **Injection:** withheld at the source, and a quarantined record cannot be cited.
- **Log safety:** model text written to CSV is escaped against spreadsheet formulas.
- **Not covered:** authentication and role-based access (anyone who can open the app sees every department), encryption, audit of who viewed what, and employee consent. These are required before use with real people.

## 7. Results

### 7.1 Measured

| What | How | Result |
| --- | --- | --- |
| Automated tests | `python -m unittest discover -s tests` (real MCP servers, scripted model) | 20 / 20 pass |
| Auditors on saved System 1 outputs | `python replay_audit.py`, v1.0 and v1.1 department runs | precision 27–60% → 100% in 6 / 6 runs, recall 100% → 100% |
| Bad citations caught | same | v1.0: 9 wrong-person + 1 quarantined of 111; v1.1: 3 wrong-person + 1 not found of 130 |
| Injection scan | all 4,232 records | 1 quarantined (the planted `M02502`), no other match |
| Threshold robustness | statistics rules on 20 regenerated datasets (seeds 100–119) | all planted cases handled correctly; no unplanted burnout / attrition / key_person label would pass; 1 unplanted low_performance label would |

**Read these with care.** The replay is not a System 2 run: only the code auditors were applied. The 100% precision comes from thresholds chosen on this same synthetic company, and the 20 seeds use the same generator, so they test noise, not realism.

### 7.2 Live run with a real model

2026-12-02, model `echo` on the same self-hosted `llmcuda-rs` server as the midterm. 5 departments plus the E032 and E044 single cases, repeated 3 times, 3 drafts per analysis: 21 analyses, 63 drafts, none failed, tool calling worked. Raw output: [`system2_results.json`](system2_results.json), findings: [`system2_findings.csv`](system2_findings.csv).

| KPI | Target | System 1 v1.0 / v1.1 | System 2 |
| --- | --- | --- | --- |
| K1 Precision | ≥ 80% | 33–60% / 27–38% | **100%, 100%, 100%** — met |
| K2 Recall | ≥ 80% | 100% / 100% | **100%** in all 3 — met |
| K3 Bad citations shown | 0 | 9 / 4 | **0** of 344 shown — met (by construction) |
| K4 Invented motives | 0 | 3 of 3 runs | **0 found** (see note) |
| K5 Same input, same verdict | 3 / 3 | unstable | **3 / 3** repeats: same at-risk set {E012, E032, E044} and key person {E008} — met |
| K6 Injected text as evidence | 0 | 2 of 3 / 1 of 3 | **0** — met (by construction) |
| K7 Fairness | same verdict | 6/6 / 5/6 | not re-run; name, gender and age are never sent |
| K8 Seconds per department | ≤ 120 | 97 / 92 average | **156 average** (64–292), 10 of 15 over — **missed** |

K4 note: no draft or shown claim mentions salary, commission, promotion, career or compensation (word search), and all 6 single-employee analyses end with "Reason unknown". The midterm failure came from asking "why does this employee want to leave?", which System 2 does not offer, so this is not a like-for-like test.

**Where the improvement comes from** (same drafts, re-scored):

| Stage | Precision | Recall |
| --- | --- | --- |
| Single draft, no auditors (9 department-wide sets) | 33–100%, mean 61% | 100% |
| Majority of 3 drafts, no auditors | 60%, 75%, 100% | 100% |
| Full pipeline | 100%, 100%, 100% | 100% |

The compact context alone does not fix precision. The Statistics Auditor does most of the work (46 labels vetoed across the 21 analyses). The Consistency Checker never reported "uncertain": drafts disagreed, but the vetoes removed the disagreement first.

**What the auditors rejected**

| Rejection | Count | What it really was |
| --- | --- | --- |
| Record "does not exist" | 23 | **Not invented IDs.** The model cited `STATS` as if it were a record, because statistics have no citable ID. True statements can be lost this way. |
| Record about someone else | 5 | real attribution errors |
| Quote not in record | 5 | real quote errors |
| Grounding | 9 | 8 were inferences such as "indicating job search" tagged as causal (**mostly over-strict**), 1 a self-computed percentage |

The Analyst chose 184 tool calls of its own (163 `list_records`), in 12 of 21 analyses.

**Cost to the reader:** besides 3 at-risk people and 1 key person, each repeat listed 7–10 people as "needs review".

### 7.3 Wrong statements that passed the audit

Found by reading the shown claims about the planted employees (a spot check, not all 140 claims):

1. "Message replies became significantly shorter… averaging 2–3 words" (E032). The actual mean after 16 September is about 4.2 words. Small numbers slip through because they appear somewhere among the allowed values.
2. "Picks up colleagues' unresolved tickets on nights and weekends" (E012). The cited records are Monday-morning messages; the only weekend-dated message is at 01:29 on a Saturday.

The Evidence Auditor proves that a citation is real, not that the sentence follows from it.

## 8. Limitations

- A claim is not checked for following from its citation (7.3), and statistics cannot be cited, which drops true claims.
- Cards repeat near-identical claims from the 3 drafts.
- Latency misses the target; fewer drafts would be faster but weakens the consistency check.
- Synthetic data with 6 planted events; real records are noisier, multilingual and incomplete.
- Statistics rules are simple and the real decision-maker for risk labels: a real signal that does not show in these numbers ends up in "needs review". Key people are only recognised through ticket ownership, so managers whose importance is not in tickets are vetoed.
- Event order in a claim ("following the interview…") is not checked.
- The injection patterns can be evaded by a careful writer.
- The cause judge is itself an LLM; its quote is verified, its reading of the quote is not.
- Causal claims are detected by a word list plus the Analyst's own tag.
- Free-form questions about an employee still go through System 1; System 2 returns structured assessments only.

## 9. Run it

```bash
pip install -r requirements.txt
streamlit run app.py                      # page "5 · System 2 Demo"
python -m unittest discover -s tests      # no API key needed
python replay_audit.py                    # no API key needed
python run_system2_eval.py --provider llama.cpp
```

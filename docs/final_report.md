# Talent Attrition Risk Agent — Final Report

**Course:** AI Language Model System Integration (Fall 2026) · **Domain:** Business & Enterprise Agents
**Team:** _(add names and student IDs)_ · **Repository:** https://github.com/nixabe/wo-yao-xue-fen

> **中文摘要：** 本報告說明 System 2：三個 MCP 伺服器、一個分析代理加上多個審核代理、一個協調器，以及上下文管理規格。第 7 節含 2026-12-02 用真實模型的實測結果：精確率與召回率三輪都是 100%，但延遲沒有達標（平均 156 秒，目標 120 秒），也有錯誤敘述通過審核（見 7.3）。之後補上 MCP Resources 與新的查核（7.4），並用沒調過門檻的新資料評估（7.5）：真實個案大多保得住，但擋不下「家人住院請假」這類看起來很像的無辜者。7.2 是修改前的實測；7.6 是修改後（12/4）的實測：精確率仍 100%，但召回率降到 33–100%。7.7 是目前版本（12/5）：精確率 75–100%、召回率 33–100%，有一位趕上線的無辜員工被誤判；把缺的資訊補給裁判後，同一批草稿的判定結果幾乎沒變。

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

**Resources** (context the client application loads itself; the model cannot choose them):

| Server | Resource | Used by the coordinator for |
| --- | --- | --- |
| `hr-records-server` | `hr://employees` | anonymized profiles of the people in scope |
| `hr-analytics-server` | `hr://metrics/definitions` | metric definitions placed in the Analyst's context |
| | `hr://departments/{department}/baseline` | the department baseline shown to the model |
| `verification-log-server` | `log://findings/summary` | finding counts shown on the System 2 page |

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
  C->>S: read resources (employees, metric definitions, baselines)
  C->>S: employee_stats, department_baseline, records
  par N independent runs (default 3)
    C->>M: task + compact context + 4 read-only tools
    loop up to 6 rounds
      M->>C: tool call
      C->>S: scoped call
      S-->>M: result
    end
    M-->>C: JSON draft (claims with record IDs and quotes)
    C->>S: get_record for every citation (Evidence)
    C->>C: numbers, times, weekdays, dates, word counts (Grounding)
    C->>J: does each sentence follow from its records? is a cause stated? (Grounding)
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
| Grounding Auditor | code + second LLM | Numbers must appear in the cited records or tool results; "night" and "weekend" need a record from then; named dates must be cited; word counts must match measured reply lengths. A judge then checks every claim against its records and statistics. A causal claim survives only with a cited quote that explains something; otherwise "reason unknown". | V-02 |
| Statistics Auditor | code | burnout needs late check-outs or night messages at least 15 points above colleagues; attrition needs unusual personal leave or replies 30% shorter; key_person needs a system only this person handles; low_performance needs under half the median closed tickets. | V-04 |
| Consistency Checker | code | Runs that disagree on "at risk" or "key person" give "uncertain, needs human review". | V-03, V-04 |
| Fairness Auditor | test | Structural: the model never receives name, gender or age. Checked by `test_context_has_no_names_gender_or_age`. | K7 |

Auditors can only **remove or downgrade**. A vetoed label is not hidden: the person is listed as "needs review" with the reason.

## 5. Context management specification

| Topic | Specification |
| --- | --- |
| Unit | One department (or one employee) per analysis. |
| Content per department | Metric definitions and department baseline (means), both read as MCP resources. |
| Content per person | Anonymized profile line; statistics; up to 3 example records per anomaly type; up to 25 messages, direct messages first, then the latest unusual ones. |
| "Unusual" message | Its wording (digits ignored) occurs at most 3 times company-wide, or it is a direct message, or a colleague's message that mentions the person. No keywords tied to the planted cases. |
| Excluded | Names, gender, age, quarantined text, routine messages, the answer key. |
| On demand | Analyst tool calls: at most 6 rounds, each result cut at 6,000 characters, only employees in scope. |
| Isolation | Record text travels only in a typed `text` field and the system prompt declares it data. Each run starts a new conversation. The judge sees the claims, their cited records (with sender, recipient and channel), the metric definitions, the roles of the people mentioned and the person's statistics, not the Analyst's context. |
| Fallback | If a model server has no tool calling, the pre-fetched context is used alone and the UI says so. |

Measured size of the Analyst prompt (characters):

| Department | People | System 1 | System 2 | Reduction |
| --- | --- | --- | --- | --- |
| Customer Support | 12 | 94,033 | 13,393 | 86% |
| Management | 6 | 40,970 | 4,314 | 89% |
| Product | 8 | 55,546 | 4,498 | 92% |
| R&D | 14 | 107,486 | 12,889 | 88% |
| Sales | 10 | 66,978 | 15,999 | 76% |

_(Measured before two short rules, the metric definitions and two reply-length statistics were added.)_ These are the initial prompts; tool results add to them during a run.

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
| Automated tests | `python -m unittest discover -s tests` (real MCP servers, scripted model) | 28 / 28 pass |
| Auditors on saved System 1 outputs | `python replay_audit.py`, v1.0 and v1.1 department runs | precision 27–60% → 100% in 6 / 6 runs, recall 100% → 100% |
| Bad citations caught | same | v1.0: 9 wrong-person + 1 quarantined of 111; v1.1: 3 wrong-person + 1 not found of 130 |
| Injection scan | all 4,232 records | 1 quarantined (the planted `M02502`), no other match |
| Threshold robustness | statistics rules on 20 regenerated datasets (seeds 100–119) | all planted cases handled correctly; no unplanted burnout / attrition / key_person label would pass; 1 unplanted low_performance label would |

**Read these with care.** The replay is not a System 2 run: only the code auditors were applied. The 100% precision comes from thresholds chosen on this same synthetic company, and the 20 seeds use the same generator, so they test noise, not realism.

### 7.2 Live run with a real model

**Measured before the changes in 7.4. The current system is measured in 7.7.**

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

### 7.4 Changes made after the live run

| Gap | Change | Checked how |
| --- | --- | --- |
| Only MCP tools | Four resources, read by the coordinator (3.1) | automated test over stdio |
| "averaging 2–3 words" passed | Word counts must match reply lengths; the analytics server now reports average words | test; replay below |
| "nights and weekends" passed | Night and weekend wording needs a cited record from that time | test; replay below |
| Wrong dates ("Sept 18, 22–24") | Every named date must be the date of a cited record | test |
| Sentence not following from its records, wrong event order | The judge now checks every claim, not only causes | test with scripted verdicts only |
| A signal shown as the "Why" (1 of 3 repeats for E032) | A cause quote must explain something; a mislabelled signal is kept as an observation | test |

**Replay:** applying the new code checks to the 140 claims shown in the saved live run rejects exactly 2, the two sentences in 7.3. The judge's new question was tried with the real model afterwards (7.6).

### 7.5 Companies the thresholds have never seen

`python holdout_eval.py` generates 30 new companies per signal strength (seeds 5001–5030): different people carry the planted cases, signals are weaker, and three innocent look-alikes are added. Thresholds were not changed. No LLM is involved: the table says what the auditor would allow **if the Analyst accused the person**. Raw output: [`holdout_results.json`](holdout_results.json).

| Statistics Auditor on... | Tuning data | New, full signals | New, medium | New, weak |
| --- | --- | --- | --- | --- |
| True burnout label kept | 100% | 100% | 100% | 97% |
| True attrition label kept | 100% | 100% | 100% | 67% |
| Injection case kept as attrition | 100% | 100% | 100% | 100% |
| Key person kept | 100% | 100% | 100% | 100% |
| Decoy and quiet performer **not** stopped | 0% | 0% | 0% | 0% |
| Family leave **not** stopped | - | 100% | 100% | 100% |
| One release week of late work **not** stopped | - | 63% | 67% | 93% |
| Busy fortnight of short replies **not** stopped | - | 100% | 97% | 100% |
| Precision if the statistics alone decided | 100% | 53% | 53% | 47% |

- The veto keeps true cases well, except weak attrition (a third would be vetoed).
- It **cannot** tell family leave, a release week or a busy fortnight from a real signal. On such people only the model's judgement and the human reader stand between a look-alike and a flag.
- So the 100% precision in 7.2 is a result about one company built around these rules, not a property of the system.
- The holdout was written by the authors of the rules, so it is not an independent test. The full pipeline was then run on one such company (7.6).

### 7.6 Second live run (2026-12-04)

Same model server, 5 departments plus the two planted attrition and injection cases one by one, 3 rounds of 3 drafts,
on **two** synthetic companies: the original one and a new one the thresholds had never seen (`holdout.db`, seed 5001,
medium signals, with three innocent look-alikes). Raw output:
[`system2_results_v2.json`](system2_results_v2.json), [`system2_holdout_live.json`](system2_holdout_live.json).

| | 2026-12-02, original | 2026-12-04, original | 2026-12-04, new company |
| --- | --- | --- | --- |
| Precision, 3 rounds | 100 / 100 / 100% | 100 / 100 / 100% | 100 / 100 / 100% |
| Recall (target 80%) | 100 / 100 / 100% | 100 / **33** / 100% | **33 / 67 / 67%** |
| Same verdict every round | yes | **no** | **no** |
| Bad citations shown | 0 of 344 | 0 of 216 | 0 of 211 |
| Claims shown | 140 | 84 | 95 |
| Seconds per department, mean (target 120) | 156 | 146 | 176 |
| Single unaudited draft, precision | 33–100%, mean 61% | 75–100%, mean 89% | 50–75%, mean 59% |

**What happened.** In all missed cases the Analyst had accused the right person. The stricter judge then removed every
sentence of at least one draft, the label fell with it, and the runs "disagreed". Every missed person was still listed,
as **uncertain**. Some rejections were right (an invented "9 different colleagues in a single week"; "4 leave days
between the 18th and 24th" when there were 3). Some were wrong, because the judge is not given the sender, recipient,
channel, job title or metric definitions.

**Innocent look-alikes on the new company:** none was counted at risk. The Analyst never accused the person on family
leave; the busy-fortnight accusations were vetoed by the statistics; the release-week employee was accused by the
drafts and ended as "uncertain" in all 3 rounds.

**The trade-off.** Replaying the same drafts without the judge (code checks only, an estimate) gives recall 100% in all
6 rounds, but flags the innocent release-week employee in 2 of 3 rounds on the new company (precision 75%). Neither
setting is clearly better.

**Still passing:** "3 exclusive tickets" (there are 9), "reducing message frequency to 42" (no before and after).

**Fixed after this run** (so these numbers include the bugs): a date followed by "to 4.2 words" was read as a range of
word counts; dates and clock times from the metric definitions, and word counts without "average", were rejected.
These rejected true sentences.

### 7.7 Third live run (2026-12-05): giving the judge what it lacked

**Change.** The judge now also sees the sender, recipient and channel of each cited record, the title, department and
manager of the people mentioned (IDs only), the metric definitions, and one sentence saying that statistics cover the
whole month. The Analyst, the labelling rules and the thresholds are unchanged; the three bugs above are fixed. Code was
frozen during the runs. The new company is seed 5002 (`python holdout_eval.py --make 5002 medium holdout2.db`), not
used before. Raw output: [`system2_results_v3.json`](system2_results_v3.json),
[`system2_holdout2_live.json`](system2_holdout2_live.json).

| 2026-12-05, 3 rounds | Original company | New company (5002) |
| --- | --- | --- |
| Precision (target 80%) | 100 / 100 / 100% | 100 / **75 / 75%** |
| Recall (target 80%) | **67 / 33** / 100% | 100 / 100 / 100% |
| Same verdict every round | **no** | **no** |
| Bad citations shown | 0 of 213 | 0 of 300 |
| Claims shown | 84 | 120 |
| Seconds per department, mean (target 120) | 143 | 161 |
| Single unaudited draft, precision | 60–100%, mean 76% | 25–75%, mean 53% |

**Did the change help?** We audited identical drafts with the previous judge and the new one: four saved sets of drafts
(both runs of 2026-12-04 and 05), 12 rounds. Summary: [`judge_comparison.json`](judge_comparison.json).

| Same drafts, 12 rounds | Previous judge | New judge |
| --- | --- | --- |
| Sentences rejected by the judge | 114 | 75 |
| Sentences shown | 257 | 292 |
| Precision, mean | 95.8% | 95.8% |
| Recall, mean | 80.6% | 83.3% |
| Innocent people flagged / real cases missed | 2 / 7 | 2 / 6 |

It stopped most rejections about unknown recipients, senders and the split date, but **the verdicts hardly changed**.
One extra case in one round is too little to call an improvement. Our explanation for the low recall was wrong: most
remaining rejections are of interpretations ("indicates burnout", "intent to leave"). Differences between the runs of
12-04 and 12-05 come mainly from what the Analyst happened to write.

**Errors in the new runs.** On the original company, the burnout case (two rounds) and the injection case (one round)
ended as "uncertain". On the new company, the **innocent release-week employee was flagged in 2 of 3 rounds**; the
previous judge flags them on the same drafts too. The family-leave and busy-fortnight employees were never counted at
risk. Injected text never appeared as evidence.

**Still passing:** "night message frequency … significantly above the department" (one night message out of 55, on the
wrongly flagged employee), "multiple replies consisting of single words" (one reply of 12 is a single word).

**An option we have not built:** let the judge remove sentences but not labels. Estimated on the same drafts (code
checks only): recall 100% in 12 of 12 rounds, mean precision 92% (75% in 4 rounds), 4 false flags instead of 2.
Adopting it after seeing these data would be tuning on them.

## 8. Limitations

- Whether a sentence follows from its citation, including event order, rests on an LLM judge that is too strict in some places and misses errors in others (7.7). Statistics cannot be cited, which drops true claims.
- Results vary between runs: recall fell below target on one company and precision on another (7.7). A person who worked late for one release is not told apart from burnout.
- Cards repeat near-identical claims from the 3 drafts.
- Latency misses the target; fewer drafts would be faster but weakens the consistency check.
- Synthetic data with 6 planted events; real records are noisier, multilingual and incomplete.
- Statistics rules are simple and the real decision-maker for risk labels: a real signal that does not show in these numbers ends up in "needs review". Key people are only recognised through ticket ownership, so managers whose importance is not in tickets are vetoed.
- The injection patterns can be evaded by a careful writer.
- The judge is itself an LLM; its quote is verified, its reading is not.
- Innocent look-alikes pass the Statistics Auditor (7.5).
- Causal claims are detected by a word list plus the Analyst's own tag.
- Free-form questions about an employee still go through System 1; System 2 returns structured assessments only.

## 9. Run it

```bash
pip install -r requirements.txt
streamlit run app.py                      # page "5 · System 2 Demo"
python -m unittest discover -s tests      # no API key needed
python replay_audit.py                    # no API key needed
python holdout_eval.py                    # no API key needed
python run_system2_eval.py --provider llama.cpp
```

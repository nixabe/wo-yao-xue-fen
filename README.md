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

**Positioning:** software teams of 30–200 people without a people-analytics function or engagement surveys, with a
focus on key-person risk and sustained burnout. Survey-based products (Viva Glint, Peakon, Culture Amp) and
HRIS-based ones (Visier) are compared in
[docs/user_research_and_competitors.zh-TW.md](docs/user_research_and_competitors.zh-TW.md), with an interview plan
and an employee questionnaire.

The data is a **synthetic** company with six planted cases (`generate_data.py`, `data/company.db`).

## Two systems

| | System 1 (midterm baseline) | System 2 (final) |
| --- | --- | --- |
| How | One prompt, one answer | MCP servers, an analyst agent, auditor agents, three runs compared |
| Verification | None | Every claim checked; rejected items and disagreement are shown |
| Precision of at-risk flags | 27–60% | 100% in all 6 rounds (target 80%) |
| Recall | 100% | 100% in all 6 rounds (target 80%) |
| Bad citations shown | 4–9 per round | 0 of 345 |
| Seconds per department | 92–97 | 86 and 100 on average (target 120; slowest 141 and 210) |
| Analyst prompt size | 41k–107k characters | 6k–18k characters, 73–88% smaller |

System 2 was measured live on 2026-12-11 on two synthetic companies, three rounds each: the original one, and a new
one that no rule had seen. Analyst: the self-hosted model `echo`; judge: Clef-Flash; a different seed in every round.
The same people were flagged in every round and nobody ended as "uncertain". System 1 was measured on the first
company only. See
[the verification log](VERIFICATION_LOG.md#fourth-live-run-2026-12-11-the-stability-changes-with-the-real-model).

**Read with care:** each company has only three people at risk, so 100% means 9 of 9, and both companies come from
the same generator. The auditor thresholds were chosen on the first company. The "needs review" list still changed
between rounds, and 5 of 12 single-employee analyses lost one draft to a server timeout. Part of the speed and
stability gain may come from the Analyst model, which changed after the earlier runs. Before the stability changes
(live run of 2026-12-05) results varied between runs: precision 75–100%, recall 33–100%, 152 s per department, and an
innocent employee who worked late for one release was flagged in 2 of 3 rounds. Details:
[verification log](VERIFICATION_LOG.md#third-live-run-2026-12-05-giving-the-judge-what-it-lacked), [final report](docs/final_report.md).

## Why AI, what it costs, and what each part adds

Three questions from the demo feedback, answered with scripts that need no model (results in `docs/`).

**Could rules do it without AI?** ([`baseline_compare.py`](baseline_compare.py))

| Who is flagged at risk | Original company | New company (seed 5003) | 30 holdout companies |
| --- | --- | --- | --- |
| Above 70% of department colleagues on any signal | 15 flagged, 12 wrong (20%) | 17 flagged, 14 wrong (18%) | precision 16% |
| Above 70% of colleagues on two signals | precision 100%, recall 67% | precision 50%, recall 67% | precision 66%, recall 71% |
| Statistical criteria alone, no AI | precision 100%, recall 100% | precision 60%, recall 100% | precision 60%, recall 100% |
| System 2 (live, 3 rounds each) | 100% / 100% | 100% / 100% | not run live |

A ranking always flags someone, even in a healthy team. The numbers alone miss context (family leave, a busy
fortnight); reading the messages, with every sentence checked, removes those false alarms.

**Does it cost more than it saves?** Every analysis counts its tokens (`system2/usage.py`); enter your provider's
price under **Cost** in the sidebar (or `TALENT_PRICE_IN_PER_M`, `TALENT_PRICE_OUT_PER_M`) to see the amount next to
the hours of reading it replaces. One analysis covers 30 days, so it is also the monthly cost. A **pre-screen**
sends the model only people for whom at least one statistical criterion is met, since nobody else could be flagged
([`prescreen_eval.py`](prescreen_eval.py)): on three companies 16 of 150 people are read, the prompts are 71%
shorter, two of five departments need no model call at all, and precision and recall are unchanged on all 12 saved
rounds. Model tiers: four of the six agents are plain code, the judge can be the decision model Clef-Flash, and only
the Analyst writes text.

**Does every part earn its place?** ([`ablation.py`](ablation.py)) Each auditor switched off in turn, on the 12
saved rounds of real Analyst drafts (code checks only; the judge and the Injection Guard are not measured here):

| Switched off | What reaches HR |
| --- | --- |
| Nothing | precision 100%, recall 100%, no bad citation, no unsupported number or detail |
| Evidence Auditor | 3 citations to records that do not hold the quote |
| Number and detail checks | 5 sentences with numbers no record shows, 6 naming a night, weekend or date no record shows |
| Statistics Auditor | precision down to 60%, 11 innocent people flagged |
| Consistency (one draft instead of three) | recall down to 67%; drafts flag different people in 1 of 12 rounds |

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

### Risk criteria

The Analyst proposes labels; rules decide whether they stand and how high the risk is. Every person is compared with
their colleagues (the department without them): "above" means at least max(floor, 2 standard deviations) above the
colleagues' mean (`system2/agents.py`, `risk_criteria`).

| Label | Statistical criteria (any one is enough for the label to stand) |
| --- | --- |
| Burnout | Late check-outs (20:00 or later) 15 points above colleagues, spread over at least 2 weeks; or night messages (21:00–06:00) 15 points above colleagues |
| Attrition | At least 2 personal leave days and 1 day above colleagues; or messages 30% shorter in the recent half of the window |
| Key person | A system with at least 3 tickets, all handled by this person |
| Low performance | Fewer than half the colleagues' median tickets closed (median at least 5). Never shown in the HR workspace |

| Level | Rule (`rule_level`) |
| --- | --- |
| High | An attrition or burnout label stands, at least 2 of its statistical criteria are met, and at least one confirmed sentence rests on a chat message |
| Medium | An attrition or burnout label stands |
| Low | No such label stands (a key person alone is not "at risk") |
| Uncertain | The drafts disagree on whether the person is at risk |

Each card in the HR workspace says which rule set the level and with which numbers. The thresholds were chosen on
the synthetic company; validate them on a company's own history before any real use. Before 2026-12-19 the level
was the Analyst's own; on the saved live drafts the rule changes one person per round (the planted
prompt-injection case, one statistical criterion) from high to medium and leaves precision and recall unchanged.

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

The app opens at `http://localhost:8501`, in the **HR workspace**:

| Page | What HR does there |
| --- | --- |
| **Overview** | Team averages first (late check-outs, night messages, personal leave, reply length, each against the company) and recommendations for department heads, then the follow-up queue: people at risk, key people, and cases the checks left for a human, the outcomes of closed follow-ups and **how the signals held up** (per signal, how often HR found it useful or wrong; disagreements download as test cases). **Weekly digest** downloads a summary to paste into email, Teams or Slack: counts and employee IDs only, no names or sentences about anyone. Shows each department's latest analysis; a department not analysed yet shows the live run of 2026-12-11 as demo data, so no model or key is needed to look around. |
| **Department review** | Asks for the purpose of the look (supportive purposes only), shows only the people that purpose needs and logs them, then one card per person: how it was checked, only the sentences the auditors confirmed (each marked as coming from chat, numbers, attendance or tickets), the records behind them, why the level is what it is, suggested next steps for each signal, a follow-up form with an outcome, and **Disagree with this result?**: HR records a reason (context the records do not show, wrong records, normal for the role); the result is not changed, the case is kept as a test case and counted in the track record, and the employee's data report includes it. After an analysis it shows the tokens and cost, and how many people the AI read. **Run a new analysis** runs System 2 with the model chosen in the sidebar and keeps the result in `data/analyses.json` (not committed), replacing the department's previous one; the run is written to the view log. |
| **Follow-ups** | Status, owner, next check date, outcome and notes for each person; overdue items are flagged; CSV download. Stored in `data/followups.json`, which is not committed. |
| **Employee rights** | The notice employees get before any analysis; requests to see their data, correct it, contest a result or opt out (an opt-out applies at once); a downloadable report of everything held about one employee, including who looked at it. |
| **Data & privacy** | A switch to leave private messages out of new analyses (the MCP servers then never load them), what results may and may not be used for, the view log, and the status of each safeguard. |

The sidebar picks the role whose view is shown: **HR partner** (everything), **Department manager** (own department only) or **Executive** (team figures, no names). It is simulated: the prototype has no sign-in. Performance signals (`low_performance`) are never shown in the workspace; results expire after 90 days. View log, requests and opt-outs are stored in `data/governance.json`, which is not committed.

Choose **English** or **繁體中文** at the top of the sidebar: the HR workspace, sidebar and navigation follow it; the research pages and the AI's own sentences stay in English.

The research pages (problem, System 1, flaw diagnosis, architecture, System 2 demo with KPIs) are under
**Research & evaluation**. On **5 · System 2 Demo**, pick a department or one employee and press
**Analyze with System 2** to see every MCP call, the raw drafts and the scorecard.

**Analysis window:** the statistics cover the last 30 days up to the last attendance day in the data, compared half
against half (for the September data: 09-01 to 09-30, recent half from 09-16). Set `TALENT_AS_OF=YYYY-MM-DD` and
`TALENT_WINDOW_DAYS` to analyse another period; records outside the window are not loaded. A message sent before 06:00
counts for the night before. Message length is counted in words, with each Chinese character as one word.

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
python baseline_compare.py              # ranking and rules without AI, next to System 2
python prescreen_eval.py                # what the pre-screen saves, and that it changes no result
python ablation.py                      # each auditor switched off in turn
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
| `hr_page.py`, `hr_playbook.py`, `hr_governance.py` | HR workspace pages; suggested next steps, follow-up records, the saved run it opens with; roles, purpose of access, view log, retention, opt-out and employee requests |
| `mcp_servers/` | The three MCP servers |
| `system2/` | MCP client, coordinator, agents, tool-calling chat, Clef-Flash judge, token and cost meter (`usage.py`) |
| `baseline_compare.py`, `prescreen_eval.py`, `ablation.py` | Rules versus AI, pre-screen savings, ablation |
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
- Working hours (late from 20:00, night 21:00–06:00) are fixed for every company and department; shift work needs
  its own settings. The Analyst prompt and the night and weekend wording checks are English only.
- Latency is above target.
- Token counts and costs have not been measured live yet: the saved runs predate the meter. The pre-screen and
  ablation results come from replaying saved drafts; the Analyst was not asked again with the shorter prompt.
- A person whose only signal is in the chat (a job application with normal numbers) is never flagged, and with the
  pre-screen is not even read: a label needs a statistical criterion.
- HR disagreements are counted and exported, but nothing retrains or re-tunes the rules automatically.
- Roles are simulated: there is no sign-in, so anyone at the keyboard can pick a role. A legal review and a pilot that measures employee trust are also needed before any real use.
- The suggested next steps are a fixed playbook per signal, not advice written for the person.

## Member contributions

*To be completed by the team.*

| Member | Main responsibilities | Contribution (%) |
| --- | --- | --- |
| 沈昱安 | | |
| 張禹凡 | | |
| 林玟瑄 | | |
| 姜彥竹 | | |

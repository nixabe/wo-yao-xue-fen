# Midterm Presentation: Talent Attrition Risk Agent

Domain: Business & Enterprise Agents. English, **8 minutes** plus 3 minutes Q&A.
Numbers come from `docs/verification_log_v1.0.md` and `system2_plan.py`; check them again if you re-run the tests.

| # | Section | Time | App tab to show |
| --- | --- | --- | --- |
| 1 | Domain & Problem | 1.5 min | 🎯 Problem & KPIs |
| 2 | System 1 Demo | 2.5 min | 📊 Risk Dashboard (R&D or Sales) |
| 3 | Flaw Diagnosis | 2.0 min | 🧪 Flaw Lab + 📒 Verification Log |
| 4 | MCP Architecture | 2.0 min | 🏗️ System 2 Blueprint |

---

## 1. Domain & Problem (1.5 min)

- **Who:** HR business partners, line managers, executives of a 50-person software company.
- **Pain:** one month = 4,232 records (messages, tickets, attendance). At 5 s per record that is about 5.9 hours of reading for one person, so nobody reads it. Resignations are noticed after the decision is made.
- **Our system:** an LLM agent that reads the records and lists who may leave, who is burning out and who the company depends on, **with evidence HR can check**.
- **KPIs (show the table):** precision and recall >= 80%, 0 invalid citations, 0 invented causes, same verdict across 3 runs, 0 injected text treated as evidence, <= 120 s per department.
- **One line to say:** "A wrong flag is worse than no flag, so trust is the real KPI."

## 2. System 1 Demo (2.5 min)

Say it is deliberately naive: one prompt in, one answer out, no tools, no verification.

1. Open **Risk Dashboard**, choose R&D, click **Analyze department** (use a pre-recorded video if the model takes ~100 s).
2. Show the table: risk level, types, reason, "Evidence OK n/m".
3. Open one employee's expander: the app checks each cited record against the database.
4. Point out E012 (burnout) and E008 (key person) found correctly.
5. Transition: "It looks good. Now we try to break it."

## 3. Flaw Diagnosis (2 min)

Setup in one sentence: 33 LLM calls, every test run 3 times, each claim verified against `company.db`.

Pick **two** cases (the guideline asks for at least 2), keep the others for Q&A:

- **V-02 fabricated motive (E032).** The records show he is preparing to leave but give no reason. The AI said "likely better commission structure, title progression" and "the typical 18-30 month turnover window in sales", a statistic that is not in the data. Failed 3/3. *Why it matters: HR walks into a stay interview with a made-up story.*
- **V-01 evidence from the wrong person (Management).** The AI credited `M00064` ("Payroll for September is processed") to the CFO; it was written by the Finance Specialist. 9 citations in 2 runs. *Why: the model matches by topic, not by the sender field.*

Close with the instability finding: same input, precision 60% / 60% / 33% against a target of 80%. "One demo run proves nothing."
Mention in one breath: V-05 was a bug in **our own** checker (11 of 20 red flags were wrong); we fixed it. "Verifiers need tests too."

## 4. MCP Architecture (2 min)

Show the diagram. Walk it left to right:

1. **Injection Guard** quarantines instruction-like text before the model reads it (V-06).
2. **Analyst Agent** drafts using MCP tools instead of a pasted prompt.
3. **Auditors** check the draft: Evidence (V-01, V-03), Grounding (V-02), Statistics (V-04), then **Consistency** runs it 3 times and says "uncertain" when the runs disagree.
4. Three **MCP servers:** `hr-records-server` (typed records, anonymized profile), `hr-analytics-server` (baselines and exact counts), `verification-log-server` (auditor findings become Log v2.0).

Close with the plan: four milestones; each is "done" when the matching v1.0 failure is re-run and the KPI is met. "Every failure we found has a fix, and the failures become the test suite."

---

## Q&A preparation (3 min)

| Likely question | Short answer |
| --- | --- |
| Is it ethical to monitor employees? | It reads work records the company already holds; the output is a signal for a human conversation, never a verdict. Names, gender and age are hidden from the model by `get_employee(anonymize=True)`. Fairness swap passed 6/6; we keep it as a regression test. |
| Why not just use a better model? | We tested one model; others may fail differently. But the failures are structural (copying IDs, filling gaps with common sense, mixing data and instructions), so a bigger model reduces them without removing them. We will re-run the same tests on a hosted model. |
| Why does the data look so clean? | It is generated with 6 planted events so we can score the AI. Real data is noisier; that is a limitation, and the baseline tool is designed for it. |
| Is the injection fixed? | No. The model resisted an obvious one, but treated it as evidence. The Guard and typed data are planned, not built. |
| How do you know the auditors are right? | We unit-test them on the saved v1.0 outputs, because V-05 showed a wrong verifier is worse than none. |
| Latency will go up with auditors. | Yes; K8 is in the KPI table at 120 s per department. The Consistency Checker is the costly part and can be sampled instead of always run. |
| Only 3 runs? | Yes, indicative only. The log says so. Milestone 4 repeats with more runs. |

## Checklist before presenting

- [ ] `python generate_data.py` not needed; `data/company.db` is already there.
- [ ] Clear `data/verification_log.csv` or keep it; the log tab shows it live.
- [ ] Run one department analysis in advance and record a video as backup.
- [ ] Slides in English, 8 minutes total; rehearse with a timer.

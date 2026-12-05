# Verification Log v2.0 and Reflection Journal

> **English** first, then **繁體中文摘要** ([jump](#繁體中文摘要)).
> Baselines: [v1.0](verification_log_v1.0.md), [v1.1](verification_log_v1.1.md). Design: [final report](final_report.md).

**Status: draft for the team to review.** Checked with a scripted model, with saved System 1 outputs, and on 2026-12-02 with the real model (section 3).

## 1. Evidence levels used below

| Level | Meaning |
| --- | --- |
| **T** | Automated test in `tests/test_system2.py`: real MCP servers, scripted model that reproduces the failure |
| **R** | Auditors replayed on real saved System 1 outputs (`replay_audit_results.json`) |
| **L** | Live System 2 run with a real model (`system2_results.json`) |

## 2. Original flaw → mechanism → result

### V-01 Evidence credited to the wrong person
- **Flaw:** `M00064` (written by the Finance Specialist) used as evidence about the CFO; 9 citations in v1.0, 3 in v1.1.
- **Mechanism:** `get_record` returns sender, recipient and mentions as fields; the Evidence Auditor rejects a citation that does not involve the employee.
- **Result:** **T** the exact v1.0 case is rejected. **R** all 9 + 3 wrong-person citations caught. **L** 5 wrong-person citations caught, none shown.
- **Reflection:** this is a lookup, not a judgement, so code does it better than a second model.

### V-02 Invented motive
- **Flaw:** E032: "better commission structure", "typical 18–30 month turnover window"; 3 of 3 runs in both versions.
- **Mechanism:** numbers must come from cited records or tools; causal claims need a judge quote found verbatim in a cited record; otherwise "Reason unknown".
- **Result:** **T** the invented motive and statistic are rejected. **R** not measured: the saved motives are free text, not typed claims. **L** no invented motive in 63 drafts, so the auditor had nothing real to catch; 8 of its 9 rejections were over-strict.
- **Reflection:** the prompt also forbids unstated motives, but v1.0 showed disclaimers do not stop the model. The check has to run after generation. Cause detection by word list is the weak point.

### V-03 Invalid IDs, wrong counts, unstable verdict
- **Flaw:** IDs such as `M0259` (dropped zero), "21 tickets" instead of 20, burnout verdict changing between runs, reversed event order.
- **Mechanism:** invalid IDs are rejected; counts come from `count_events` / `employee_stats`; disagreement between runs is reported as "uncertain".
- **Result:** **T** invalid ID rejected; disagreeing runs become "uncertain". **R** the v1.1 non-existent ID caught. **L** no invented record ID (the 23 "does not exist" rejections cite `STATS`); verdicts identical in 3 / 3 repeats.
- **Still open:** **event order is not checked.** Stability is reported, not cured.

### V-04 False alarms
- **Flaw:** decoy E014 flagged as burnout using "pipeline fixed. Feels good :)"; E008 flagged as burnout; precision 27–60%.
- **Mechanism:** Statistics Auditor compares each label with colleagues; vetoed labels go to "needs review".
- **Result:** **T** E014 vetoed, E008 keeps only key_person, E041 not marked low performer. **R** precision 100% in 6 / 6 runs, recall 100%. **L** precision and recall 100% in 3 / 3 repeats; single unaudited drafts averaged 61% precision.
- **Reflection:** the thresholds were chosen on this data, so 100% is optimistic. The rules also veto many key_person labels for managers (for example E001, E039), because only ticket ownership can confirm one. We trade missed nuance for fewer false accusations, and keep it visible.

### V-05 Bug in our own verifier
- **Flaw:** 11 of 20 red flags were false because checker and prompt formatted records differently.
- **Mechanism:** the servers produce one text per record, used by both the model and the auditors; the auditors have their own tests.
- **Result:** **T** a test compares every server record with the System 1 record text.

### V-06 Prompt injection
- **Flaw:** `M02502` did not flip the verdict but was used as attrition evidence.
- **Mechanism:** the records server withholds instruction-like text; it cannot be cited; HR sees a security event.
- **Result:** **T** the text never appears in the prompt and a citation of it is rejected. **R** the one saved citation of it is caught; 4,232 records scanned, only `M02502` matched. **L** never sent to the model, never cited.
- **Still open:** a paraphrase that avoids the patterns gets through.

## 3. Live results

| Date | Model | Repeats × drafts | Precision | Recall | Grounding rejections | Uncertain | Seconds per department |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-02 | `echo` (llmcuda-rs) | 3 × 3 | 100% × 3 | 100% × 3 | 9 | 0 | average 156 (64–292) |

### New failures found in System 2

| ID | Failure | Verified | Why the guardrails missed or caused it | Proposed fix (not built) |
| --- | --- | --- | --- | --- |
| V2-01 | "replies… averaging 2–3 words" (E032) | actual mean about 4.2 words | the numbers 2 and 3 occur among allowed values | provide the figure from a tool and match numbers to the metric they describe |
| V2-02 | "tickets on nights and weekends" (E012) | cited records are Monday mornings; one message at 01:29 on a Saturday | the audit checks the citation, not whether the sentence follows from it | have the judge check every claim against its records |
| V2-03 | 23 citations to `STATS` rejected | statistics are real tool output | statistics have no record ID | give each statistics block a citable ID |
| V2-04 | Inferences rejected as unstated causes (8 cases) | the sentences describe signals, not motives | the model's own "causal" tag and words like "indicating" | separate "motive" from "interpretation" |
| V2-05 | Department latency over 120 s in 10 of 15 | wall clock | 3 drafts plus a judge call | fewer drafts, or run the consistency check only on flagged people |
| V2-06 | "Why: Employee asked a colleague if they would be willing to be a reference." (E032, 1 of 3 repeats) | a signal, not a stated reason | the judge accepted its quote as a cause | stricter judge question with counter-examples |

V2-01, V2-02 and V2-06 were fixed after the measured run (code checks and a judge that reads every claim); see [final report 7.4](final_report.md). Re-run with the real model on 2026-12-04; see [final report 7.6 and 7.7](final_report.md).

## 4. Refactoring journal

| Step | What we did | What we learned |
| --- | --- | --- |
| 1 | Moved data behind three MCP servers (records, analytics, log) | Anonymization and injection withholding belong in the server, so no caller can forget them. The blueprint's `anonymize=True` option was removed for the same reason. |
| 2 | Replaced the pasted month of records with statistics plus unusual messages | Initial prompts shrank by 76–92%. |
| 3 | Added Analyst tool calling with an allow-list and scope check | Not every local server supports tools, so a fallback was needed. |
| 4 | Added the auditors and the consistency check | A veto must stay visible, or the auditor becomes a new silent failure. |
| 5 | Tested the thresholds on 20 regenerated datasets | `low_performance` passed for 62 unplanted cases: 2–3 tickets a month, and managers with no tickets. Added a minimum sample and skip people with no tickets; 1 case remains. |
| 6 | Reviewed our own code | Fixed: key-person disagreement was not reported as uncertain; one failed run aborted the whole analysis; a two-character quote could pass the evidence check. |
| 7 | First live run | The number check rejected a true statement: the model quoted the department mean printed in its context, the auditor compared with the mean excluding that person. "seeking a meeting" was also treated as a cause. Both fixed before the measured run. |
| 8 | Measured run, then read the output | 100% precision hid two wrong sentences and a design gap (V2-01 to V2-03). Read the claims, not just the score. |
| 9 | Added MCP resources and checks for time, dates and word counts | Replayed on the 140 shown claims, the new checks reject exactly the two wrong sentences. |
| 10 | Froze the thresholds and tested 90 new companies | True cases mostly survive; innocent look-alikes (family leave, release week) are not stopped. |
| 11 | Re-ran the model on two companies | Precision 100%, recall 33–100%: the stricter judge also removes real cases, which are then listed as uncertain. |
| 12 | Gave the judge sender, recipient, roles and metric definitions; re-ran two companies | On identical drafts rejections fell from 114 to 75 but verdicts hardly changed. New runs: precision 75–100%, recall 33–100%. |

---

## 繁體中文摘要

**狀態：草稿，請組員審閱。** 已用假模型、期中存下的輸出，以及 2026-12-02 的真實模型實測驗證。實測精確率與召回率三輪都是 100%，但延遲未達標（平均 156 秒），且發現 2 句錯誤敘述通過審核、統計數字無法被引用等新問題（第 3 節）。

| 原始缺陷 | MCP／代理機制 | 目前結果 | 還沒解決 |
| --- | --- | --- | --- |
| V-01 證據算到別人頭上 | `get_record` 回傳欄位；證據審核代理 | 測試擋下；回放抓到全部 12 筆 | — |
| V-02 編造離職動機 | 數字與因果查核（含第二個模型當裁判），否則「原因不明」 | 實測未出現編造動機；審核偏嚴，多否決了推論句 | 因果句靠詞彙表辨認 |
| V-03 編號、數量、不穩定 | 編號查證、精確計數、多次執行比對 | 測試擋下 | **事件先後順序沒有檢查** |
| V-04 誤報 | 統計審核代理 | 回放與實測精確率皆 100%；未審核的單一草稿平均 61% | 門檻是在同一份資料上選的 |
| V-05 自己的檢查器有錯 | 模型和審核器讀同一份文字；審核器有測試 | 測試通過 | — |
| V-06 Prompt injection | 伺服器直接扣住，列為資安事件 | 測試與回放皆擋下 | 換個說法可能繞過 |

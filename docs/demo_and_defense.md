# 期末繳交清單、示範影片腳本、答辯準備

依據《Final Project Implementation Guide》的 Final Deliverables。

## 繳交清單

| 項目 | 狀態 | 還要做什麼 |
| --- | --- | --- |
| GitHub repository 連結 | 程式在本機 | commit 並 push |
| 3–5 分鐘示範影片 | 腳本如下 | 用真實模型錄影 |
| Final Report：架構圖、代理流程圖、上下文管理規格 | [final_report.md](final_report.md) 草稿 | 補組員姓名；需要 PDF 就匯出（確認 Mermaid 圖有顯示出來） |
| Verification Log & Reflection Journal | [verification_log_v2.0.md](verification_log_v2.0.md) 草稿 | 反思內容請用組員自己的話修改 |
| 口頭報告與現場答辯 | 問答如下 | 投影片、排練、分配每位組員的段落 |

評分比重：MCP 整合與功能 30%、AI 驗證流程 30%、創新與解題 20%、口頭報告與答辯 20%。

## 示範影片腳本（約 4 分鐘，英文旁白）

錄影前：啟動模型伺服器，`streamlit run app.py`，先完整跑一次確認時間。若分析超過 1 分鐘，剪掉等待畫面並在字幕註明。**下面的旁白描述的是設計上的行為，實際畫面不同時，照實際畫面講。**

| 時間 | 畫面 | 旁白 |
| --- | --- | --- |
| 0:00–0:30 | 1 · Problem & KPIs | "HR cannot read 4,000 records a month. A wrong flag is worse than no flag, so trust is the real KPI." |
| 0:30–1:10 | 2 · System 1 Demo、3 · Flaw Diagnosis | "One prompt, one answer. It credited messages to the wrong person, invented a motive, and used an injected note as evidence." |
| 1:10–1:40 | 4 · Architecture | "Data now sits behind three MCP servers. The Analyst drafts, auditors check, and three runs are compared." |
| 1:40–2:40 | 5 · System 2 Demo，Customer Support | 指出紅色資安事件："The injected text never reached the model." 打開一張卡片的 Verified evidence。 |
| 2:40–3:20 | 同頁，Rejected by auditors、MCP tool calls | "Every rejection has a reason, and every data access is a traced MCP call." |
| 3:20–3:45 | 3 · Flaw Diagnosis → Verification Log | "The auditors write the log themselves." |
| 3:45–4:15 | 架構頁或投影片 | "What it still cannot do: check event order, resist a cleverly worded injection, or prove itself on real data." |

## 答辯準備

| 可能的問題 | 回答重點 |
| --- | --- |
| Is this really MCP, or just function calls? | Three separate server processes speak MCP over stdio. The coordinator is an MCP client that discovers tools with `list_tools`. Other MCP clients can use the same servers. |
| Which agents are LLMs? | Two: the Analyst and the cause judge. The others are code on purpose, because checking an ID or a count is a lookup, not a judgement. |
| Are your auditors just hard-coding the answers? | The rules use general metrics compared with colleagues, with no employee IDs or keywords. But the thresholds were chosen on this synthetic data, so the 100% replay precision is optimistic. We say so in the report. |
| Then why use an LLM at all? | It reads text the statistics cannot: a reference request, a remark about being the only one who knows a job. Statistics only veto; they never add a finding. |
| Can the injection guard be bypassed? | Yes, by rewording. The second layers are typed fields, the "data, not instructions" rule, and auditors that check claims against records. |
| What if the auditor is wrong? | It happened (V-05, and `low_performance` in System 2). Auditors have unit tests, and vetoed labels stay visible as "needs review". |
| Is 100% precision real? | On this synthetic company with 6 planted events, 3 repeats. Single unaudited drafts averaged 61%. The thresholds were tuned on the same data, and we found two wrong sentences that passed the audit. |
| Is it ethical? | Signals for a human conversation, never a verdict. Names, gender and age are hidden from the model. Access control and employee consent are not built and are required before real use. |
| What about latency? | It misses our target: 156 s average per department against 120 s (System 1: about 95 s). Three drafts and a judge cost more than one call; the number of drafts is configurable. |

## 錄影前檢查

- [ ] `python -m unittest discover -s tests` 全部通過
- [x] 真實模型實測完成（2026-12-02），數字已填進報告和驗證日誌；之後若改程式要重跑
- [ ] 清掉或保留 `data/verification_log.csv`（Log 分頁會直接顯示它；System 2 每次分析會新增多筆）
- [ ] 畫面上沒有露出 API 金鑰

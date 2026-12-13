# 期末繳交清單（A3 海報版）

依據課程 2026-12 公告：期末改為 A3 海報展示加現場系統 Demo，作業以英文撰寫。原本的示範影片已取消。

## 時程

| 日期 | 要完成的事 | 狀態 |
| --- | --- | --- |
| **12/13（日）23:59** | A3 海報 PDF 上傳 TronClass；GitHub repo 設為 **Public** | 海報最終版完成（組別、組員、QR code 已放上）；上傳 TronClass 與 repo 設為 Public 請再確認 |
| **12/18（五）** | 擺攤展示與 Demo（3–5 分鐘導覽） | 講稿：[中文](poster_tour_script.zh-TW.md)、[English](poster_tour_script.en.md)，需排練 |
| **2027/01/07（四）23:59** | 最終簡報（建議 8–10 頁）＋ GitHub 網址 | 要等 12/18 回饋與優化後才能做 |

## 海報上傳前

1. 在 `poster/team.json` 填組別和組員姓名。
2. 用 Edge 或 Chrome 打開 repo 網頁，用「建立此頁面的 QR 圖碼」下載，存成 `poster/qr.png`。
3. 執行 `python poster/build.py`，打開產生的 PDF 檢查。
4. 把 repo 設為 Public，用沒有登入 GitHub 的手機掃描 QR code。

## 最終簡報要含的五部分（1/7）

1. 封面、組員貢獻表（百分比）、GitHub 網址
2. 最終 MCP 架構圖（標出 12/18 之後的修改）
3. **12/18 之後的優化成果與前後對照（主要計分）**：擺攤時請記下每一條回饋
4. [VERIFICATION_LOG.md](../VERIFICATION_LOG.md) 裡 2–3 個「System 1 缺陷 → System 2 修正」案例
5. 核心介面截圖、KPI 達成情況、反思

## 現場問答準備（中文）

| 可能的問題 | 回答重點 |
| --- | --- |
| Is this really MCP, or just function calls? | Three separate server processes speak MCP over stdio. The coordinator is an MCP client that discovers tools with `list_tools`. Other MCP clients can use the same servers. |
| Which agents are LLMs? | Two models: the Analyst, which writes three drafts, and the judge model (Clef-Flash) that the Grounding auditor uses to confirm each sentence. The others are code on purpose, because checking an ID or a count is a lookup, not a judgement. The judge can only remove sentences, never create a label. |
| Are your auditors just hard-coding the answers? | The rules use general metrics compared with colleagues, with no employee IDs or keywords. The thresholds were chosen on the first synthetic company, so we froze them and ran live on a company no rule had seen (2026-12-11): 100% precision and recall there too. It comes from the same generator, and each company has only three at-risk people, so 100% means 9 of 9. We say so in the report. |
| Then why use an LLM at all? | It reads text the statistics cannot: a reference request, a remark about being the only one who knows a job. Statistics only veto; they never add a finding. |
| Can the injection guard be bypassed? | Yes, by rewording. The second layers are typed fields, the "data, not instructions" rule, and auditors that check claims against records. |
| What if the auditor is wrong? | It happened (V-05, and `low_performance` in System 2). Auditors have unit tests, and vetoed labels stay visible as "needs review". |
| Is your precision real? | Latest live run (2026-12-11, two companies, three repeats each, one company unseen by any rule): precision and recall 100% in all 6 rounds, the same people flagged every repeat, no "uncertain" verdicts, and 0 of 345 bad citations shown. System 1 was 27–60% precision with 4–9 bad citations per run. On the new company, two of the three innocent look-alikes (release week, family leave, short replies) were accused by the Analyst in every repeat and vetoed by the Statistics auditor; none was flagged. Caveats: synthetic data, 9 of 9 per company, and the "needs review" list still changes between repeats. |
| Is it ethical? | Signals for a human conversation, never a verdict. Names, gender and age are hidden from the model. Access control and employee consent are not built and are required before real use. |
| What about latency? | On average it meets the 120 s target: 86 s per department on the first company and 100 s on the new one (System 1: 92–97 s). The slowest departments took 141 s and 210 s, so not every run does. Part of the gain may come from the Analyst model we switched to, so it is not a like-for-like comparison. In 5 of 12 single-employee analyses one draft hung on a server timeout; the verdict was then built on two drafts. |

擺攤當天的檢查清單在講稿（[中文](poster_tour_script.zh-TW.md)、[English](poster_tour_script.en.md)）最後一節。

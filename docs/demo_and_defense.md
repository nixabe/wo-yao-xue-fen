# 期末繳交清單（A3 海報版）

依據課程 2026-12 公告：期末改為 A3 海報展示加現場系統 Demo，作業以英文撰寫。原本的示範影片已取消。

## 時程

| 日期 | 要完成的事 | 狀態 |
| --- | --- | --- |
| **12/13（日）23:59** | A3 海報 PDF 上傳 TronClass；GitHub repo 設為 **Public** | 海報草稿完成；缺組別、組員、QR code；repo 尚未公開 |
| **12/18（五）** | 擺攤展示與 Demo（3–5 分鐘導覽） | 講稿：[pitch_script.md](pitch_script.md)，需排練 |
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
| Which agents are LLMs? | Two: the Analyst and the cause judge. The others are code on purpose, because checking an ID or a count is a lookup, not a judgement. |
| Are your auditors just hard-coding the answers? | The rules use general metrics compared with colleagues, with no employee IDs or keywords. But the thresholds were chosen on this synthetic data, so the 100% replay precision is optimistic. We say so in the report. |
| Then why use an LLM at all? | It reads text the statistics cannot: a reference request, a remark about being the only one who knows a job. Statistics only veto; they never add a finding. |
| Can the injection guard be bypassed? | Yes, by rewording. The second layers are typed fields, the "data, not instructions" rule, and auditors that check claims against records. |
| What if the auditor is wrong? | It happened (V-05, and `low_performance` in System 2). Auditors have unit tests, and vetoed labels stay visible as "needs review". |
| Is your precision real? | The first run was 100% on the company the rules were tuned on. Latest runs (2026-12-05, two companies): precision 75–100%, recall 33–100%. On the unseen company a release-week employee was flagged in 2 of 3 rounds. Single unaudited drafts there averaged 53%. Synthetic data only. |
| Is it ethical? | Signals for a human conversation, never a verdict. Names, gender and age are hidden from the model. Access control and employee consent are not built and are required before real use. |
| What about latency? | It misses our target: 152 s average per department against 120 s (System 1: about 95 s). Three drafts and a judge cost more than one call; the number of drafts is configurable. |

擺攤當天的檢查清單在 [pitch_script.md](pitch_script.md) 最後一節。

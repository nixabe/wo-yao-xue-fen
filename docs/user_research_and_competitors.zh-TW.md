# 使用者訪談計畫與競品比較

回應期末 demo 講評：第二位講師問「做題目前有沒有訪談或問卷」，第一位講師提醒「市場上已有類似產品，要去取經」。本文件分成兩部分：可以直接拿去用的訪談與問卷，以及四個競品的比較（2026-12-19 查詢，來源附在文末）。

---

## 一、使用者訪談計畫

### 要訪談誰

| 對象 | 人數 | 為什麼 |
| --- | --- | --- |
| HR 夥伴或人資主管 | 2 位 | 系統的主要使用者：決定要不要用、怎麼用 |
| 帶 5 人以上團隊的主管 | 2 位 | 實際去談話、調整工作量的人 |
| 一般員工（最好有軟體業） | 3 位 | 被分析的人：他們不信任，系統就不能用 |

找不到真的 HR 時，實習公司、家人朋友的公司、學校的人事室都可以。每人 20–30 分鐘，先說明用途並取得同意，筆記不記名。

### HR 與主管的訪談題目

1. **現況**：上一次有人離職，你們是什麼時候、怎麼發現的？事前有沒有跡象？
2. **現在的做法**：目前用什麼方式掌握員工狀態（一對一、問卷、離職面談）？每月花多少時間？
3. **痛點**：最常「太晚才知道」的是哪一種情況：離職、過勞，還是只有一個人會的系統？
4. **證據**：如果系統說某人可能過勞，你需要看到什麼才會採取行動？（給他們看系統的卡片截圖，問：這張卡片夠不夠？少了什麼？）
5. **AI 錯了怎麼辦**：如果系統標錯人，你會怎麼處理？你希望能在系統裡做什麼？（對照我們的「不同意這個判斷？」功能）
6. **資料**：公司有哪些資料可以用（打卡、工單、Slack 或 Teams）？讀聊天紀錄在你們公司可行嗎？需要誰同意？
7. **工具**：你希望在哪裡收到這些資訊：新的網站、每週 email、Teams 或 Slack 訊息？
8. **價值**：這件事如果每月幫你省下 N 小時、早一個月發現一位關鍵員工要走，值多少錢？誰付錢？

### 員工問卷（匿名，5 分鐘）

請以 1（非常不同意）到 5（非常同意）作答：

1. 公司分析我的**出勤紀錄**來關心工作量，我可以接受。
2. 公司分析我的**工單數量**來找出只有我負責的系統，我可以接受。
3. 公司分析**公開頻道**的訊息（不含私訊）來關心團隊狀況，我可以接受。
4. 公司分析我的**私訊**，我可以接受。
5. 如果分析結果只用在關心與支持，不會用於考績、薪資、升遷，我會比較願意接受。
6. 我希望能查看系統對我產生了什麼結果、誰看過。
7. 我希望可以選擇退出分析。
8. 如果主管因為系統提醒來關心我，我會覺得被支持（而不是被監視）。

開放題：你最擔心這種系統被怎麼使用？

### 訪談結果怎麼影響設計（事先寫好判斷規則）

| 如果聽到 | 我們就 |
| --- | --- |
| 多數員工不接受分析私訊（第 4 題平均 < 3） | 預設關閉私訊，並用「不讀私訊」模式重新量測準確率 |
| HR 說每週 email 比網站好用 | 優先做每週摘要（已做：總覽頁可下載） |
| HR 需要的證據比卡片多（第 4 題） | 把缺的欄位加到卡片上 |
| 公司沒有工單系統 | 關鍵人物改用其他資料判斷（例如客戶歸屬），或在那類公司關閉這項訊號 |
| 第 8 題多數 ≤ 2 | 重新設計談話建議的措辭，並把「不要說是系統標記的」寫得更明確 |

### 記錄表

| 編號 | 角色 | 公司規模／產業 | 最重要的一句話 | 痛點 | 對資料的接受度 | 對設計的影響 |
| --- | --- | --- | --- | --- | --- | --- |
| H1 | HR | | | | | |

---

## 二、競品比較

| 產品 | 主要資料 | 預測的對象 | 會給的東西 | 廠商自述的成效 |
| --- | --- | --- | --- | --- |
| Microsoft Viva Glint | 員工問卷（標準題目）＋跨客戶的離職資料 | **群體**：離職率可能高於公司平均的團隊 | 管理者才看得到的 Attrition Risk Index 警示 | 以標準題目時，警示的 precision 至少 80%（自家交叉驗證）[1] |
| Workday Peakon Employee Voice | 持續的問卷情緒資料＋HCM 人資資料 | 不同員工族群的離職風險 | 風險預測與給主管的建議行動 | 34M 份問卷研究：敬業度下降約提前 9 個月預告離職（自家研究）[2] |
| Culture Amp Retention Insights | 敬業度問卷＋HRIS（到職、離職日期） | 哪些群體可能離職、原因 | 每日更新的儀表板；2025 年加入 Intent to Stay 指標 | 目標族群的可惜離職最多降 50%（客戶案例）[3] |
| Visier | HRIS 與周邊人資系統 | **個人**：依預測分數排序的離職風險名單 | 預建模型、員工風險排序 | 比猜測準 8 倍或 17 倍（兩份自家資料數字不同）[4] |

以上成效都是廠商自己公布的數字，我們沒有查到獨立驗證。

### 我們可以學的

- **「留任意願」題目**：Glint 和 Culture Amp 都指出「你兩年後還會在這裡嗎？」這類題目是最強的單一預測因子 [1][3]。我們完全沒有問卷資料；可以把這一題當成選用的第四種資料來源。
- **群體優先**：Glint 的警示是針對群體、只給管理者看 [1]。我們的高階主管視角也只顯示部門數字，方向一致；個人層級的結果更敏感，要有更強的治理（用途限制、查閱紀錄、員工可查詢與退出，我們已經做了）。
- **資料品質決定一切**：Visier 的說明強調預測品質取決於輸入資料 [4]，這也呼應講師說的「資料到底拿不拿得到」。

### 我們的差異

1. **不需要問卷**：四個競品都以問卷或 HRIS 為主。我們讀的是每天已經在產生的出勤、工單與對話，適合**沒有做敬業度調查的小公司**。代價是隱私更敏感，所以治理是產品的一部分，不是附加功能。
2. **每句話都附可查的證據**：競品給的是分數或排序；我們給的是通過查核的句子與原始紀錄，HR 可以自己判斷。準確率對照見 [docs/baseline_comparison.json](baseline_comparison.json)：只用門檻規則在新公司是 60%，加上查核後的 AI 是 100%（合成資料、樣本小）。
3. **人可以不同意，而且會被記錄**：HR 的不同意會變成測試案例和每種訊號的準確度紀錄。
4. **成本透明**：每次分析顯示 token 與換算金額，並和人工閱讀時間比較。

### 定位（垂直市場）

**30–200 人、沒有專職 people analytics 的軟體團隊**，聚焦在兩件大公司工具較少處理的事：**關鍵人物風險**（只有一個人會的系統）和**持續過勞**。這是我們合成資料模擬的情境，也是訪談時應該優先找的對象。

---

### 來源

1. Microsoft Learn：[Alerts report: attrition risk](https://learn.microsoft.com/en-us/viva/glint/reports/alerts-report-attrition-risk)；Microsoft Tech Community：[Research drop: understanding voluntary turnover through employee sentiment](https://techcommunity.microsoft.com/blog/microsoftvivablog/research-drop-understanding-voluntary-turnover-through-employee-sentiment/4366600)
2. Workday：[Employee retention (Peakon Employee Voice)](https://www.workday.com/en-us/products/employee-voice/employee-retention.html)；[The 9 Month Warning eBook](https://forms.workday.com/content/dam/web/uk/documents/ebooks/workday-peakon-employee-voice-nine-month-warning-ebook-en-GB.pdf)
3. Culture Amp：[Retention Insights（help center）](https://support.cultureamp.com/en/articles/7916907-retention-insights)；[Employee retention data insights](https://www.cultureamp.com/platform/features/employee-retention-data-insights)；[Intent to Stay metric](https://updates.cultureamp.com/132936-predict-retention-risks-with-the-new-intent-to-stay-metric-in-people-analytics)
4. Visier：[Retention solution](https://www.visier.com/solutions/retention/)；[Predictive models（developer docs）](https://docs.visier.com/developer/Visier%20People%20Metrics/predictions/predictive%20models.htm)；[News release: up to 8x more accurate](https://www.visier.com/company/news/visiers-predictive-analytics-technology-found-to-be-up-to-8x-more-accurate-at-identifying-resignation-risk-employees/)

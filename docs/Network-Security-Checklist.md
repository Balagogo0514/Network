# 網路安全檢查：原則、檢查清單與 CWE Top 25

> 資料日期：2026-12-19  
> 資料來源：CWE 的定義與 2026 CWE Top 25 取自 cwe.mitre.org；OWASP Top 10:2025 取自 owasp.org 與 top10.owasp.org。其餘原則與檢查清單是一般性的整理，**沒有對照某份標準逐條查證**。  
> 讀法：**【官方】** 取自上述官方頁面（短引文，英文原文）；**【整理】** 是我的歸納；**【推論】** 是我的類推；**【建議】** 是我的建議，沒有實測；**【未驗證】** 是我憑一般理解寫的，沒有查證。  
> ⚠️ 本文是整理，不是合規文件；正式稽核請以 CIS Benchmarks、OWASP、你所屬產業的規範或主管機關的要求為準。**掃描與測試只對自己有權管理的系統進行，滲透測試必須事先取得書面授權。**

## 先看結論

- **原則**：最小權限、縱深防禦、預設拒絕、縮小攻擊面、零信任（第 1 節）。
- **檢查依頻率安排**：每天看日誌與備份，每月看更新與帳號，每季做弱點掃描與還原演練，每年做滲透測試與應變演練，每次上線前過一道關卡（第 2、3 節）。
- **CWE 是弱點的「類型」**，CVE 是具體產品的「漏洞實例」；2026 CWE Top 25 第一次把漏洞實際被利用的指標納入評分（第 4 節）。
- **2026 Top 25 前五名**：CWE-79（XSS）、CWE-78（作業系統指令注入）、CWE-89（SQL 注入）、CWE-306（關鍵功能缺少身分驗證）、CWE-284（存取控制不當）（第 4 節）。
- **OWASP Top 10 最新版是 2025 版**：A01 存取控制失效仍是第 1，A03 軟體供應鏈失效與 A10 例外狀況處理不當是新的焦點；第 5 節並把它與 2026 CWE Top 25 交叉比對。
- **網頁伺服器與嵌入式設備**：特別注意指令注入、缺少驗證、預設帳號與管理介面暴露（第 6 節）。

---

## 1. 核心原則

【整理】下面五項是資安領域常見的基本原則，本文沒有對應到某份官方標準的條文。

| 原則 | 意思 | 例子 |
|---|---|---|
| **最小權限** | 帳號、服務、程式只給完成工作所需的最少權限 | 網頁伺服器不用 root 身分處理請求 |
| **縱深防禦** | 不依賴單一防線，網路、主機、應用、資料各層都要有保護 | 防火牆之外，應用程式仍要驗證輸入 |
| **預設拒絕** | 先全部擋掉，再只開放需要的 | 防火牆規則最後一條是拒絕全部 |
| **縮小攻擊面** | 關掉不用的服務、埠、模組與帳號 | 編譯時移除用不到的模組 |
| **零信任** | 不因為「在內網」就信任，每次存取都要驗證身分與權限 | 內網的管理介面也要登入與授權 |

---

## 2. 各層要注意的規則

【整理】【未驗證】以下是一般性的做法，沒有逐條查證。

### 2.1 身分與存取

- 強密碼加上多因素驗證，管理員帳號一定要開。
- 不共用帳號；不把密碼或金鑰寫在程式碼、設定檔或韌體裡（對應 CWE-798，不在 2026 Top 25 中）。
- 定期移除離職人員與閒置帳號。

### 2.2 網路

- 用防火牆與網段隔離，例如管理網段、伺服器、一般使用者分開。
- SSH、網頁後台等管理介面不直接暴露在網際網路，改用 VPN 或跳板機。
- 只開必要的埠，監控異常流量。

### 2.3 傳輸與資料

- 傳輸一律加密，停用過時的協定與加密套件。
- 敏感資料在儲存時也要加密。
- 定期備份並實際演練還原；備份與正式環境隔離，以防勒索軟體。

### 2.4 系統與軟體

- 及時安裝安全更新，包含韌體。
- 移除預設帳號與預設密碼，嵌入式設備尤其常見這個問題。
- 應用程式驗證所有輸入，對照第 4 節的 CWE Top 25 避免常見弱點。

### 2.5 監控、應變與人

- 集中保存日誌，設定異常告警。
- 事先擬好事件應變流程：誰負責、怎麼隔離、怎麼通報。
- 社交工程與釣魚郵件是常見的入侵途徑，需要教育訓練；轉帳、變更權限等重要操作要有第二人確認。

---

## 3. 檢查清單（依頻率）

![網路安全檢查依頻率分成五組（建議）：每天或持續看日誌與告警、監控對外流量、確認備份成功；每週到每月安裝安全更新、檢查帳號與多因素驗證、掃描自己主機開放的埠、檢查憑證到期；每季到半年做弱點掃描、對照設定基準、檢查權限與防火牆規則、實際做還原演練；每年或重大變更後做滲透測試（必須事先取得書面授權並約定範圍）、事件應變演練、風險評估、教育訓練與釣魚演練；上線前是一道關卡，做程式碼審查與相依套件漏洞檢查、對照 CWE Top 25、移除預設帳號與除錯介面、確認加密與錯誤訊息；頻率是常見建議，不是標準要求](figures/netsec-check-cadence.svg)

【建議】下面的頻率是常見的建議，**不是某份標準的要求**；請依系統的風險與規模調整。

### 3.1 每天或持續

- [ ] 日誌與告警：有沒有異常登入、大量失敗登入、非上班時間的管理操作
- [ ] 流量：有沒有不尋常的對外連線或流量暴增
- [ ] 備份：備份工作是否成功完成

### 3.2 每週到每月

- [ ] 安全更新：作業系統、套件、韌體有沒有未安裝的安全更新
- [ ] 帳號：有沒有閒置、離職人員或來路不明的帳號；管理員是否都開了多因素驗證
- [ ] 開放的埠與服務：掃描**自己的**主機，確認只開了該開的埠
- [ ] 憑證：TLS 憑證是否快過期

### 3.3 每季到每半年

- [ ] 弱點掃描：掃描內外網
- [ ] 設定檢查：對照 CIS Benchmarks 等基準檢查系統與服務設定
- [ ] 權限：每個人的權限是否仍符合最小權限
- [ ] 防火牆規則：清掉過時或過寬的規則（例如來源與目的都是任意）
- [ ] 還原演練：實際從備份還原一次

### 3.4 每年或重大變更後

- [ ] 滲透測試：**必須事先取得書面授權並約定範圍**，未經授權的測試可能違法
- [ ] 事件應變演練：例如模擬勒索軟體或資料外洩
- [ ] 風險評估：盤點資產、威脅與影響，決定優先順序
- [ ] 教育訓練與釣魚演練

### 3.5 上線前（新系統或新版本）

- [ ] 程式碼安全審查，並對照第 4 節的 CWE Top 25
- [ ] 相依套件有沒有已知漏洞
- [ ] 移除預設帳號、預設密碼、測試資料與除錯介面
- [ ] 傳輸加密、輸入驗證、錯誤訊息不洩漏內部資訊

### 3.6 執行方式

- 【建議】先建立**資產清單**：有哪些主機、服務與資料，才知道要檢查什麼。
- 【建議】每次檢查都留紀錄：發現的問題、負責人、處理期限，下次追蹤。

---

## 4. CWE：常見弱點列舉

### 4.1 CWE 是什麼

【官方】cwe.mitre.org 的 About 頁：

> Common Weakness Enumeration (CWE™) is a community-developed list of common software and hardware weaknesses.

- 【官方】weakness 的定義：「a condition in a software, firmware, hardware, or service component that, under certain circumstances, could contribute to the introduction of vulnerabilities.」
- 【官方】CWE 清單「is updated three to four times per year」。
- 【官方】CWE 內容有對應到其他資源的外部對照，包括每年的 CWE Top 25 與 OWASP Top Ten。

### 4.2 和 CVE、CVSS 的差別

【未驗證】這部分是一般理解，本次沒有查 CVE 與 CVSS 的官方網站。

| | CWE | CVE | CVSS |
|---|---|---|---|
| 描述對象 | 弱點的**類型**（原因） | 某個產品的**具體漏洞**（實例） | 具體漏洞的**嚴重度分數** |
| 例子 | CWE-89：SQL 注入 | 某版本某軟體的 SQL 注入漏洞 | 0 到 10 分 |
| 用途 | 寫程式與審查時知道要避免什麼 | 追蹤與修補具體漏洞 | 排定修補的優先順序 |

### 4.3 2026 CWE Top 25

【官方】2026 CWE Top 25 是「the first to incorporate exploit-related metrics into its scoring formula alongside measures of prevalence and severity」。下表的名次、ID 與英文名稱照官方頁面；**中文簡述是我的整理**。官方表格另有分數、CVE 數量、KEV 數量、平均 CVSS 與 EPSS 等欄，本文不轉載，請看官方頁面。

| 名次 | ID | 官方名稱 | 中文簡述（整理） |
|---|---|---|---|
| 1 | CWE-79 | Improper Neutralization of Input During Web Page Generation | 跨站腳本（XSS） |
| 2 | CWE-78 | Improper Neutralization of Special Elements used in an OS Command | 作業系統指令注入 |
| 3 | CWE-89 | Improper Neutralization of Special Elements used in an SQL Command | SQL 注入 |
| 4 | CWE-306 | Missing Authentication for Critical Functionality | 關鍵功能缺少身分驗證 |
| 5 | CWE-284 | Improper Access Control | 存取控制不當 |
| 6 | CWE-94 | Improper Control of Generation of Code | 程式碼注入 |
| 7 | CWE-22 | Improper Limitation of a Pathname to a Restricted Directory | 路徑穿越 |
| 8 | CWE-502 | Deserialization of Untrusted Data | 反序列化不受信任的資料 |
| 9 | CWE-416 | Use After Free | 釋放後使用 |
| 10 | CWE-862 | Missing Authorization | 缺少授權檢查 |
| 11 | CWE-20 | Improper Input Validation | 輸入驗證不當 |
| 12 | CWE-787 | Out-of-bounds Write | 越界寫入 |
| 13 | CWE-918 | Server-Side Request Forgery | 伺服器端請求偽造（SSRF） |
| 14 | CWE-287 | Improper Authentication | 身分驗證不當 |
| 15 | CWE-434 | Unrestricted Upload of File with Dangerous Type | 未限制上傳危險類型的檔案 |
| 16 | CWE-122 | Heap-based Buffer Overflow | 堆積緩衝區溢位 |
| 17 | CWE-288 | Authentication Bypass Using an Alternate Path or Channel | 透過替代路徑或管道繞過驗證 |
| 18 | CWE-269 | Improper Privilege Management | 權限管理不當 |
| 19 | CWE-121 | Stack-based Buffer Overflow | 堆疊緩衝區溢位 |
| 20 | CWE-125 | Out-of-bounds Read | 越界讀取 |
| 21 | CWE-200 | Exposure of Sensitive Information to an Unauthorized Actor | 敏感資訊洩漏給未授權者 |
| 22 | CWE-863 | Incorrect Authorization | 授權判斷錯誤 |
| 23 | CWE-693 | Protection Mechanism Failure | 保護機制失效 |
| 24 | CWE-77 | Improper Neutralization of Special Elements used in a Command | 指令注入（一般） |
| 25 | CWE-98 | Improper Control of Filename for Include/Require Statement in PHP Program | PHP 檔案引入控制不當 |

### 4.4 依類型分組（整理）

【整理】把 25 項依性質分組，方便做檢查；分組是我的歸納，不是官方分類。

| 類型 | 項目 | 檢查重點（建議） |
|---|---|---|
| **注入** | CWE-79、78、89、94、77、98、20 | 所有外部輸入都要驗證；SQL 用參數化查詢；不要把輸入拼進系統指令或程式碼；輸出到網頁前要編碼 |
| **身分驗證與授權** | CWE-306、284、862、287、288、269、863 | 每個關鍵功能都要驗證身分並檢查權限；沒有繞過驗證的替代路徑 |
| **記憶體安全** | CWE-416、787、122、121、125 | C 與 C++ 程式的邊界檢查與記憶體管理；用靜態分析與模糊測試找問題 |
| **檔案與路徑** | CWE-22、434 | 限制可存取的目錄；檢查上傳檔案的類型與存放位置 |
| **其他** | CWE-502、918、200、693 | 不反序列化不受信任的資料；限制伺服器對外發出的請求；錯誤訊息不洩漏內部資訊；保護機制要真的生效 |

---

## 5. OWASP Top 10

- 【官方】owasp.org 的專案頁：「The most current released version is the OWASP Top 10 2025.」前一版是 2021 版。
- 【官方】OWASP Top 10 是「a standard awareness document for developers and web application security」，代表對網頁應用最關鍵安全風險的「broad consensus」。

### 5.1 OWASP Top 10:2025 的 10 個項目

【官方】項目編號與英文名稱取自 `top10.owasp.org/2025/`；「排名變化」欄取自各項目頁面的 Background 段落；**中文名稱是我的整理**。「對應的 2026 CWE Top 25」欄是我把各項目頁面「List of Mapped CWEs」裡的編號，和第 4.3 節的清單交叉比對的結果（【整理】）。

| 項目 | 官方名稱 | 中文（整理） | 排名變化（官方 Background） | 對應的 2026 CWE Top 25 |
|---|---|---|---|---|
| A01 | Broken Access Control | 存取控制失效 | 維持第 1；受測應用 100% 都有某種存取控制問題 | CWE-22、200、284、862、863、918 |
| A02 | Security Misconfiguration | 安全設定錯誤 | 從前一版第 5 名上升 | 無 |
| A03 | Software Supply Chain Failures | 軟體供應鏈失效 | 社群調查中有 50% 受訪者排第 1；源自 2013 版的「Using Components with Known Vulnerabilities」 | 無 |
| A04 | Cryptographic Failures | 加密機制失效 | 下降兩名到第 4 | 無 |
| A05 | Injection | 注入 | 從第 3 下降到第 5 | CWE-20、77、78、79、89、94、98 |
| A06 | Insecure Design | 不安全的設計 | 從第 4 下降到第 6 | CWE-269、434、693 |
| A07 | Authentication Failures | 身分驗證失效 | 維持第 7，名稱略改 | CWE-287、288、306 |
| A08 | Software or Data Integrity Failures | 軟體或資料完整性失效 | 維持第 8，名稱略改（原為「Software and Data Integrity Failures」） | CWE-502 |
| A09 | Security Logging and Alerting Failures | 安全日誌與告警失效 | 維持第 9，名稱改為強調「告警」 | 無 |
| A10 | Mishandling of Exceptional Conditions | 例外狀況處理不當 | 2025 年新增的類別，含 24 個 CWE，著重錯誤處理、邏輯錯誤等 | 無 |

### 5.2 怎麼讀這兩份清單

- 【整理】CWE Top 25 是**弱點類型**的排名，涵蓋所有軟體與硬體；OWASP Top 10 是**網頁應用風險類別**，一個類別包含很多 CWE。
- 【整理】交叉比對的結果：2026 CWE Top 25 中的記憶體安全類（CWE-416、787、122、121、125）沒有出現在 OWASP Top 10:2025 任一項目的對應清單，因為 OWASP 聚焦網頁應用；嵌入式與 C／C++ 程式要另外注意這幾項。
- 【整理】OWASP 有幾個類別（A02 設定錯誤、A03 供應鏈、A09 日誌與告警）沒有對應到 2026 CWE Top 25，但正好是第 3 節檢查清單裡的設定檢查、相依套件檢查與日誌告警。
- 【建議】網頁應用以 OWASP Top 10 為主要檢查架構，程式碼層級再對照 CWE Top 25。

---

## 6. 套用到網頁伺服器與嵌入式設備

【推論】【建議】下面是把前幾節套用到 [Nginx 架構總覽](Nginx-Arch.md) 談到的情境，沒有實測。

- **管理介面**：嵌入式設備的網頁設定頁常用 CGI 寫（見 Nginx-Arch.md 第 8 節），要特別注意 CWE-78（作業系統指令注入）與 CWE-306（關鍵功能缺少身分驗證），這兩項在 2026 Top 25 分別是第 2 與第 4 名。
- **預設帳號**：出貨時的預設帳號與密碼要強制變更。
- **縮小攻擊面**：nginx 可在編譯時用 `--without-http_*_module` 移除不需要的模組（見 Nginx-Arch.md 第 8 節）。
- **反向代理**：讓後端只能經由反向代理存取，不直接暴露（見 Nginx-Arch.md 第 6 節）。
- 【未驗證】nginx 常見的安全設定，例如隱藏版本號、限制請求大小與速率、TLS 設定，本文沒有查證官方文件，Nginx-Arch.md 也沒有涵蓋。

---

## 7. 驗證說明與限制

- **只有第 4.1、4.3 節與第 5 節的部分內容來自官方頁面**（2026-12-19 讀取）：CWE 的定義、更新頻率、2026 Top 25 的名次與名稱，以及 OWASP Top 10:2025 的版本、10 個項目、排名變化與各項目對應的 CWE 清單。
- **第 5.1 節的對照欄是我的交叉比對**：只比對各項目頁面「List of Mapped CWEs」與 2026 CWE Top 25，沒有讀各項目的完整說明（Description、How to prevent 等）。
- **第 1 到 3 節、第 4.2、4.4 節與第 6 節是一般性的整理與建議**，沒有對照 CIS Benchmarks、NIST 或其他標準逐條查證。
- **檢查頻率是常見建議**，不是任何標準的要求。
- **沒有讀到的**：OWASP Top 10:2025 各項目的完整說明與防範建議、CVE 與 CVSS 的官方說明、2026 Top 25 的評分方法細節（只讀了總覽頁與清單）。
- **時效**：CWE Top 25 每年更新，CWE 清單每年更新三到四次，請以最新版為準。

---

## 8. 參考

**【官方】cwe.mitre.org（2026-12-19 讀取）**

- About CWE：`https://cwe.mitre.org/about/index.html`
- CWE Top 25 總覽：`https://cwe.mitre.org/top25/index.html`
- 2026 CWE Top 25 清單：`https://cwe.mitre.org/top25/archive/2026/2026_cwe_top25.html`

**【官方】owasp.org（2026-12-19 讀取）**

- OWASP Top 10 專案頁：`https://owasp.org/www-project-top-ten/`
- OWASP Top 10:2025 清單：`https://top10.owasp.org/2025/`
- 各項目頁面：`https://top10.owasp.org/2025/A01_2025-Broken_Access_Control/` 到 `https://top10.owasp.org/2025/A10_2025-Mishandling_of_Exceptional_Conditions/`（只讀 Background 段落與 List of Mapped CWEs）

**本筆記庫**

- [Nginx 架構總覽](Nginx-Arch.md)

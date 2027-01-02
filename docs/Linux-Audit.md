# Linux Audit 與 SELinux：監控、即時反應與阻擋

> 資料日期：2026-12-27  
> 資料來源：CIS 基準（經 Tenable 網站）、auditd 的 man page、linux-audit 郵件論壇、Red Hat 文件、kernel.org 與 AppArmor 專案，取自網路搜尋的摘要，**沒有逐一開啟原文核對**；第 3.1 與 4.3 節讀過 auditctl 與 auditd.conf 3.1.2 版的手冊。  
> 讀法：**【查證】** 有上述來源支持；**【整理】** 是我的歸納；**【建議】** 是我的建議；**【實測】** 是實際執行的結果；**【未驗證】** 是我憑一般理解寫的，沒有查證。  
> ⚠️ 本文是通用筆記，範例路徑都是假設的。除了第 3.1 節，規則**沒有實測**，請先在測試機上驗證。

## 先看結論

- **Audit 只記錄，不阻擋**。它的價值是及早發現，以及事後查得出來。
- **日誌一定要即時送到外部主機**：攻擊者取得 root 之後，可以刪改本機的一切紀錄（第 1 節）。
- **規則要少而準**：監控不該變動的檔案，以及不該執行程式的目錄（第 3 節）。
- **白名單優先用「照樣記錄，只是不告警」**：從規則排除就查不到，而且白名單程式被掉包也不會有紀錄（第 3.1 節）。
- **即時反應先告警、再保存現場**，不要自動刪檔或重開機（第 4 節）。
- **callback 本身可能成為漏洞**：它以 root 執行，處理的卻是攻擊者能控制的檔名與參數（第 4.2 節）。
- **失敗時要偏向告警**：白名單讀不到就當成不符合，log 失敗仍要執行 callback（第 4.3 節）。
- **沒有實測過就不算有效**（第 5 節）。
- **要阻擋，靠 SELinux／AppArmor 加簽章驗證**：前者限制權限，後者辨認檔案是不是自己發行的，兩者不能互相取代（第 6 節）。

## Audit 偵測與防禦建議流程

【建議】以修改登入金鑰為例，SELinux 在 Enforcing 模式下會阻擋政策禁止的寫入。即使政策允許寫入，符合 Audit 規則的操作仍會留下紀錄，供管理者核對是否為授權變更。

![Audit 偵測與防禦流程：dispatcher 先判斷白名單，符合就記一筆並放行；不符合就寫入 log 並外送，再由 callback 判斷是否可疑，接著告警、保存現場、隔離與復原驗證](figures/linux-audit-response.svg)

[開啟完整流程圖（SVG）](figures/linux-audit-response.svg)

dispatcher 收到事件後，依序做三件事：

1. **判斷白名單**：符合就放行，但**仍記一筆簡短紀錄並外送**，不觸發 callback。
2. **寫入 log**：不符合白名單的事件，寫入完整紀錄並轉送外部主機。
3. **執行 callback**：判斷事件是否可疑，可疑就告警。

<details>
<summary>查看 Mermaid 原始碼</summary>

```text
flowchart TD
    A["程式嘗試存取檔案"] --> B["SELinux 依政策檢查權限"]
    B -->|Enforcing 且政策拒絕| C["阻擋存取"]
    C -->|有 AVC 拒絕紀錄| D["auditd 接收事件"]
    A -->|符合 Audit 規則| D
    D --> S{"dispatcher 判斷符合白名單？"}
    S -->|是| T["放行：記一筆並外送，不觸發 callback"]
    S -->|否| E["寫入 log 並轉送外部主機"]
    E --> F{"Callback 判斷事件可疑？"}
    F -->|否| G["持續監控"]
    F -->|是| H["向外部主機發送告警"]
    W["外部主機發現心跳中斷或事件遺失"] --> I["通知管理者"]
    H --> I
    I --> J["保存行程、網路連線、檔案副本與雜湊"]
    J --> K{"威脅可信度高且已核准自動隔離？"}
    K -->|是| L["依預案隔離受影響的設備或服務"]
    K -->|否| M["人工核對變更紀錄與現場證據"]
    M -->|確認入侵| L
    M -->|確認誤報| N["調整告警條件或白名單"]
    M -->|監控故障| O["修復日誌或心跳傳送機制"]
    L --> P["調查影響範圍、修補漏洞並還原系統"]
    P --> Q["驗證防禦措施與外部告警"]
    N --> Q
    O --> Q
    Q -->|通過| G
    Q -->|未通過| R["排查原因並修正"]
    R --> Q

    classDef prevent fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef alert fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    classDef recover fill:#dcfce7,stroke:#16a34a,color:#14532d
    class B,C prevent
    class H,I,L alert
    class G,P,Q recover
```

</details>

**先告警，再保存證據，最後才決定是否隔離。** 不要讓 callback 自動刪檔或重開機。若設備停止回報，由外部主機主動告警，避免依賴已失效的本機服務。

| 階段 | 確認事項 |
|---|---|
| 事前防禦 | 在測試機確認 SELinux 能阻擋未授權操作，且正常升級仍可完成（第 6 節）。 |
| 偵測與告警 | 觸發監控規則，確認外部主機收到日誌與告警（第 1、3 節）。 |
| 保存與處置 | 記下父行程與網路連線，保留可疑檔案副本及雜湊，再評估隔離範圍（第 4 節）。 |
| 復原驗證 | 重測原始事件與心跳中斷，檢查 `auditctl -s` 的 `lost` 是否增加（第 5 節）。 |

---

## 1. 事件怎麼送出去

![Linux Audit 事件的五站路徑與攻擊者能切斷的位置：程式動作、kernel、auditd、callback 都在本機，有 root 的攻擊者都能干擾；只有外部主機不受本機 root 控制，由它負責發現設備不再回報](figures/linux-audit-flow.svg)

【整理】前四站都在本機。攻擊者一旦有 root，任何一站都能干擾，所以**真正可靠的只有外部主機**：它保存日誌，也負責發現「某台設備不再回報」。

---

## 2. 能抓到什麼，抓不到什麼

【整理】

| 情況 | 抓得到嗎 | 說明 |
|---|---|---|
| 關鍵檔案被改寫、新增 | 可以 | 監控檔案或目錄 |
| 從可寫目錄執行程式 | 可以 | 監控 `execve` |
| 防火牆規則被修改 | 可以 | kernel 會產生 `NETFILTER_CFG` 紀錄，**不需要另設規則**【查證】 |
| 從哪個漏洞打進來 | 通常不行 | 只看得到後果，例如網頁程式突然執行 shell；要搭配應用程式日誌 |
| 開啟之前發生的事 | 不行 | 已被入侵的設備，現在才開啟也查不到當初的經過 |

- 【查證】nftables 的變更紀錄是 2020 年才提出的 kernel 修補；更早的 kernel 只有 iptables 介面會產生紀錄。
- 【查證】`NETFILTER_CFG` 太多時，要用 exclude 過濾規則來減少。

### 常見的失效原因

| 原因 | 對策 |
|---|---|
| 日誌只存在本機 | 即時送到外部主機 |
| 規則被關掉或修改 | 最後一條加 `-e 2`，之後要重開機才能修改【查證】 |
| auditd 啟動太晚 | 排在其他服務之前啟動，並加開機參數 `audit=1`【未驗證】 |
| 記太多，沒人看 | 只監控關鍵項目，並設定告警 |
| kernel 不支援 | 部分架構與較舊的 kernel 沒有完整支援 syscall 規則；**規則載入成功不代表會產生紀錄**，要實測【整理】 |

> `-e 2` 擋不住攻擊者停掉 auditd，或改掉開機設定後重開機。所以**日誌中斷本身也要告警**。【整理】

---

## 3. 規則範例

【未驗證】路徑請換成自己系統的位置：

```
## 平常不該變動的工具與啟動設定
-w /usr/local/sbin -p wa -k sys_tool
-w /etc/init.d -p wa -k boot_script

## 開機時會載入的 plugin 目錄
-w /opt/app/plugins -p wa -k app_plugin

## 帳號與登入金鑰
-w /etc/passwd -p wa -k account
-w /etc/shadow -p wa -k account
-w /root/.ssh -p wa -k ssh_key

## 從可寫目錄執行程式
-a always,exit -F arch=b64 -S execve -F dir=/var -k exec_from_var
-a always,exit -F arch=b32 -S execve -F dir=/var -k exec_from_var

## 鎖定，必須是最後一條
-e 2
```

【建議】選擇監控目標的方法：

- **「平常不該變動」的才監控寫入**。經常變動的目錄雜訊太多，要縮小到特定檔案。
- **正常升級也會觸發**，要能分辨，例如比對升級的時間與執行升級的程式。
- 被監控的目錄要先存在。
- 同時有 32 與 64 位元程式時，兩種 `arch` 都要設。

### 3.1 白名單：減少正常操作的告警

Audit 不會阻擋，所以這裡的「放行」是指**不告警或不記錄**，不是允許執行。

| 做法 | 效果 | 適合 |
|---|---|---|
| **A. 告警白名單**（建議預設） | dispatcher 先判斷白名單；符合的**只記一筆簡短紀錄並外送**，不觸發 callback | 升級、設定變更 |
| **B. 規則白名單** | 完全不產生紀錄，**事後也查不到** | 只用在確定無害、量大到影響效能的雜訊 |

B 的寫法：限定「哪個程式、哪個目錄、什麼動作」，而且放在監控規則**之前**：

```
-a never,exit -F dir=/opt/app/plugins -F perm=wa -F exe=/usr/local/sbin/app-updater
-w /opt/app/plugins -p wa -k app_plugin
```

【查證】auditctl 手冊說明：以第一條符合的規則為準，所以 `never` 要放在前面；`exe` 必須是絕對路徑，每條規則只能用一次。

【實測】在 x86-64 的 Linux 6.18、auditctl 3.1.2 上，用暫存目錄測試上面這種寫法：

| 情況 | 有紀錄嗎 | 意義 |
|---|---|---|
| 白名單程式寫入 | 沒有 | 白名單生效 |
| 其他程式寫入同一目錄 | 有 | 沒有放行過頭 |
| `never` 放在監控規則之後 | 有 | 順序錯了，白名單無效 |
| 白名單填 script 的路徑 | 有 | 比對的是直譯器，不是 script，所以無效 |
| 白名單填 `bash` | **沒有** | ⚠️ 等於放行所有 bash script |
| 白名單程式**被換成別的程式**後寫入 | **沒有** | ⚠️ 只比對路徑，不檢查內容 |

【建議】安全原則：

- **不要放行 shell、直譯器、`busybox` 與網頁程式**，攻擊者也會用它們。
- **白名單裡的程式本身要監控寫入**，或放在唯讀、有簽章驗證的分割區。例如加上 `-w /usr/local/sbin/app-updater -p wa -k whitelist_exe`。
- **升級的告警白名單要同時符合**程式、目錄與升級時段；缺一項就照常告警。
- **帳號檔、登入金鑰與 audit 設定不放進白名單**。
- 每一項都記錄原因、負責人與到期日，定期清理。
- **放行的紀錄至少要有**時間、程式、父行程、目標檔案與符合的白名單項目，並即時外送。
- **白名單在設備上判斷，有 root 的攻擊者可以修改它**。白名單檔案要監控寫入，外部主機也要定期核對放行紀錄，例如非升級時段卻有升級程式的放行。

---

## 4. 即時反應：dispatcher 與 callback

auditd 可以把事件即時交給 plugin，由 plugin 觸發 callback。

- 【查證】新版的 plugin 設定預設放在 `/etc/audit/plugins.d`，佇列大小由 `auditd.conf` 的 `q_depth` 決定。
- 【查證】audit 的維護者提醒：需要把 `q_depth` 調得很大時，通常是 plugin 處理太慢，該先查 plugin。
- 【未驗證】audit 3.0 起，原本獨立的 audispd 併入 auditd。這次只找到間接證據；升級時請確認 plugin 仍會被啟動。

### 4.1 處理順序

【建議】以下是事件**不符合白名單**、已寫入 log 之後，callback 的處理順序：

1. **先把告警送到外部**。攻擊者可能幾秒內就停掉 callback。
2. **再保存現場**：行程資訊、父行程、網路連線、可疑檔案的副本與雜湊。
3. **最後才考慮自動處置**，而且只用在幾乎不會誤判的事件，例如暫時關閉對外的管理介面。

**不要自動刪檔或重開機**，那會毀掉追查入口的線索。

### 4.2 五個風險

【整理】

| 風險 | 說明 | 對策 |
|---|---|---|
| **callback 被注入** | 檔名與指令參數由攻擊者控制；用 `system()` 或 shell script 組成指令，就會被執行 | 用 `execv()` 類函式分開傳參數，不經過 shell |
| **自己觸發自己** | callback 寫檔或執行程式，又產生新事件 | 用規則排除 callback 的帳號或執行檔 |
| **處理太慢** | 佇列滿了就會掉事件 | 快速返回，耗時工作交給另一個程式，並限制同時數量 |
| **被雜訊淹沒** | 攻擊者大量觸發事件來掩護真正的動作 | 同類事件限流；佇列溢位也要告警 |
| **被停掉** | 有 root 就能停 | 定期送出心跳，由外部主機發現中斷 |

> 【未驗證】Audit 會把含特殊字元的檔名轉成十六進位。解碼之後就是攻擊者的原始輸入，要當成不可信的資料處理，也要注意解碼程式的緩衝區大小。

指令注入的原理與防範，見 [嵌入式 Linux 安全檢查](Embedded-Linux-Security-Checklist.md) 第 2.1 節。

### 4.3 失敗時的處理

【建議】dispatcher 自己也會出錯。原則是**任何一步失敗，都要偏向告警，不能變成安靜地放行**：

| 失敗情況 | 應該怎麼做 | 不能怎麼做 |
|---|---|---|
| 白名單讀不到、是空的或格式錯誤 | 當成「不符合」，照常記錄並執行 callback，另外告警 | 當成全部放行 |
| 白名單只有一行格式錯誤 | 忽略那一行並告警，其他項目照常使用 | 把錯誤的內容解讀成範圍更大的規則 |
| 事件欄位缺漏或無法解析 | 當成「不符合」 | 略過這個事件 |
| log 寫入失敗，例如磁碟寫滿 | **仍要執行 callback**，並告警「log 失敗」 | 因為沒寫成功就停在這一步 |
| 外送失敗 | 暫存在本機並重試，設定容量上限；callback 照常執行 | 一直等待連線，卡住後面的事件 |
| callback 逾時或當掉 | 設定逾時，結束後改送最基本的告警 | 無限等待 |
| dispatcher 當掉 | 自動重新啟動；心跳要由 dispatcher 送出，外部主機才能發現 | 只檢查 auditd 是否還在執行 |

【查證】auditd 本身的行為由 `auditd.conf` 設定（3.1.2 版手冊）：

| 設定 | 控制什麼 | 注意 |
|---|---|---|
| `overflow_action` | 送給 plugin 的佇列溢位時 | 正要分送的事件會遺失 |
| `disk_full_action`、`disk_error_action` | 日誌磁碟寫滿或寫入錯誤時 | 設為 `suspend` 會停止寫入磁碟，但 auditd 仍在執行 |
| `max_restarts` | plugin 當掉時嘗試重新啟動的次數 | 預設 10 次 |

【推論】選擇動作時要考慮攻擊者會故意觸發它：

- `overflow_action = suspend` 會**停止把事件送給 plugin**，攻擊者只要大量製造事件，就能讓告警安靜下來。
- `halt` 會關機、`single` 會進入單人模式。對外設備若這樣設定，攻擊者可以藉此癱瘓服務。
- 對外設備較適合用 `syslog` 留下警告，並由外部主機告警。**但 `syslog` 只有警告，溢位的事件仍會遺失**，所以還是要限流並加快處理。

---

## 5. 確認真的有效

看是否啟用、有沒有掉紀錄。`enabled` 是 `1` 或 `2` 代表啟用，`lost` 應接近 `0`：

```bash
auditctl -s
```

看實際載入的規則：

```bash
auditctl -l
```

在**測試機**上逐項確認：

- [ ] 在每個監控目錄新增檔案，**外部主機**在預期時間內收到告警
- [ ] 從可寫目錄執行一個程式，確認真的有 `execve` 紀錄
- [ ] 修改一條防火牆規則，確認有紀錄
- [ ] 檔名含空白、`;`、`$( )`、換行時，callback 沒有執行到其中的內容
- [ ] 短時間觸發大量事件，設備功能正常，而且看得出有沒有掉事件
- [ ] 停掉 auditd，外部主機會告警
- [ ] 只停掉 dispatcher 或 plugin，外部主機也會告警
- [ ] 刪除、清空或寫壞白名單後，事件仍會記錄並觸發 callback
- [ ] 日誌磁碟寫滿、外部主機連不到時，callback 仍會執行
- [ ] 正常的升級與設定變更不會誤觸發，或能清楚分辨
- [ ] 符合白名單的操作不會觸發 callback，但外部主機收得到放行紀錄
- [ ] 用**白名單以外的程式**寫入同一目錄，仍會告警
- [ ] 改寫白名單裡的程式，會告警
- [ ] 重開機後，規則與 callback 都自動恢復

---

## 6. SELinux：從發現到阻擋

Audit 只負責發現。要**阻擋**，需要 SELinux 這類強制存取控制，再搭配簽章驗證。

### 6.1 它擋什麼

【整理】SELinux 看的是「誰、對什麼、做什麼動作」。只要政策有限制到，以 root 執行的程式也不能做不被允許的事。但它**不檢查檔案內容，也不判斷程式是不是惡意的**。

![植入程式的五個步驟與對應防護：打進服務 SELinux 擋不住；寫入與執行可由 SELinux 限制；執行時簽章驗證可拒絕外來檔案；重開機後啟動由 dm-verity 與 SELinux 限制；影響其他服務由 SELinux 縮小範圍](figures/linux-audit-selinux.svg)

植入一個程式要過「寫入」和「執行」兩關，兩關都可以設政策：

| 關卡 | 政策的方向 | 效果 |
|---|---|---|
| 寫入 | 對外服務不能寫系統與 plugin 目錄 | 檔案放不進去 |
| 執行 | 對外服務只能執行指定的工具，資料目錄的檔案不能執行 | 放進去也跑不起來 |

### 6.2 擋不住的情況

- 【查證】**permissive 模式不會阻擋**：只記錄 enforcing 模式會拒絕的動作。
- 【整理】**程式沒有受到限制**：常見的預設政策只限制特定服務，管理者的登入工作階段通常不受限制。
- 【整理】**被利用的程式本來就有權限**：例如攻擊者利用升級程式來寫入，會被當成正常升級。
- 【整理】**不落地的攻擊**：直接在記憶體執行，或借用系統原有的工具。
- 【整理】**kernel 漏洞與離線修改**：從 bootloader 或直接改寫儲存裝置。

### 6.3 和簽章驗證的分工

| | SELinux／AppArmor | 簽章驗證 |
|---|---|---|
| 問的問題 | 這個程式有沒有權限做這件事？ | 這個檔案是不是我們發行的？ |
| 檔案被掉包 | 看不出來 | **看得出來** |
| 正常程式被利用後亂做事 | **能限制** | 擋不住 |

- 【查證】**dm-verity**：對唯讀的區塊裝置做完整性檢查，讀取時才驗證；驗證不過，該次讀取就會失敗。root hash 必須來自可信任的來源，例如經過簽章。
- 【查證】**IMA appraisal**：依政策要求檔案帶有有效且相符的簽章。
- 【未驗證】**Secure Boot**：確保 kernel 與上述機制本身沒有被換掉。

【建議】若目標是「擋住植入的程式」，**先做簽章驗證與唯讀的系統分割區，再用 SELinux 或 AppArmor 限制對外的服務**。

### 6.4 SELinux 還是 AppArmor

- 【查證】SELinux 以標籤為主，AppArmor 把設定檔對應到執行檔的路徑。AppArmor 專案認為，更貼切的說法是「以應用程式為中心」與「以整個系統為中心」。
- 【整理】只想限制少數幾個對外服務時，AppArmor 通常較容易上手；要涵蓋整個系統時，SELinux 較完整，但政策的維護成本也較高。
- 【未驗證】SELinux 需要檔案系統能儲存標籤，嵌入式系統要先確認所用的檔案系統是否支援。

### 6.5 導入與確認

【建議】

1. 先挑**一到兩個對外服務**，不要一開始就涵蓋全系統。
2. 用 permissive 模式收集紀錄，把正常功能都跑過一遍，包括升級、備份還原與錯誤處理。
3. 補齊政策後改成 enforcing。**停在 permissive 等於沒有保護。**
4. 拒絕事件要送到外部主機並告警：正常情況下不該發生的拒絕，可能就是攻擊。

> 【查證】permissive 模式下，同一系列的相同拒絕只會記錄第一次，所以不能用次數判斷影響大小。

看目前啟用了哪些安全模組【查證】：

```bash
cat /sys/kernel/security/lsm
```

看 SELinux 的模式，`Enforcing` 才是真的在阻擋【查證】：

```bash
getenforce
```

看今天被拒絕的動作。這些紀錄經由 Audit 產生，所以第 1 節的外送機制同樣適用：

```bash
ausearch -m AVC,USER_AVC,SELINUX_ERR -ts today
```

在**測試機**上確認：

- [ ] 以受限制的服務身分，寫入不該寫的目錄，會被拒絕
- [ ] 以同樣的身分，執行資料目錄裡的程式，會被拒絕
- [ ] 上述拒絕都有紀錄，而且外部主機收到告警
- [ ] 重開機後仍是 enforcing
- [ ] 所有正常功能與韌體升級都沒有被誤擋

---

## 7. 限制

- **大多沒有實測**：只有第 3.1 節的規則白名單在 x86-64 上測過，嵌入式平台與較舊的 kernel 可能不同；其他規則、告警白名單與 callback 的建議都沒有執行過。
- **來源是搜尋摘要**，正式採用前請核對所用版本的 man page。
- **`-w` 是為了向下相容而保留的寫法**，手冊指出以 syscall 形式撰寫的規則表達能力較強；本文為了易讀仍使用 `-w`。
- **本文沒有查到**：特殊檔名的編碼方式。
- **`auditd.conf` 的設定以 3.1.2 版手冊為準**，較舊的版本由獨立的 audispd 設定，名稱與預設值可能不同。
- **Audit 不能取代修正漏洞**。要讓植入的程式無法存活，仍要靠簽章驗證、唯讀的系統分割區，以及最小權限。
- **第 6 節沒有實測**，也沒有提供完整的政策範例；IMA 對執行檔的檢查設定、SELinux 對檔案系統的要求，這次沒有查到官方說明。
- **沒有涵蓋**：eBPF 類監控工具、日誌分析平台。

---

## 8. 參考

- [CIS：Ensure the audit configuration is immutable（Tenable）](https://tenable.com/audits/items/CIS_Rocky_Linux_8_v1.0.0_L2_Server.audit:0760af214b7be434fc57ae1686641c8d)
- [auditctl(8)](https://man7.org/linux/man-pages/man8/auditctl.8.html)
- [auditd.conf(5)](https://man7.org/linux/man-pages/man5/auditd.conf.5.html)
- [auditd-plugins(5)](https://man.archlinux.org/man/auditd-plugins.5)
- [linux-audit：q_depth 的討論](https://listman.redhat.com/archives/linux-audit/2021-December/018626.html)
- [linux-audit：nftables 變更紀錄的修補](https://listman.redhat.com/archives/linux-audit/2020-June/016660.html)
- [linux-audit：過濾 NETFILTER_CFG](https://listman.redhat.com/archives/linux-audit/2023-March/019933.html)

- [Red Hat：Changing SELinux states and modes](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/using_selinux/changing-selinux-states-and-modes)
- [kernel.org：dm-verity](https://docs.kernel.org/admin-guide/device-mapper/verity.html)
- [kernel.org：fs-verity（含 IMA appraisal 的說明）](https://www.kernel.org/doc/Documentation/filesystems/fsverity.rst)
- [kernel.org：Linux Security Module Usage](https://docs.kernel.org/7.3/admin-guide/LSM/index.html)
- [AppArmor vs SELinux](https://apparmor.net/about/apparmor_vs_selinux/)

**本筆記庫**

- [Nginx 架構總覽](Nginx-Arch.md)：反向代理與網頁伺服器的運作原理
- [網路安全檢查](Network-Security-Checklist.md)：核心原則、CWE Top 25 與 OWASP Top 10
- [CWE Top 25 的 MR 審查](CWE-Top25-Review-Process.md)：合併程式碼之前的審查流程
- [模糊測試](Fuzzing-Methods-and-Tools.md)：找記憶體越界與異常輸入的問題
- [嵌入式 Linux 安全檢查](Embedded-Linux-Security-Checklist.md)：檢查項目、出貨清單與檢測工具
- [ARTEX 防守筆記](ARTEX-Defense.md)：AI 自動化攻擊的偵測與防禦
- [用 Nmap 與 ZAP 檢查自家網路設備](Nmap-ZAP-Check.md)：從外部掃描與測試網頁介面
- [發版安全檢查流程](Release-Security-Process.md)：何時檢查、發版門檻與紀錄
- [DPDK](DPDK.md)：在 user space 高速收送封包的運作方式

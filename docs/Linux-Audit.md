# Linux Audit 與 SELinux：監控、即時反應與阻擋

> 資料日期：2026-12-27  
> 資料來源：CIS 基準（經 Tenable 網站）、auditd 的 man page、linux-audit 郵件論壇、Red Hat 文件、kernel.org 與 AppArmor 專案，取自網路搜尋的摘要，**沒有逐一開啟原文核對**。  
> 讀法：**【查證】** 有上述來源支持；**【整理】** 是我的歸納；**【建議】** 是我的建議；**【未驗證】** 是我憑一般理解寫的，沒有查證。  
> ⚠️ 本文是通用筆記，範例路徑都是假設的。規則**沒有實測**，請先在測試機上驗證。

## 先看結論

- **Audit 只記錄，不阻擋**。它的價值是及早發現，以及事後查得出來。
- **日誌一定要即時送到外部主機**：攻擊者取得 root 之後，可以刪改本機的一切紀錄（第 1 節）。
- **規則要少而準**：監控不該變動的檔案，以及不該執行程式的目錄（第 3 節）。
- **即時反應先告警、再保存現場**，不要自動刪檔或重開機（第 4 節）。
- **callback 本身可能成為漏洞**：它以 root 執行，處理的卻是攻擊者能控制的檔名與參數（第 4.2 節）。
- **沒有實測過就不算有效**（第 5 節）。
- **要阻擋，靠 SELinux／AppArmor 加簽章驗證**：前者限制權限，後者辨認檔案是不是自己發行的，兩者不能互相取代（第 6 節）。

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

---

## 4. 即時反應：dispatcher 與 callback

auditd 可以把事件即時交給 plugin，由 plugin 觸發 callback。

- 【查證】新版的 plugin 設定預設放在 `/etc/audit/plugins.d`，佇列大小由 `auditd.conf` 的 `q_depth` 決定。
- 【查證】audit 的維護者提醒：需要把 `q_depth` 調得很大時，通常是 plugin 處理太慢，該先查 plugin。
- 【未驗證】audit 3.0 起，原本獨立的 audispd 併入 auditd。這次只找到間接證據；升級時請確認 plugin 仍會被啟動。

### 4.1 處理順序

【建議】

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

### 4.3 從偵測到處置的完整流程

![Audit 從偵測到處置的流程：預防並啟動 auditd 後分成告警與心跳兩條線，都由外部主機判斷；異常時進入人工確認，確定被入侵就隔離設備、保留證據、追查入口、修正漏洞並重建韌體，驗證後恢復上線](figures/linux-audit-response.svg)

【建議】看圖的重點：

- **告警與心跳是兩條獨立的線**。auditd 被停掉時不會有告警，只能靠心跳或日誌中斷來發現。
- **判斷放在外部主機**，因為設備本機的紀錄可能被刪改。
- **心跳中斷不一定是入侵**，也可能是斷線或停電，所以要先由人確認。
- **修正入口之後才恢復上線**，否則重建後還會再被入侵。
- 自動處置沒有畫進流程，只適合第 4.1 節所說、幾乎不會誤判的事件。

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
- [ ] 正常的升級與設定變更不會誤觸發，或能清楚分辨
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

- **沒有實測**：規則與 callback 的建議都沒有執行過。
- **來源是搜尋摘要**，正式採用前請核對所用版本的 man page。
- **本文沒有查到**：`-w` 語法在新版是否仍建議使用、佇列溢位時可設定的動作、特殊檔名的編碼方式。
- **Audit 不能取代修正漏洞**。要讓植入的程式無法存活，仍要靠簽章驗證、唯讀的系統分割區，以及最小權限。
- **第 6 節沒有實測**，也沒有提供完整的政策範例；IMA 對執行檔的檢查設定、SELinux 對檔案系統的要求，這次沒有查到官方說明。
- **沒有涵蓋**：eBPF 類監控工具、日誌分析平台。

---

## 8. 參考

- [CIS：Ensure the audit configuration is immutable（Tenable）](https://tenable.com/audits/items/CIS_Rocky_Linux_8_v1.0.0_L2_Server.audit:0760af214b7be434fc57ae1686641c8d)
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

- [嵌入式 Linux 安全檢查](Embedded-Linux-Security-Checklist.md)
- [網路安全檢查](Network-Security-Checklist.md)

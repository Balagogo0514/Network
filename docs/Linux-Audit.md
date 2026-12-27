# Linux Audit：監控、即時反應與常見失效原因

> 資料日期：2026-12-27  
> 資料來源：CIS 基準（經 Tenable 網站）、auditd 的 man page 與 linux-audit 郵件論壇，取自網路搜尋的摘要，**沒有逐一開啟原文核對**。  
> 讀法：**【查證】** 有上述來源支持；**【整理】** 是我的歸納；**【建議】** 是我的建議；**【未驗證】** 是我憑一般理解寫的，沒有查證。  
> ⚠️ 本文是通用筆記，範例路徑都是假設的。規則**沒有實測**，請先在測試機上驗證。

## 先看結論

- **Audit 只記錄，不阻擋**。它的價值是及早發現，以及事後查得出來。
- **日誌一定要即時送到外部主機**：攻擊者取得 root 之後，可以刪改本機的一切紀錄（第 1 節）。
- **規則要少而準**：監控不該變動的檔案，以及不該執行程式的目錄（第 3 節）。
- **即時反應先告警、再保存現場**，不要自動刪檔或重開機（第 4 節）。
- **callback 本身可能成為漏洞**：它以 root 執行，處理的卻是攻擊者能控制的檔名與參數（第 4.2 節）。
- **沒有實測過就不算有效**（第 5 節）。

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

## 6. 限制

- **沒有實測**：規則與 callback 的建議都沒有執行過。
- **來源是搜尋摘要**，正式採用前請核對所用版本的 man page。
- **本文沒有查到**：`-w` 語法在新版是否仍建議使用、佇列溢位時可設定的動作、特殊檔名的編碼方式。
- **Audit 不能取代修正漏洞**。要讓植入的程式無法存活，仍要靠簽章驗證、唯讀的系統分割區，以及最小權限。
- **沒有涵蓋**：SELinux／AppArmor 的稽核紀錄、eBPF 類監控工具、日誌分析平台。

---

## 7. 參考

- [CIS：Ensure the audit configuration is immutable（Tenable）](https://tenable.com/audits/items/CIS_Rocky_Linux_8_v1.0.0_L2_Server.audit:0760af214b7be434fc57ae1686641c8d)
- [auditd-plugins(5)](https://man.archlinux.org/man/auditd-plugins.5)
- [linux-audit：q_depth 的討論](https://listman.redhat.com/archives/linux-audit/2021-December/018626.html)
- [linux-audit：nftables 變更紀錄的修補](https://listman.redhat.com/archives/linux-audit/2020-June/016660.html)
- [linux-audit：過濾 NETFILTER_CFG](https://listman.redhat.com/archives/linux-audit/2023-March/019933.html)

**本筆記庫**

- [嵌入式 Linux 安全檢查](Embedded-Linux-Security-Checklist.md)
- [網路安全檢查](Network-Security-Checklist.md)

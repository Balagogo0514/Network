# 用 Nmap 與 ZAP 檢查自家網路設備

> 資料日期：2026-12-28  
> 資料來源：Nmap 與 ZAP 官方文件的搜尋摘要，加上在 x86-64 容器內對本機測試服務的試跑。  
> 讀法：**【實測】** 是實際執行的結果；**【查證】** 有官方文件支持；**【建議】** 是我的建議；**【未驗證】** 沒有執行或查證。  
> ⚠️ **只能掃描自己擁有或取得書面授權的設備**。範例位址 `192.0.2.10` 是文件專用位址，請換成測試機。

## 先看結論

- **先列出「應該開放的埠」，再掃描比對**。沒有這份清單，掃描結果無從判斷對錯（第 1 節）。
- **從 WAN 側掃**，才看得到外人看到的樣子（第 1 節）。
- **弱點掃描不是無害的**：完整的 script 可能讓服務當掉或改動資料，先跑安全版（第 2.5 節）。
- **登入後的測試最重要**：管理介面的功能大多在登入之後（第 3.2 節）。
- **外部掃描找不到所有後門**：只對特定來源開放的埠，從其他位址看不到，要從設備內部核對（第 4 節）。
- **掃過沒問題，不代表沒有漏洞**（第 7 節）。

![檢查自家設備的六個步驟：準備、Nmap 找出服務、ZAP 測網頁介面、從設備內部核對、手動重現與分級、修正後重掃並放進發版流程](figures/nmap-zap-check-flow.svg)

---

## 1. 準備

【建議】

- [ ] 用**可以重建的測試機**，安裝正式版韌體，並先備份設定
- [ ] 分別測**出廠預設值**與**一般客戶的設定**，兩者開放的服務可能不同
- [ ] 列出應該開放的埠、對應的程式與開放範圍
- [ ] 掃描電腦接在 **WAN 側**；LAN 側另外再掃一次
- [ ] 設備有入侵防護時，開啟與關閉各掃一次。開著可能封鎖掃描來源，讓結果看起來很乾淨
- [ ] 準備 serial console，掃描時記錄當機與重開機

**不要掃正在調查入侵的設備**，掃描會留下大量紀錄，干擾調查。

---

## 2. Nmap：找出開了哪些服務

以下 `-oA` 會同時存成三種格式，方便之後比對。

### 2.1 全部 TCP 埠

```bash
sudo nmap -Pn -sS -p- -oA wan-tcp 192.0.2.10
```

`-Pn` 不先確認設備是否回應 ping，因為對外的設備常把它關掉。

### 2.2 常見 UDP 服務

```bash
sudo nmap -Pn -sU -p 53,67,69,123,161,500,1701,1900,4500,5060 -oA wan-udp 192.0.2.10
```

UDP 很慢，只掃常見的埠。結果為 `open|filtered` 時代表**無法確定**是開放還是被防火牆擋掉，要到設備內部確認。【未驗證】

### 2.3 服務與版本

`-p` 換成前面掃到的埠：

```bash
sudo nmap -Pn -sV -sC -p 22,80,443 -oA wan-service 192.0.2.10
```

### 2.4 TLS 設定

```bash
nmap -Pn -p 443 --script ssl-enum-ciphers 192.0.2.10
```

檢查是否還支援舊版的 TLS 1.0、1.1，以及評等較差的加密套件。

### 2.5 已知弱點

**先跑安全版**，只選標示為 `safe` 的 script：

```bash
sudo nmap -n -Pn -sV -p 80,443 --script "vuln and safe and not external" -oA wan-vuln-safe 192.0.2.10
```

確認設備可以重建之後，才跑完整版：

```bash
sudo nmap -n -Pn -sV -p 80,443 --script "vuln and not external and not dos" -oA wan-vuln-full 192.0.2.10
```

- 【實測】Nmap 7.94 的安全版會選到 32 個 script，完整版 95 個，**其中 60 個屬於 `intrusive` 或 `exploit` 類**。
- 【查證】`intrusive` 類可能讓目標當掉，或產生大量網路流量。
- 【查證】`external` 類會使用第三方服務。加上 `not external`，是為了避免把產品的版本等資訊送出去。
- 【實測】`-n` 表示不查詢 DNS。在沒有對外 DNS 的測試環境，沒加時 80 秒仍未完成，加上後 11 秒完成；**隔離的測試網路建議加上**。原因應是等待 DNS 逾時【推論】。

### 2.6 別漏掉 IPv6

設備支援 IPv6 時，加上 `-6` 用 IPv6 位址再掃一次。IPv4 與 IPv6 的防火牆規則常分開設定，容易漏掉其中一邊。

```bash
sudo nmap -6 -Pn -sS -p- -oA wan-tcp6 2001:db8::10
```

---

## 3. ZAP：檢查網頁管理介面

### 3.1 被動檢查

```bash
docker run --rm -v "$(pwd)":/zap/wrk/:rw -t ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t https://192.0.2.10 -r zap-baseline.html
```

【查證】baseline 預設先爬網頁 1 分鐘，再等待被動檢查完成，不會主動攻擊。它**沒有登入**，所以只看得到登入頁附近的內容。

> 【未驗證】這個指令沒有實際執行過。容器若無法寫入報告，請檢查目錄權限。

### 3.2 登入後的測試

【建議】用 ZAP 桌面版：

1. 從 ZAP 開啟瀏覽器，用測試帳號登入。
2. 手動走過每個功能，讓 ZAP 記錄所有頁面與 API。
3. **先排除危險的網址**：登出、重開機、恢復出廠值、韌體升級、還原設定、修改密碼。
4. 對其餘網址執行 Active Scan。它會送出真正的攻擊字串，**可能改壞設定**。
5. 掃描後檢查設備：有沒有當機、設定是否被改、日誌有沒有紀錄。

優先測試**會呼叫系統指令的欄位**：ping、traceroute、DDNS、憑證名稱、主機名稱、備份檔名。原理見 [嵌入式 Linux 安全檢查](Embedded-Linux-Security-Checklist.md) 第 2.1 節。

### 3.3 權限測試

【建議】這項工具不一定會自動發現，要手動做：

- [ ] 用**低權限帳號**的 session，重送管理者的請求，應該被拒絕
- [ ] **不帶 session**，重送每個 API，應該被拒絕
- [ ] 登出之後，重送舊的 session，應該被拒絕
- [ ] 從其他網站送出修改設定的請求，應該被 CSRF 防護擋下

---

## 4. 從設備內部核對

**外部掃描找不到所有後門。** 防火牆規則可以只允許特定來源連線，從其他位址掃描，看到的只是關閉或被過濾。

登入設備，列出所有監聽的埠與程式：

```bash
ss -lntup
```

列出防火牆的進入規則：

```bash
iptables -S INPUT
```

沒有 `ss` 時改用 `netstat -lntup`；使用 nftables 時改用 `nft list ruleset`；IPv6 另外用 `ip6tables -S INPUT`。

| 比對結果 | 意義 |
|---|---|
| 內部有監聽，清單上沒有 | 查出是哪個程式、由誰啟動 |
| 內部有監聽，外部掃不到 | 確認是防火牆的預期行為 |
| 規則只允許特定的外部位址 | 確認來源與申請紀錄 |
| 外部掃得到，內部看不到 | 可能是轉送規則，或工具的輸出被竄改 |

已被入侵的設備，這些指令的輸出也不能完全相信。持續監控的做法見 [Linux Audit 與 SELinux](Linux-Audit.md)。

---

## 5. 判斷結果

【建議】

| 發現 | 處理 |
|---|---|
| WAN 開了清單以外的埠 | 最優先，查出是哪個程式 |
| 未登入就能使用的管理功能 | 立即修正 |
| 指令注入、SQL injection | 立即修正，並檢查同類的程式碼 |
| 版本有已知漏洞 | 確認是否已自行修補（版本號可能沒變），再決定是否升級 |
| 支援舊版 TLS 或弱加密套件 | 排定時程停用 |
| 缺少安全標頭等低風險項目 | 排入一般修正 |

工具會誤報，每一項都要**手動重現後**再開 issue。記錄韌體版本、完整請求與回應，以及重現步驟。

---

## 6. 放進發版流程

【建議】

- **每次發版**：掃描全部 TCP 埠，和上一版比對；多出來的埠要有人說明。
- **網頁介面有改動時**：重跑 ZAP，新功能要手動走過一次。
- **修正弱點後**：用同樣的指令重掃，確認真的修好。

比對兩次的 Nmap 結果：

```bash
ndiff old/wan-tcp.xml new/wan-tcp.xml
```

> 【未驗證】`ndiff` 在部分發行版是獨立的套件，需要另外安裝。

整體流程與發版門檻見 [發版安全檢查流程](Release-Security-Process.md)。

**掃描報告等於弱點清單**，要放在公司內部並限制存取，不要放進公開的程式碼庫。

---

## 7. 限制

- **這兩個工具不擅長找**：記憶體越界、程式邏輯錯誤、需要多個步驟的漏洞。這些要靠 [模糊測試](Fuzzing-Methods-and-Tools.md) 與程式碼審查。
- **實測範圍**：第 2.1 到 2.5 節的 Nmap 指令，在 x86-64 容器內對本機的測試服務執行過，埠號與範例不同；**沒有對真正的網路設備執行**。
- **ZAP、IPv6 掃描、`ndiff` 與第 4 節的指令沒有實測**。
- 官方文件只讀到搜尋摘要，選項以所用版本的說明為準。

---

## 8. 參考

- [Nmap：NSE Usage and Examples（script 分類）](https://nmap.org/book/nse-usage.html)
- [Nmap：NSE categories](https://nmap.org/nsedoc/categories/)
- [ZAP：Baseline Scan](https://www.zaproxy.org/docs/docker/baseline-scan/)
- [ZAP：Full Scan](https://www.zaproxy.org/docs/docker/full-scan/)
- [ZAP：Docker User Guide](https://www.zaproxy.org/docs/docker/about/)

**本筆記庫**

- [Nginx 架構總覽](Nginx-Arch.md)：反向代理與網頁伺服器的運作原理
- [網路安全檢查](Network-Security-Checklist.md)：核心原則、CWE Top 25 與 OWASP Top 10
- [CWE Top 25 的 MR 審查](CWE-Top25-Review-Process.md)：合併程式碼之前的審查流程
- [模糊測試](Fuzzing-Methods-and-Tools.md)：找記憶體越界與異常輸入的問題
- [嵌入式 Linux 安全檢查](Embedded-Linux-Security-Checklist.md)：檢查項目、出貨清單與檢測工具
- [Linux Audit 與 SELinux](Linux-Audit.md)：設備上的監控、反應與阻擋
- [ARTEX 防守筆記](ARTEX-Defense.md)：AI 自動化攻擊的偵測與防禦
- [發版安全檢查流程](Release-Security-Process.md)：何時檢查、發版門檻與紀錄
- [DPDK](DPDK.md)：在 user space 高速收送封包的運作方式

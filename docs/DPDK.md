# DPDK：在 user space 高速收送封包的運作方式

> 資料日期：2027-01-02  
> 資料來源：DPDK **23.11.7** 官方文件與標頭檔（取自 Ubuntu 套件庫），加上在 x86-64 容器內以虛擬網卡試跑。  
> 讀法：**【官方】** 取自上述文件；**【整理】** 是我的歸納；**【實測】** 是實際執行的結果；**【建議】** 是我的建議；**【未驗證】** 沒有查證。  
> ⚠️ 沒有使用真實網卡，**沒有測量效能**。其他版本的 API 與工具可能不同。

## 先看結論

- **DPDK 讓應用程式繞過 Linux kernel，直接從網卡收送封包**。做法是輪詢、預先配置記憶體、批次處理（第 1、2 節）。
- **封包緩衝區在初始化時就配好**：收送時沒有時間配置，網卡的 DMA 也需要位址固定的記憶體（第 2.2 節）。
- **mbuf 是封包的容器，用完要剛好歸還一次**：少一次是洩漏，多一次會讓兩個封包共用同一塊記憶體，而且沒有錯誤訊息（第 2.4 節，有實測）。
- **全程傳遞的是指標**：網卡用 DMA 把封包寫進 mbuf，CPU 不需要複製內容（第 3 節）。
- **送不出去的封包要自己釋放**。漏掉的話，緩衝區用完後會完全收不到封包（第 3.2 節，有實測）。
- **每個核心用自己的佇列與資料**，是效能的關鍵。有狀態的功能要注意**來回兩個方向可能分到不同核心**，經過 NAT 時連對稱金鑰也沒用（第 4 節，有實測）。
- **管理流量要經 exception path 交給 kernel**，這條路要過濾與限速，否則容易被灌爆（第 5.2 節）。
- **kernel 的防火牆與 `tcpdump` 看不到這些封包**，過濾與抓包要另外處理（第 5、7 節）。

---

## 1. 為什麼需要 DPDK

【整理】10GbE 滿載收 64 byte 的封包時，每秒約 1,488 萬個，**每個只有約 67 ns**。以 3 GHz 的 CPU 計算，大約 200 個週期。

| 一般 kernel 網路的成本 | DPDK 的做法 |
|---|---|
| 中斷與 context switch | 輪詢 descriptor，不使用中斷（連線狀態變化除外）【官方】 |
| 每個封包配置記憶體 | 初始化時預先配置好緩衝區的池（第 2.2 節） |
| kernel 與應用程式之間複製 | 網卡用 DMA 直接寫入應用程式的記憶體 |
| 逐一處理 | 一次處理一批，分攤每個封包的成本【官方】 |
| 多核心競爭同一把鎖 | 每個核心使用自己的佇列【官方】 |
| 4 KB 分頁造成大量 TLB miss | 使用 hugepage，例如 2 MB 或 1 GB【官方】 |

kernel 也有批次輪詢（NAPI）等最佳化，實際差距取決於封包大小與用途。

---

## 2. 主要元件

### 2.1 元件一覽

| 元件 | 作用 |
|---|---|
| **EAL** | 初始化環境：配置 hugepage、綁定核心、尋找網卡 |
| **PMD** | 在 user space 執行的網卡驅動，以輪詢方式收送 |
| **mbuf** | 存放封包的緩衝區與描述資料。大封包可以用多個 mbuf 串起來【官方】 |
| **mempool** | 固定大小物件的池。每個核心有自己的快取，減少存取共用 ring 的次數【官方】 |
| **ring** | 固定大小的 FIFO 佇列，用來在核心之間傳遞指標【官方】 |
| **hash、LPM、ACL** | 查 session、路由與規則 |

兩個容易忽略的限制【官方】：

- **ring 的預設模式不能被搶佔**。同一個核心上若有多個執行緒同時存取同一個 ring，不能使用 `SCHED_FIFO` 或 `SCHED_RR`。mempool 預設以 ring 實作，所以也受影響。
- mempool 的每核心快取會**保留一些閒置的緩衝區**，計算池的大小時要算進去。

### 2.2 為什麼要預先配置記憶體

常說的「預先配置」其實有三層，時間點不同：

| 層 | 是什麼 | 何時配置 |
|---|---|---|
| **hugepage** | 向 kernel 保留的大分頁 | 開機時，或啟動程式之前 |
| **DPDK heap** | `rte_malloc()` 使用的空間，來自 hugepage | 【官方】預設**用到才取得**，也可以指定在啟動時配好 |
| **mempool** | 一整池固定大小的 mbuf | 程式在初始化階段建立，收送時重複使用 |

**原因**

1. **收送時沒有時間配置**【整理】。每個封包只有約 67 ns，而一般的配置偶爾要上鎖、向 kernel 要記憶體或觸發 page fault，花的時間不固定。從 mempool 取得 mbuf，多數時候只是從自己核心的快取拿出一個指標。【官方】也說明 `rte_malloc()` 這類配置通常不該放在資料平面。
2. **DMA 需要固定的位址**【整理】。網卡直接寫入記憶體，所以這塊記憶體不能被換出或搬移，使用 IOMMU 時還要事先登記。而且封包到達**之前**，RX ring 就必須填好空的 mbuf。
3. **hugepage 越晚越難取得**【官方】。記憶體會逐漸碎片化，需要大量連續記憶體時，建議在開機時保留。部分 kernel 版本只能在開機時保留 1 GB 分頁。
4. **減少 TLB miss**【官方】。例如 256 MB 的緩衝區，4 KB 分頁需要 65,536 個，2 MB 分頁只要 128 個。
5. **用量可以預期**【整理】。池的大小固定，流量過大時只會丟封包，不會吃光整台設備的記憶體。

**兩種記憶體模式**【官方】

| 模式 | 行為 |
|---|---|
| 動態模式（預設） | 執行中可以增加或歸還 hugepage。以 `-m` 或 `--socket-mem` 預先配置的部分不會歸還；`--socket-limit` 可以設定上限 |
| legacy 模式（`--legacy-mem`） | 啟動時全部配好，之後不能增減。沒有指定大小時，會**用掉所有可用的 hugepage** |

**mbuf 要配多少**【整理】

```text
mbuf 數量 ≥ 所有 RX 佇列的 descriptor
         + 所有 TX 佇列的 descriptor
         + 核心數 × 每核心快取 × 1.5
         + 核心數 × 一次處理的數量
         + 停留在 ring、重組佇列等處的封包
```

快取乘以 1.5，是因為超過設定值的 1.5 倍才會歸還到共用的池。【實測】設定為 217 時，單一核心最多暫存 325 個。

例：2 個埠、每埠 4 個佇列、RX 與 TX 各 1,024 個 descriptor、4 個核心、快取 217、一次處理 32 個：

```text
2 × 4 × 2,048 + 4 × 217 × 1.5 + 4 × 32 = 17,814
```

- 【官方】數量取 **2 的次方減 1** 最節省記憶體，所以往上取 32,767。
- 【官方】數量最好能被快取大小**整除**，否則有些 mbuf 永遠用不到。32,767 ÷ 217 = 151，剛好整除；常見的 256 則不行。
- 【實測】預設設定下，每個 mbuf 連同物件標頭佔 **2,368 byte**，所以 32,767 個約需 78 MB。

| | 後果 |
|---|---|
| 配太少 | `rx_nombuf` 增加，開始丟封包 |
| 配太多 | 浪費記憶體，也可能降低 CPU 快取的命中率；小型設備要特別計算 |

預先保留的 hugepage **沒有流量時也一直被佔用**，`free` 看到可用記憶體變少是正常的，不是洩漏。

### 2.3 mbuf：一個封包怎麼存放

描述資料和封包內容放在同一塊連續記憶體，配置與釋放都只要一次【官方】。

![mbuf 的記憶體配置：物件標頭 64 byte、mbuf 結構 128 byte、headroom 128 byte，接著是封包資料與 tailroom；大封包用 next 指標串接第二個 mbuf，data_len 是單段長度，pkt_len 是整個封包長度](figures/dpdk-mbuf-layout.svg)

**重要欄位**

| 欄位 | 用途 |
|---|---|
| `buf_addr`、`data_off` | 緩衝區的起點，以及封包資料從哪裡開始 |
| `data_len`、`pkt_len` | **這一段**的長度，以及**整個封包**的長度 |
| `nb_segs`、`next` | 封包分成幾段、下一段在哪裡 |
| `refcnt` | 還有幾個使用者 |
| `ol_flags` | 硬體卸載的要求與結果，例如 checksum 是否正確 |
| `hash.rss`、`port` | RSS 雜湊值、從哪個埠進來 |
| `pool` | 屬於哪個池，釋放時歸還到那裡 |

【官方】mbuf 結構佔兩條 cache line，最常用的欄位放在第一條。

**加減標頭不必搬移資料**【實測】，以下依序執行，函式名稱都以 `rte_pktmbuf_` 開頭：

| 操作 | 函式 | headroom | 資料長度 |
|---|---|---|---|
| 放入 1,000 byte | `append` | 128 | 1,000 |
| 前面加 50 byte | `prepend` | 78 | 1,050 |
| 去掉前面 14 byte | `adj` | 92 | 1,036 |
| 去掉尾端 36 byte | `trim` | 92 | 1,000 |

接著要求在前面加 200 byte，超過剩下的 headroom，`prepend` 會回傳 **`NULL`**。回傳值一定要檢查，多層通道疊加時最容易發生。

**大封包會串成多段**【官方】。例如 1,000 byte 再串接 500 byte，`data_len` 是 1,000，`pkt_len` 是 1,500【實測】。讀取可能跨段的資料要用 `rte_pktmbuf_read()`；長度檢查的寫法見第 7 節。

**clone 與 copy 不同**

| | `rte_pktmbuf_clone()` | `rte_pktmbuf_copy()` |
|---|---|---|
| 封包資料 | **共用同一份** | 各自一份 |
| 修改其中一個 | **另一個也跟著變**【實測】 | 互不影響【實測】 |
| 適合 | 只讀取，例如群播、鏡像 | 需要各自修改 |

例如 clone 一份去抓包，原本的封包接著做 NAT，抓到的內容可能已經被改過。

### 2.4 mempool：取用、歸還與洩漏

【官方】平常只存取自己核心的快取；快取空了或太滿，才和共用的 ring 整批搬移，減少核心之間的競爭。池的大小怎麼算，見第 2.2 節。

**誰負責釋放**【整理】

| 情況 | 誰釋放 |
|---|---|
| `rte_eth_rx_burst()` 收到 | 應用程式 |
| `rte_eth_tx_burst()` 接受的 | 驅動程式，之後**不能再存取** |
| `rte_eth_tx_burst()` 沒有接受的 | **應用程式**，最常漏掉（第 3.2 節） |
| 決定丟棄，或解析失敗 | 應用程式，每一條錯誤路徑都要有 |
| 放進 ring 失敗 | 應用程式 |

驅動程式常會延後釋放，所以有少量 mbuf 停在 TX ring 是正常的，不是洩漏。

**三個容易忽略的行為**【實測】

| 行為 | 結果 |
|---|---|
| clone 之後只釋放原本的封包 | 兩段的封包加上 clone 共用掉 4 個 mbuf，**一個都沒有歸還**；連 clone 也釋放後才全部回來 |
| 釋放時不清除內容 | 重新配置後，**讀得到上一個封包的資料** |
| 同一個 mbuf 釋放兩次 | **沒有任何錯誤訊息**，使用中的數量也看不出異常。接著配置兩次，拿到**同一個 mbuf**，兩個封包互相覆蓋 |

---

## 3. 封包怎麼走

### 3.1 從收到送

![一個封包在 DPDK 的七個步驟：程式先把空的 mbuf 填進 RX ring，網卡依 RSS 選佇列並用 DMA 寫入 mbuf，核心輪詢取得一批指標，應用程式處理，把 mbuf 填進 TX ring，網卡送出後歸還 mempool](figures/dpdk-packet-path.svg)

1. 程式先把空的 mbuf 位址填進 RX descriptor ring。
2. 封包到達，網卡依 RSS 的雜湊值選擇 RX 佇列。
3. 網卡用 DMA 把封包寫進 mbuf，並標記 descriptor 已完成。
4. 核心輪詢 `rte_eth_rx_burst()`，取得一批 mbuf 的指標。
5. 應用程式解析、查表、改寫標頭。mbuf 前面預留了空間（預設 128 byte），加上通道標頭時不必搬動內容。
6. `rte_eth_tx_burst()` 把 mbuf 的位址填進 TX ring。
7. 網卡送出之後，mbuf 歸還 mempool，可以再次使用。

### 3.2 收送迴圈，以及最常見的錯誤

```c
struct rte_mbuf *pkts[32];

while (!quit) {
    uint16_t n = rte_eth_rx_burst(rx_port, queue, pkts, 32);
    if (n == 0)
        continue;

    for (uint16_t i = 0; i < n; i++)
        process(pkts[i]);

    uint16_t sent = rte_eth_tx_burst(tx_port, queue, pkts, n);
    while (sent < n)
        rte_pktmbuf_free(pkts[sent++]);   /* 沒送出的要自己釋放 */
}
```

`rte_eth_tx_burst()` 回傳**實際接受的數量**。TX ring 滿的時候會少於 `n`，剩下的仍屬於程式，必須釋放或稍後重送。

【實測】讓 TX 端塞滿，迴圈執行 10 萬次，mempool 有 4,095 個 mbuf：

| | 收到的封包 | 收不到封包的次數 |
|---|---|---|
| 有釋放 | 3,200,000 | 0 |
| **沒有釋放** | **4,064** | **99,873** |

漏掉釋放時，程式**沒有當機，也沒有錯誤訊息**，只是再也收不到封包，所以很難察覺。

---

## 4. 多核心怎麼分工

![兩種多核心分工：run-to-completion 由 RSS 把封包分到各佇列，每個核心從收到送全部做完；pipeline 由接收核心取得封包，經 ring 交給處理核心，再交給傳送核心](figures/dpdk-core-models.svg)

| 模式 | 做法 | 適合 |
|---|---|---|
| **run-to-completion** | 同一個核心完成收、處理、送【官方】 | 處理較單純，希望延遲低 |
| **pipeline** | 一個核心接收，經 ring 交給其他核心處理【官方】 | 處理複雜，或某個階段特別重 |

- **多個核心不要共用同一個收送佇列**，否則需要上鎖，效能會下降【官方】。
- 核心、記憶體與網卡最好在**同一個 NUMA 節點**【官方】。

### 4.1 RSS 怎麼選核心

```text
來源 IP、目的 IP、來源埠、目的埠
   ↓ 網卡用金鑰計算 Toeplitz 雜湊
32 位元雜湊值
   ↓ 取低位元，查轉向表（RETA）
RX 佇列  →  對應的核心
```

RSS **沒有狀態**，不知道什麼是 session，只是對標頭做計算。同一個方向的封包，結果一定相同，所以每個核心可以保有自己的 session 表：

| | 全部核心共用一張表 | 每核心一張表 |
|---|---|---|
| 鎖 | 需要，或使用無鎖結構 | 不需要 |
| CPU 快取 | 計數器與時間戳在核心間搬移 | 留在自己的快取 |
| 條件 | 封包到哪個核心都可以 | **同一條 session 必須固定在同一核心** |

幾乎每個封包都會更新 session 的時間與計數，所以共用的成本不是只有建立連線時才發生。【整理】

**問題是，來回兩個方向的雜湊值通常不同。**【實測】用軟體計算，分到 4 個佇列：

| 情況 | 來回落在同一個佇列 |
|---|---|
| 常見的預設金鑰 | 25% |
| 對稱金鑰（`6d5a` 重複） | **100%** |
| 對稱金鑰，經過 SNAT | 25% |
| 對稱金鑰，分片的後續片段（沒有埠號，只用 IP 計算） | 25% |

最後一列比較的是同一方向的第一個封包與後續片段。4 個佇列隨機分配就是 25%，所以這些情況等於**完全沒有對應關係**。

SNAT 之後兩個方向的位址根本不同，不是單純對調，對稱金鑰因此失效：

```text
去程（LAN 側收到）：192.168.1.10:50000 → 198.51.100.7:443
回程（WAN 側收到）：198.51.100.7:443   → 203.0.113.5:31234
```

### 4.2 讓同一條 session 留在同一核心

![SNAT 之後回程封包怎麼分到核心：隨意選埠號時，回程落在核心 3，查不到 session；用 Predictable RSS 挑選埠號時，回程落在原本的核心 1，找得到 session](figures/dpdk-rss-session.svg)

| 做法 | 適合 | 代價 |
|---|---|---|
| **對稱 RSS** | 沒有 NAT 的防火牆、路由 | 網卡要支援；金鑰的規律容易預測 |
| **挑選 NAT 的埠號** | SNAT | 每條連線可選的埠號變少，埠號會更早用完 |
| **轉交給負責的核心** | 分片等少數例外 | 每個轉交的封包都要經過 ring |
| **共用 session 表** | 無法固定核心時 | 實作最難，計數最好各核心分開記 |

【建議】用前兩種處理大多數流量，只把例外轉交。

**對稱 RSS**：【官方】ethdev 定義了兩種對稱雜湊，一種是對稱 Toeplitz，另一種先排序位址與埠號再計算。網卡支援哪一種，要查 `rss_algo_capa`。

**挑選 NAT 的埠號**：【官方】DPDK 內建 **Predictable RSS**，文件舉的例子就是 SNAT。它直接算出能讓回程落在指定位置的埠號，不必逐一嘗試：

1. `rte_thash_init_ctx()`：建立 context，指定轉向表大小與金鑰。
2. `rte_thash_add_helper()`：指定可以調整的欄位，這裡是回程的目的埠。**這一步會改變金鑰**，要用 `rte_thash_get_key()` 取出新的金鑰，設定到網卡。
3. `rte_thash_adjust_tuple()`：建立 session 時呼叫，取得調整後的埠號。

【實測】模擬 10,000 條 SNAT 連線，轉向表 128 格：

| | 回程和去程在同一個佇列 |
|---|---|
| 隨機選埠號 | 24.8% |
| 使用 Predictable RSS | **100%**，每條只需檢查一次 |

注意事項：

- LAN 與 WAN 兩側的網卡，要使用**相同的金鑰與轉向表**。
- 用 `rte_thash_adjust_tuple()` 的回呼函式，確認埠號在允許的範圍，而且**沒有被其他連線使用**。

### 4.3 容易出錯的地方與確認方法

【整理】

| 情況 | 問題 | 處理 |
|---|---|---|
| IP 分片 | 後續片段沒有埠號 | 先重組，或固定送到一個核心 |
| IPsec、GRE、VXLAN | 只看外層標頭，同一條通道擠在一個核心 | 看網卡能否解析內層，或解封裝後再分一次 |
| FTP 等 ALG | 資料連線與控制連線可能在不同核心 | 預期的 session 要讓其他核心查得到 |
| 單一大流量 | 只會用到一個核心 | RSS 的極限，增加核心沒有幫助 |
| 調整轉向表或核心數量 | 既有 session 換了核心 | 搬移或轉交，否則會斷線 |
| 刻意製造相同的雜湊值 | 流量集中到一個核心 | 每個核心都限制新建 session 的速度，並避免使用公開的金鑰 |

【官方】基於安全考量，Predictable RSS 預設**不會產生**有重複規律的金鑰。但【實測】自己提供 `6d5a` 這類金鑰時，它仍會接受，不會提醒。

**確認有沒有分錯核心**【建議】

1. 在 session 記錄建立它的核心編號。
2. 收到封包時比對目前的核心。需要追查時，再看 `mbuf->hash.rss`。
3. 統計「不在同一核心」的次數，應該接近 0，或只有已知的例外。

典型症狀是**單核心測試正常，開多核心後部分連線時好時壞**。

---

## 5. 和 Linux kernel 並存

### 5.1 網卡的綁定

| 方式 | 說明 |
|---|---|
| `vfio-pci` | 【官方】建議在所有情況下優先使用。網卡交給 DPDK 後，kernel 就看不到它 |
| `igb_uio`、`uio_pci_generic` | 【官方】沒有 IOMMU 保護，**本質上不安全**，只在不能用 VFIO 時使用 |
| 分叉驅動（bifurcated），例如 mlx5 | 【官方】保留 kernel 驅動，**不要解除綁定**；仍可使用 `ethtool` 等工具 |

### 5.2 Exception path：交給 kernel 的流量

網卡交給 DPDK 之後，SSH、路由協定、DHCP 都收不到封包。**Exception path** 是一條例外通道：DPDK 不處理的封包交給 kernel，kernel 要送出的封包也從這裡交回 DPDK。

![DPDK 收到封包後分成兩條路：轉送流量走快速路徑，在 DPDK 內處理後送出；目的地是設備本身的封包走例外路徑，先過濾與限速，再經虛擬介面交給 kernel，回覆沿原路回到 DPDK 送出](figures/dpdk-exception-path.svg)

**哪些封包走哪條路**【整理】

| 快速路徑（DPDK） | 例外路徑（kernel） |
|---|---|
| 轉送流量：session、NAT、查路由、QoS | 目的地是設備本身：SSH、網頁管理、SNMP |
| 數量極多，邏輯固定 | 控制協定：BGP、OSPF、DHCP、IKE；數量少，邏輯複雜 |

ARP 可以由任一邊處理，但兩邊的鄰居表要同步。

**用什麼介面**

| 方式 | 說明 |
|---|---|
| virtio-user＋vhost-net | 【官方】使用 kernel 內建的模組，支援多佇列與 TSO；由 kernel 執行緒搬資料，對輪詢核心的影響小 |
| TAP 驅動（`net_tap`） | 【官方】在主機上建立 TAP 介面，可以用 `tcpdump` 與 Wireshark。設定最簡單，適合流量小的用途【整理】 |
| 硬體分流（Flow Bifurcation） | 【官方】由網卡把指定的流量直接分給 kernel，軟體不必搬移封包；要看網卡的過濾功能 |

> 【官方】舊文章常提到的 **KNI 已在 23.11 移除**，不要用在新的設計。

**試跑結果**【實測】用 `net_tap` 建立介面，由 DPDK 程式回應 kernel 送出的 ping：kernel 送出 1 個 ARP 與 3 個 ICMP，DPDK 全部收到並回覆，兩邊的計數相符。

> **`ping` 有回應，不代表經過 DPDK。** 第一次測試時，選用的 IP 剛好是主機自己的位址，回覆來自 kernel 本身，DPDK 一個封包都沒收到。測試時一定要核對虛擬介面與 DPDK 兩邊的計數。

**容易出錯的地方**【整理】

| 項目 | 問題 |
|---|---|
| 狀態同步 | kernel 的 IP、路由、ARP 改變時，DPDK 不會自動知道。常見做法是監聽 netlink，再更新快速路徑的表 |
| checksum | kernel 可能只填一部分，等網卡補完。直接送出會被對方丟棄 |
| MTU 與 TSO | kernel 可能送來超過 MTU 的大封包，要能分割，或關閉 TSO |
| 連接埠狀態 | 實體網卡斷線時，虛擬介面也要跟著斷線，路由協定才會切換 |
| 多個埠 | kernel 要知道封包從哪個埠進來，常見做法是每個埠配一個虛擬介面 |
| 阻塞 | 搬移封包若會等待，不要放在收送核心，改由 ring 交給專用核心 |

**保護例外路徑**【建議】

kernel 的處理能力遠低於快速路徑。攻擊者大量送出會走例外路徑的封包，就可能**癱瘓管理功能，而轉送看起來仍然正常**。

- [ ] **依類型限速**：BGP、SSH、ICMP、ARP 各有額度，避免互相排擠
- [ ] **先過濾再轉交**：WAN 側只放行需要的協定，其他在 DPDK 就丟棄
- [ ] **預設丟棄**：不要把不認識的封包都交給 kernel
- [ ] **kernel 防火牆仍要設定**：進入虛擬介面的封包受它管轄，是第二道防線
- [ ] **分開計數**：記錄每種類型轉交與丟棄的數量

### 5.3 哪些工具會失效

【整理】交給 DPDK 的流量不經過 kernel 的協定堆疊：

| 原本的工具 | 改用 |
|---|---|
| `tcpdump` | `dpdk-dumpcap`，輸出 pcapng 檔，可以用 Wireshark 開啟【官方】 |
| `ip -s link`、`ethtool -S` | `dpdk-proc-info` 的 `--stats`、`--xstats`【官方】 |
| `iptables`、`nftables` | 在應用程式內實作過濾 |
| `ss`、`netstat` | 由應用程式提供 session 的查詢功能 |

【官方】前兩個工具以 secondary process 執行，要和主程式使用相同版本的 DPDK。抓包還需要**主程式先初始化抓包框架**，內建的程式只有 `dpdk-testpmd` 做了這件事，自己的程式要另外加上。

---

## 6. 效能與除錯

| 現象 | 先查什麼 |
|---|---|
| `imissed` 增加 | 【官方】RX 佇列已滿，被網卡丟棄。通常是 CPU 來不及取走 |
| `rx_nombuf` 增加 | 【官方】接收時配置 mbuf 失敗。可能是池太小，或有洩漏 |
| 執行一段時間後收不到封包 | mbuf 洩漏（第 3.2 節）。定期記錄 `rte_mempool_avail_count()`，看是否持續下降 |
| 單核心正常，多核心時部分連線時好時壞 | 同一條 session 分到不同核心（第 4.3 節） |
| 效能忽高忽低 | 核心沒有隔離，或記憶體跨 NUMA 節點 |
| 改寫封包後當機或內容錯亂 | 釋放後仍在使用、重複釋放、改到 clone 共用的資料（第 2.3、2.4 節），或沒有檢查長度 |

- **核心隔離**：【官方】可用 kernel 參數 `isolcpus`、`nohz_full`、`irqaffinity`，減少其他工作干擾。
- **CPU 使用率不能代表負載**：單純的輪詢迴圈沒有封包也會用滿核心。要看每次取得幾個封包，以及空轉的比例。
- **不一定要永遠空轉**：【官方】DPDK 也提供省電機制，例如空轉次數達到門檻後進入較省電的等待狀態。代價是延遲可能增加。
- 【官方】`rte_mempool_avail_count()` 要逐一查看每個核心的快取，只供除錯使用。記錄的頻率要低，不要放進收送迴圈。

**懷疑 mbuf 洩漏時**【建議】

1. 停掉流量，等 TX ring 排空，看 `rte_mempool_in_use_count()` 是否回到**固定的基準值**。每次測試都墊高一些，就是洩漏。
2. 分別用正常封包、錯誤封包、塞滿 TX 等流量測試，找出哪一種會讓數字增加。
3. 不同用途使用不同的池，可以縮小範圍，也避免一個功能洩漏拖垮全部。
4. 測試版可以定義 `RTE_LIBRTE_MBUF_DEBUG` 與 `RTE_LIBRTE_MEMPOOL_DEBUG` 重新編譯，加上額外檢查。【官方】後者會在物件前後放標記，協助找出覆寫。

重複釋放無法用計數發現，要靠程式碼審查，或上述的除錯版本。

**管理介面連不上，但轉送正常時**【建議】，依序檢查：

1. DPDK 有沒有收到：看網卡的計數。
2. 有沒有判斷成要轉交：看轉交與限速丟棄的計數。
3. 虛擬介面有沒有收到：用 `ip -s link` 或 `tcpdump`。
4. kernel 有沒有丟棄：查防火牆、路由與 `rp_filter`。
5. **回程有沒有出去**：kernel 已經回覆，但 DPDK 沒有從虛擬介面收，或送錯了埠。這一步最常漏查。

---

## 7. 安全注意事項

- **防火牆規則不會生效**：kernel 的規則管不到 DPDK 的流量，WAN 側的過濾必須由應用程式負責，並且**預設拒絕**。
- **exception path 也是入口**：要過濾、限速，並保留 kernel 防火牆，做法見第 5.2 節。
- **解析程式直接面對外部封包**，而且常以高權限執行。讀取每一層標頭之前，都要先確認長度。
- **使用 `vfio-pci` 並開啟 IOMMU**，限制網卡能存取的記憶體範圍。【官方】no-IOMMU 模式本質上不安全。
- **殘留資料可能外洩**：mbuf 釋放時不會清除內容（第 2.4 節）。自己組封包時，填充與保留欄位要清零，並確認送出的長度，否則會把其他連線的資料送出去。
- **重複釋放是安全問題**：兩條連線可能共用同一塊記憶體，造成內容錯亂或洩漏。釋放後把指標設為 `NULL`，並檢查每一條錯誤路徑。

檢查 IPv4 標頭的寫法：

```c
static int parse_ipv4(struct rte_mbuf *m)
{
    if (rte_pktmbuf_data_len(m) <
        sizeof(struct rte_ether_hdr) + sizeof(struct rte_ipv4_hdr))
        return -1;

    struct rte_ether_hdr *eth = rte_pktmbuf_mtod(m, struct rte_ether_hdr *);
    if (eth->ether_type != rte_cpu_to_be_16(RTE_ETHER_TYPE_IPV4))
        return -2;

    struct rte_ipv4_hdr *ip = (struct rte_ipv4_hdr *)(eth + 1);
    uint16_t hl = rte_ipv4_hdr_len(ip);        /* 由封包內容決定，不可信任 */
    if (hl < sizeof(*ip) || rte_pktmbuf_data_len(m) < sizeof(*eth) + hl)
        return -3;

    return 0;
}
```

- 【實測】太短的封包、標頭長度欄位過大或過小，都會被拒絕；正常的標頭可以通過。
- 這裡用 `data_len`（單一區段的長度），不是 `pkt_len`（整個封包的長度）。封包由多個 mbuf 串成時，用 `pkt_len` 檢查會**誤以為資料都在第一段**，造成越界讀取。
- 範例沒有檢查總長度欄位、VLAN、分片與 checksum，實際使用要補上。

這類解析程式很適合做模糊測試，見 [模糊測試](Fuzzing-Methods-and-Tools.md)。

---

## 8. 和其他方案比較

【整理】【未驗證】

| | DPDK | XDP／AF_XDP | kernel 網路 |
|---|---|---|---|
| 位置 | user space，繞過 kernel | 在 kernel 驅動層處理，或轉交 user space | kernel 協定堆疊 |
| 效能 | 通常最高 | 高 | 一般 |
| CPU | 通常獨佔核心 | 可以依中斷執行 | 依負載 |
| 既有 Linux 工具 | 大多不能直接用 | 部分可用 | 都可用 |
| TCP 協定堆疊 | 沒有，要自行整合 | 放行的封包仍走 kernel | 完整 |
| 適合 | 專用網路設備、虛擬網路功能 | 過濾、DDoS 防護、負載平衡 | 一般伺服器 |

【官方】兩者也可以搭配：DPDK 有 AF_XDP 的驅動，網卡不必交出給 VFIO。

【建議】先問三件事：

1. kernel 網路或 XDP 真的不夠快嗎？先測量再決定。
2. 能不能長期撥出專用的核心與記憶體？小型設備負擔較重。
3. 團隊能不能自己維護過濾、除錯與管理流量的部分？

---

## 9. 限制

- **沒有使用真實網卡**，DMA、RSS 硬體、VFIO 與 NUMA 的行為都沒有實測。
- **實測使用虛擬網卡**（`net_null` 與 `net_ring`），以 `--no-huge` 執行，只驗證程式邏輯。表中的數字**不是效能**。
- **沒有測量記憶體配置的延遲**，也沒有使用 hugepage；第 2.2 節的 TLB 與碎片化說明來自文件。
- **RSS 與 NAT 的結果都是軟體模擬**：用 `rte_softrss()` 計算隨機產生的連線，沒有用網卡驗證，也沒有模擬埠號用完的情況。
- **exception path 只用 TAP 測過互通**，沒有測量效能；virtio-user 與硬體分流沒有實測。第 5.2 節的出錯情況、保護做法與第 6 節的除錯順序沒有官方依據。
- **mbuf 的行為以單一核心測試**，預設的編譯設定；除錯版本沒有重新編譯，其效果沒有實測。
- 第 3.2 與第 7 節的程式碼是測試程式的節錄，不是完整的程式。
- 沒有涵蓋：rte_flow、硬體卸載、加密、SR-IOV、eventdev。

---

## 10. 參考

**【官方】DPDK 23.11 文件**（以套件內的同版本文件閱讀，下列網址沒有開啟）

- [Poll Mode Driver](https://doc.dpdk.org/guides-23.11/prog_guide/poll_mode_drv.html)
- [Mbuf Library](https://doc.dpdk.org/guides-23.11/prog_guide/mbuf_lib.html)
- [Mempool Library](https://doc.dpdk.org/guides-23.11/prog_guide/mempool_lib.html)
- [Ring Library](https://doc.dpdk.org/guides-23.11/prog_guide/ring_lib.html)
- [Toeplitz Hash Library（含 Predictable RSS）](https://doc.dpdk.org/guides-23.11/prog_guide/toeplitz_hash_lib.html)
- [Environment Abstraction Layer](https://doc.dpdk.org/guides-23.11/prog_guide/env_abstraction_layer.html)
- [System Requirements（hugepage 設定）](https://doc.dpdk.org/guides-23.11/linux_gsg/sys_reqs.html)
- [Linux Drivers](https://doc.dpdk.org/guides-23.11/linux_gsg/linux_drivers.html)
- [Virtio_user as Exception Path](https://doc.dpdk.org/guides-23.11/howto/virtio_user_as_exception_path.html)
- [Tun/Tap Poll Mode Driver](https://doc.dpdk.org/guides-23.11/nics/tap.html)
- [Flow Bifurcation](https://doc.dpdk.org/guides-23.11/howto/flow_bifurcation.html)
- [Power Management](https://doc.dpdk.org/guides-23.11/prog_guide/power_man.html)
- [Release 23.11](https://doc.dpdk.org/guides-23.11/rel_notes/release_23_11.html)

**本筆記庫**

- [Nginx 架構總覽](Nginx-Arch.md)：反向代理與網頁伺服器的運作原理
- [網路安全檢查](Network-Security-Checklist.md)：核心原則、CWE Top 25 與 OWASP Top 10
- [CWE Top 25 的 MR 審查](CWE-Top25-Review-Process.md)：合併程式碼之前的審查流程
- [模糊測試](Fuzzing-Methods-and-Tools.md)：找記憶體越界與異常輸入的問題
- [嵌入式 Linux 安全檢查](Embedded-Linux-Security-Checklist.md)：檢查項目、出貨清單與檢測工具
- [Linux Audit 與 SELinux](Linux-Audit.md)：設備上的監控、反應與阻擋
- [ARTEX 防守筆記](ARTEX-Defense.md)：AI 自動化攻擊的偵測與防禦
- [用 Nmap 與 ZAP 檢查自家網路設備](Nmap-ZAP-Check.md)：從外部掃描與測試網頁介面
- [發版安全檢查流程](Release-Security-Process.md)：何時檢查、發版門檻與紀錄

# Nginx 架構總覽：行程、事件、請求處理與反向代理

> 資料日期：2026-12-18  
> 資料來源：nginx.org 文件的**原始檔**（GitHub `nginx/nginx.org` 的 `main` 分支，`xml/en/docs/` 下的 XML）。**nginx.org 網站本身在撰寫時連不上**，所以讀到的不是渲染後的頁面，措辭可能和線上版略有不同；版本與預設值請以你使用的版本的官方文件為準。  
> 讀法：**【官方】** 取自上述文件原始檔（短引文，英文原文）；**【整理】** 是我的歸納；**【推論】** 是我的類推；**【建議】** 是我的設計建議，沒有實測；**【未驗證】** 是我憑一般理解寫的，沒有查證。  
> ⚠️ 本文是整理，**沒有實測**，沒有安裝或執行過 Nginx；TLS、HTTP/2、stream 與 mail 模組、Nginx Plus 的功能本次沒有涵蓋。

## 先看結論

- **一個 master 加多個 worker**：master 讀取並檢查設定、維護 worker，只回應訊號，不做 I/O；真正處理請求的是 worker（第 2 節）。
- **事件驅動**：每個 worker 以事件迴圈處理很多連線；Linux 上用 epoll，通常不用自己指定（第 3 節）。
- **請求怎麼找到處理它的設定**：先依 `listen` 的位址與埠、再依 `Host` 對 `server_name` 選 server，找不到用預設 server；再選 location：先找最具體的前綴，再依序比對正規表示式，第一個符合就採用（第 5 節）。
- **請求依序通過 11 個 phase**，模組在 phase 上註冊 handler（第 5 節）。
- **反向代理**：location 裡用 `proxy_pass` 轉給後端；多台後端用 `upstream`，預設 round-robin（第 6 節）。
- **快取**：`proxy_cache_path` 定義快取，`proxy_cache` 在 location 啟用；有 cache manager 與 cache loader 兩個特殊行程（第 7 節）。
- **嵌入式選型**：「嵌入式都用 nginx」不準確，資源很受限的設備常見更輕量的伺服器。nginx 的優勢是事件驅動、反向代理與快取；官方設定頁面沒有列出 CGI 模組，需要 CGI 時要另接 FastCGI。Apache 與其他伺服器的特性沒有查證（第 8 節）。
- **沒有涵蓋**：TLS、HTTP/2、stream 與 mail、Nginx Plus；各指令屬於哪個 context 也沒有逐一核對（第 9 節）。

---

## 1. 全覽：一張圖看架構

![Nginx 的行程模型：一個 master 行程負責讀取並檢查設定、維護 worker、只回應訊號、不做 I/O；多個 worker 行程以事件迴圈處理客戶端連線，Linux 上用 epoll，數量由 worker_processes 決定；reload 時先檢查新設定，通過才啟動新 worker 並請舊 worker 結束；有設定快取時另有 cache manager 與 cache loader；客戶端連到 worker，worker 再連到後端的 upstream](figures/nginx-arch-process.svg)

| 元件 | 做什麼 | 在哪一節 |
|---|---|---|
| **master** | 讀取並檢查設定、維護 worker、回應訊號 | 第 2 節 |
| **worker** | 處理客戶端連線與請求；每個 worker 一個事件迴圈 | 第 2、3 節 |
| **模組** | Nginx 的功能大多由模組提供，由設定檔的指令控制 | 第 4 節 |
| **設定** | server、location、upstream 等區塊決定請求怎麼處理 | 第 4、5 節 |
| **upstream** | 後端伺服器群與負載平衡 | 第 6 節 |
| **cache manager／loader** | 管理磁碟快取 | 第 7 節 |

---

## 2. 行程模型

### 2.1 master 與 worker

【官方】beginners_guide：

> nginx has one master process and several worker processes. … The main purpose of the master process is to read and evaluate configuration, and maintain worker processes. Worker processes do actual processing of requests.

【官方】development_guide 對 master 的描述是：「It does not perform any I/O and responds only to signals.」worker 則是「The worker process, which handles client connections.」，由 master 啟動，並回應 master 的訊號與頻道指令。

### 2.2 worker 的數量與連線上限

| 設定 | 官方說明 | 預設 |
|---|---|---|
| `worker_processes` | 「Defines the number of worker processes.」語法 `number \| auto` | `1` |
| `worker_connections`（events 區塊） | 「Sets the maximum number of simultaneous connections that can be opened by a worker process.」並說這個數字**包含所有連線**（例如與被代理伺服器的連線），不只是客戶端 | `512` |
| `use`（events 區塊） | 指定連線處理方法；「There is normally no need to specify it explicitly」，因為 nginx 預設會用最有效的方法 | 自動選擇 |

- 【官方】worker 數量的建議：「When one is in doubt, setting it to the number of available CPU cores would be a good start (the value "auto" will try to autodetect it).」
- 【推論】**同時連線的上限約為 `worker_processes` 乘以 `worker_connections`**；因為連線數也包含與後端的連線，當 Nginx 當反向代理時，能同時服務的客戶端會比這個數字少。官方只說了「包含與被代理伺服器的連線」，乘法與「客戶端會更少」是我的推論。
- 【建議】先用 `worker_processes auto`，再依壓力測試調整 `worker_connections`；實際數值要在你的環境測，不要只憑預設值。

### 2.3 重新載入設定（reload）

【官方】beginners_guide：master 收到重新載入的訊號後，「it checks the syntax validity of the new configuration file and tries to apply the configuration provided in it」，然後啟動新的 worker 並請舊的 worker 結束；如果新設定失敗，「the master process rolls back the changes and continues to work with the old configuration」。

【整理】所以 reload 通常不會中斷服務：新設定有問題時，舊設定繼續跑。

### 2.4 listen socket 與 binary 升級

- 【官方】development_guide：listen socket 依 listening 物件建立（「Listen sockets are created based on the listening objects.」）；目前的 cycle 由 worker 在啟動時繼承（「inherited by nginx workers as they start」）。
- 【官方】binary 升級時，「The master process starts a new nginx binary and passes in a list of all listen sockets to its init cycle.」
- 【未驗證】一般理解是 master 在啟動時建立 listen socket、worker 繼承它們；上面三句是我讀到的原文，**沒有任何一句逐字說「master 綁定 socket」**，這個說法我沒有逐字確認。
- 文件原始檔裡**沒有出現** `accept_mutex` 與 `reuseport`；`accept_mutex` 的官方說明見 2.6（來自 nginx.org 渲染頁面），`reuseport` 只在該說明裡被提到，本文不展開。

### 2.5 快取相關的特殊行程

【官方】proxy_cache_path：「The special "cache manager" process monitors the maximum cache size set by the max_size parameter」；「A minute after the start the special "cache loader" process is activated. It loads information about previously cached data stored on file system into a cache zone.」（見第 7 節）。

### 2.6 同時連線數怎麼估算

![Nginx 怎麼同時撐很多連線：很多客戶端同時連進來，由多個 worker 行程分攤；每個 worker 以事件迴圈處理連線，Linux 上用 epoll，連線額度由 worker_connections 決定，預設 512，且包含與後端的連線（官方）；同時連線上限約為 worker_processes 乘以 worker_connections（推論），不能超過檔案數上限，可用 worker_rlimit_nofile 調整（官方）；示意算式 4 乘 512 等於 2,048 條，不是實測；反向代理時一個客戶端通常佔兩條連線（推論），所以能服務的客戶端約為額度的一半；風險是 worker 被阻塞時，同一個 worker 上的連線都會變慢](figures/nginx-arch-concurrency.svg)

【官方】ngx_core_module（2026-12-18 讀取的 nginx.org 渲染頁面）：

| 指令 | 官方說明（重點） | 預設 | context |
|---|---|---|---|
| `worker_connections` | 每個 worker 可同時開啟的連線上限；這個數字「includes all connections (e.g. connections with proxied servers, among others), not only connections with clients」 | `512` | `events` |
| `worker_rlimit_nofile` | 調整 worker 可開啟檔案數的上限（RLIMIT_NOFILE），可「without restarting the main process」 | 無 | `main` |
| `worker_processes` | 最佳值取決於 CPU 核心數、存放資料的硬碟數量與負載型態；有疑問時從核心數開始（`auto`） | `1` | `main` |
| `accept_mutex` | 開啟時 worker 輪流接受新連線；關閉時所有 worker 都會被通知，新連線量低時有些 worker 可能「waste system resources」。支援 `EPOLLEXCLUSIVE` 的系統或使用 `reuseport` 時不需要開；1.11.3 以前預設為 `on` | `off` | `events` |
| `multi_accept` | 關閉時 worker 一次接受一條新連線；開啟時一次接受所有等待中的新連線 | `off` | `events` |

【官方】`worker_connections` 頁面還寫明：實際同時連線數「cannot exceed the current limit on the maximum number of open files」，這個限制可由 `worker_rlimit_nofile` 調整。

**估算方式**

- 【推論】同時連線的上限約為 `worker_processes × worker_connections`，**而且受檔案數上限限制**（官方只寫了後者，乘法是我的推論）。
- 【推論】當反向代理時，一個客戶端通常同時佔用「客戶端到 Nginx」與「Nginx 到後端」兩條連線，所以能同時服務的客戶端數大約是連線額度的一半。官方只說了連線數「包含與被代理伺服器的連線」，「一半」是我的類推。
- **示意（不是實測）**：預設值下 4 個 worker 只有約 4 × 512 = 2,048 條連線；若要同時服務約 2 萬個客戶端並反向代理，需要約 4 萬條連線額度，例如 4 個 worker 各 10,000，同時要確認檔案數上限也不低於這個數字。

**連線數以外的瓶頸**

- 【官方】事件迴圈由同一個 worker 上的所有連線共用，開發指南要求用「asynchronous interface」且「don't block whole process」的函式庫（見第 3 節）。【推論】worker 一旦被阻塞，同一個 worker 上的連線都會被拖慢。
- 【未驗證】每條連線都高頻傳資料、做 TLS 或壓縮時，瓶頸會變成 CPU 與頻寬；反向代理時，後端的處理能力與連線池也會限制實際吞吐。本次沒有查證這幾項。
- **連線數不等於應用程式的登入 session 數**：Nginx 的上限是連線；後端應用有多少 session 是另一件事。

【建議】實際能撐多少連線，要在自己的環境做壓力測試；本文沒有實測，上面的數字只是估算方式的示意。

---

## 3. 事件驅動的運作

【官方】beginners_guide：「nginx employs event-based model and OS-dependent mechanisms to efficiently distribute requests among worker processes.」

【官方】events 文件：在支援多種方法的平台上，nginx 通常會自動選最有效的；Linux 上是「epoll — efficient method used on Linux 2.6+」。

【官方】development_guide 對事件機制的描述：

| 項目 | 原文 |
|---|---|
| 事件物件 | 「Event object ngx_event_t in nginx provides a mechanism for notification that a specific event has occurred.」 |
| I/O 事件 | 「All such events operate in Edge-Triggered mode」 |
| 計時器 | 「An event can be set to send a notification when a timeout expires.」 |
| 延後處理的事件 | 「An event can be posted which means that its handler will be called at some point later within the current event loop iteration.」 |
| 事件迴圈 | 「The nginx event loop … is called repeatedly until the process exits.」 |
| Linux 的實作 | 「For Linux, the ngx_epoll_process_events() handler」 |

事件迴圈的階段（逐字摘要）：處理 I/O 事件（呼叫該事件通知方法對應的 handler）、處理逾時的計時器（`ngx_event_expire_timers()`）、處理延後的事件（`ngx_event_process_posted()`）。

【官方】開發指南也提醒，不要在 worker 裡用會阻塞的函式庫：「Use only libraries that provide asynchronous interface and don't block whole process.」

【整理】**「非阻塞 I/O」這個字眼在我讀到的文件裡沒有出現**；我把上面的描述（事件通知、不阻塞整個行程的非同步介面）整理成「事件驅動、非阻塞」，那是我的歸納，不是原文用語。

**記憶體**：【官方】「Most nginx allocations are done in pools.」「Memory allocated in an nginx pool is freed automatically when the pool is destroyed.」（pool 是請求或連線生命週期內配置記憶體的方式；細節本次沒有展開。）

---

## 4. 模組與設定結構

![Nginx 設定的層級示意：最外層 main 放 worker_processes；events 區塊放 worker_connections 與 use；http 區塊放 proxy_cache_path，裡面有 upstream 區塊與 server 區塊；server 用 listen 與 server_name，裡面有 location 區塊，location 裡可以設 proxy_pass 與 proxy_cache；這是示意圖，只有 worker_connections 屬於 events 是逐字確認，其餘歸屬請以官方指令頁面的 Context 為準](figures/nginx-arch-config.svg)

### 4.1 模組

- 【官方】development_guide：「Modules are the building blocks of nginx, and most of its functionality is」由模組實作；HTTP、stream、mail 與 event 模組也屬於核心模組。
- 【官方】模組類型常數：`NGX_CORE_MODULE`、`NGX_EVENT_MODULE`、`NGX_HTTP_MODULE`、`NGX_MAIL_MODULE`、`NGX_STREAM_MODULE`。
- 【官方】原始碼的目錄中，`event` 是事件核心，另有 `mail`、`stream` 等；Linux 的事件通知模組有 epoll 等（目錄說明：「Event notification modules: epoll, kqueue, select etc.」）。

### 4.2 設定的層級（示意）

- 【整理】設定檔由指令與區塊組成：最外層是 main，裡面有 `events`、`http` 等區塊；`http` 裡有 `upstream` 與 `server`，`server` 裡有 `location`。
- 【官方】本次逐字確認的歸屬只有一項：`worker_connections` 屬於 `events` 區塊。
- 【未驗證】其他指令（`proxy_cache_path`、`listen`、`server_name`、`proxy_pass` 等）屬於哪個 context，是我對 nginx 設定的一般理解，**本次沒有逐一核對**，請以官方各指令頁面的 Context 欄為準。圖 3 是示意。

---

## 5. 請求怎麼被處理

![一個 HTTP 請求的處理順序：先依 listen 的位址與埠、再依 Host 對 server_name 選出 server，找不到用預設 server；選 location 時先找最具體的前綴，再依設定檔順序比對正規表示式，第一個符合就採用，都不符合用先前的前綴；然後請求依序通過 11 個 phase，從 POST_READ 到 LOG；模組可在大部分 phase 註冊 handler，FIND_CONFIG、POST_REWRITE、POST_ACCESS 不行；location 裡有 proxy_pass 就轉給後端](figures/nginx-arch-request.svg)

### 5.1 選 server

【官方】request_processing：

> nginx first decides which server should process the request. … nginx first tests the IP address and port of the request against the listen directives of the server blocks. It then tests the Host header field of the request against the server_name entries of the server blocks that matched the IP address and port.

- 找不到：「If the server name is not found, the request will be processed by the default server.」
- 預設 server 可用 `listen` 的 `default_server` 參數指定；「the default server is a property of the listen port and not of the server name」。

### 5.2 選 location

【官方】request_processing：

1. 「nginx first searches for the most specific prefix location given by literal strings regardless of the listed order.」
2. 「Then nginx checks locations given by regular expression in the order listed in the configuration file. The first matching expression stops the search and nginx will use this location.」
3. 「If no regular expression matches a request, then nginx uses the most specific prefix location found earlier.」

【整理】所以前綴 location 看「最具體」，與設定檔順序無關；正規表示式 location 看設定檔順序，第一個符合就停。

【官方】上面三步是 request_processing 的簡化說法。`ngx_http_core_module` 的 `location` 頁面把順序寫得更完整：正規表示式都不符合時，會再依設定檔順序檢查 **predicate location**（頁面標示 1.31.5 加入），都不符合才用先前記住的前綴；另外還有 `=`、`^~` 等修飾符會改變流程。完整說明見 5.2.1。

### 5.2.1 location 的修飾符與完整比對順序

【官方】ngx_http_core_module（`location` 指令頁面，2026-12-18 讀取的 nginx.org 渲染頁面）。語法：`location [ = | ~ | ~* | ^~ ] uri { ... }`、`location $variable { ... }`、`location @name { ... }`；context 為 `server`、`location`。

**比對的對象**：「The matching is performed against a normalized URI」——先解碼 `%XX`、處理相對路徑 `.` 與 `..`，並把連續的斜線壓成一個。

**三種寫法與修飾符**

| 寫法 | 官方說明（重點） |
|---|---|
| 前綴字串（無修飾符） | 以前綴字串定義；符合時取「longest matching prefix」並先記住 |
| `~` | 正規表示式，區分大小寫（case-sensitive） |
| `~*` | 正規表示式，不區分大小寫（case-insensitive） |
| `^~` | 前綴字串；「If the longest matching prefix location has the "^~" modifier, then regular expressions and predicate locations are not checked.」 |
| `=` | 精確比對；「If an exact match is found, the search terminates.」這種 location 不能再包含巢狀 location |
| `$變數`（predicate） | 變數值「not empty and is not equal to "0"」就符合；頁面標示 1.31.5 加入 |
| `@名稱`（named） | 不用於一般請求，只用於轉址；不能巢狀，也不能包含巢狀 location |

**完整順序**（【官方】原文的整理，依序進行）：

1. 先檢查所有前綴 location，選出最長的符合者並**先記住**。
2. 若它帶 `^~`，到此為止，直接採用它。
3. 否則依設定檔順序檢查正規表示式，**第一個符合就採用**。
4. 都不符合時，依設定檔順序檢查 predicate location。
5. 仍沒有符合的，用第 1 步記住的前綴 location。

`=` 的精確比對在這之前就會結束搜尋；官方的說法是，若 `/` 請求很頻繁，寫 `location = /` 可以加快處理，因為「search terminates right after the first comparison」。

**官方範例**（逐字，設定內容為 configuration A 到 F 的占位）：

```nginx
location = / {
    [ configuration A ]
}

location / {
    [ configuration B ]
}

location /documents/ {
    [ configuration C ]
}

location ^~ /images/ {
    [ configuration D ]
}

location ~* \.(gif|jpg|jpeg)$ {
    [ configuration E ]
}

location $arg_pred {
    [ configuration F ]
}
```

| 請求 | 符合 | 原因（【整理】對照上面的順序） |
|---|---|---|
| `/` | A | `=` 精確比對，搜尋直接結束 |
| `/index.html` | B | 只有 `/` 前綴符合，沒有正規表示式或 predicate 符合 |
| `/documents/document.html` | C | 最長前綴是 `/documents/`，沒有正規表示式符合 |
| `/images/1.gif` | D | 最長前綴 `/images/` 帶 `^~`，不再檢查正規表示式（否則 E 會符合） |
| `/documents/1.jpg` | E | 最長前綴是 `/documents/`，但正規表示式 E 符合，所以蓋過前綴 |
| `/documents/index.html?pred=1` | F | 前綴 C 先記住，沒有正規表示式符合，predicate F 符合（`$arg_pred` 值為 `1`） |

**尾端斜線的特例**（【官方】）：前綴字串以 `/` 結尾，又由 `proxy_pass`、`fastcgi_pass`、`uwsgi_pass`、`scgi_pass`、`memcached_pass` 或 `grpc_pass` 處理時，對「去掉尾端斜線」的請求會回 **301** 並導向補上斜線的網址。官方的避免方式是再定義一個精確的 location：

```nginx
location /user/ {
    proxy_pass http://user.example.com;
}

location = /user {
    proxy_pass http://login.example.com;
}
```

【建議】正規表示式是「先寫先贏」，範圍較窄的寫在前面；要確認某個請求實際落到哪個 location，請在自己的環境測，本文沒有實測。

### 5.3 11 個 phase

【官方】development_guide（HTTP Phases）：「Each HTTP request passes through a sequence of phases.」phase 依序處理，到了該 phase 才呼叫它的 handler；模組可以在大部分 phase 註冊 handler（「Module-specific handlers can be registered in most phases」）。

| 順序 | Phase | 順序 | Phase |
|---|---|---|---|
| 1 | `NGX_HTTP_POST_READ_PHASE` | 7 | `NGX_HTTP_ACCESS_PHASE` |
| 2 | `NGX_HTTP_SERVER_REWRITE_PHASE` | 8 | `NGX_HTTP_POST_ACCESS_PHASE` |
| 3 | `NGX_HTTP_FIND_CONFIG_PHASE` | 9 | `NGX_HTTP_PRECONTENT_PHASE` |
| 4 | `NGX_HTTP_REWRITE_PHASE` | 10 | `NGX_HTTP_CONTENT_PHASE` |
| 5 | `NGX_HTTP_POST_REWRITE_PHASE` | 11 | `NGX_HTTP_LOG_PHASE` |
| 6 | `NGX_HTTP_PREACCESS_PHASE` | | |

- 【官方】`FIND_CONFIG`、`POST_REWRITE`、`POST_ACCESS` 這三個 phase：「No additional handlers can be registered at this phase.」
- 【官方】回應內容的過濾（filter）和 phase 是分開的機制：「Normally, modules register filters in their postconfiguration handlers.」
- 【未驗證】**location 是在哪個 phase 選出的、常見指令（如 `rewrite`、`allow`／`deny`、`try_files`）對應哪個 phase**，本次沒有逐字確認，所以不在表中配對。

---

## 6. 反向代理與負載平衡

【官方】beginners_guide 的反向代理例子：在 location 裡設 `proxy_pass`，參數是被代理伺服器的通訊協定、名稱與埠（例如 `http://localhost:8080`）。

【官方】upstream 的負載平衡方法（load_balancing 與 upstream 模組文件）：

| 方法 | 官方說明 |
|---|---|
| **round-robin**（預設） | 「When the load balancing method is not specifically configured, it defaults to round-robin.」upstream 模組寫的是「weighted round-robin」 |
| **least_conn** | 「a request is passed to the server with the least number of active connections, taking into account weights of servers」 |
| **ip_hash** | 「The method ensures that requests from the same client will always be passed to the same server except when this server is unavailable.」 |
| **hash** | 「the client-server mapping is based on the hashed key value」，可加 `consistent` 參數（ketama） |
| **random** | 「a request is passed to a randomly selected server, taking into account weights of servers」；可加 `two` 參數，預設用 `least_conn` 決勝 |

- load_balancing 頁面只列 round-robin、least-connected、ip-hash，另外還有 `least_time`；**`least_time` 是否為商業版功能，我沒有核對**（【未驗證】）。
- 【整理】`ip_hash` 與 `hash` 讓同一個客戶端（或同一個鍵）傾向落到同一台後端，適合需要「黏著」的情況；代價是後端數量變動時對應會改變（`consistent` 可降低影響）。這段說明是我的歸納。
- 【建議】先用預設的 round-robin，有明確需求（連線數差異大、需要黏著）才換方法，並在你的環境測。

---

## 7. 快取

【官方】proxy_cache 與 proxy_cache_path：

- `proxy_cache`：「Defines a shared memory zone used for caching.」預設 `off`。
- `proxy_cache_path`：「Sets the path and other parameters of a cache.」必須有 `keys_zone=名稱:大小`。
- 官方文件的 `proxy_cache_path` 範例是下面這一行；`proxy_cache` 要放在有 `proxy_pass` 的 location 裡。第二段是我依官方說明組合的**示意**，不是逐字的官方範例（區域名稱與後端位址是假設的）：

```nginx
proxy_cache_path /data/nginx/cache levels=1:2 keys_zone=one:10m;
```

```nginx
location / {
    proxy_cache one;
    proxy_pass  http://backend;
}
```

- 【官方】兩個特殊行程：cache manager 監控 `max_size` 設定的快取大小上限；cache loader 在啟動一分鐘後啟動，把檔案系統上先前快取資料的資訊載入快取區。
- 【整理】快取區（`keys_zone`）是共享記憶體，放快取的索引；快取內容放在磁碟路徑。這段說明是我對官方「shared memory zone」與「path」兩句話的歸納。
- 【建議】快取要明確決定「什麼可以快取、多久失效」；本文沒有展開失效與清除（`proxy_cache_purge` 等）。

---

## 8. 嵌入式選型：nginx 與其他網頁伺服器

【整理】這一節回答一個常見的說法：「嵌入式系統都用 nginx，不用 Apache」。先更正前提，再比較。**nginx 一側**的幾項事實查過 nginx.org 官方頁面（2026-12-18 讀取）；**Apache、lighttpd、uhttpd、BusyBox httpd 一側沒有查證**（這個環境連不到它們的官方網站），一律標【未驗證】。沒有統計，沒有實測。

![嵌入式設備選網頁伺服器的選型流程（示意）：先問 RAM 與 flash 是否非常小，是的話優先看 BusyBox httpd、uhttpd、lighttpd 這類更輕量的伺服器，nginx 對最小的設備可能偏大（未驗證）；否則問是否需要 CGI，需要就選直接支援 CGI 的伺服器，nginx 官方設定頁面只列 FastCGI、uwsgi、SCGI 模組，需另接 FastCGI 等；否則問是否需要反向代理、快取或很多連線，需要的話 nginx 是合理的選擇，仍要看 RAM 與 flash 夠不夠；都不是的話 nginx 或其他輕量伺服器都可以，看團隊熟悉度與維護成本；所有判斷門檻都是示意，只有 nginx 的授權、可裁減模組與 FastCGI 模組查過官方頁面](figures/nginx-arch-embedded.svg)

### 8.1 先更正前提

- 【未驗證】「嵌入式都用 nginx」不準確。資源很受限的設備，常見的是更輕量的伺服器，例如 BusyBox httpd、uhttpd（OpenWrt 的預設）、lighttpd、Boa、mini_httpd、GoAhead，或廠商自製。
- 【未驗證】nginx 比較常出現在資源較充裕的設備，例如網通閘道、NAS、IoT gateway、邊緣設備。這是我的一般理解，**沒有統計數據**。

### 8.2 比較表

| 維度 | nginx | Apache | lighttpd、uhttpd、BusyBox httpd |
|---|---|---|---|
| **記憶體模型** | 【官方】事件驅動，每個 worker 一個事件迴圈（第 3 節） | 【未驗證】傳統的 prefork、worker 模式每條連線佔一個行程或執行緒；2.4 另有 event 模式，差距已比早期小 | 【未驗證】一般認為較輕量，各有取捨，沒有逐一查證 |
| **CGI** | 【官方】`configure` 頁面只列出 FastCGI、uwsgi、SCGI 的模組，**沒有列出 CGI 模組**（官方沒有明說「不支援 CGI」，這是我從模組清單的整理） | 【未驗證】有 CGI 相關模組 | 【未驗證】多半可直接支援 CGI |
| **反向代理與快取** | 【官方】`proxy_pass`、`upstream`、`proxy_cache`（第 6、7 節） | 【未驗證】有代理模組 | 【未驗證】功能不一，沒有查證 |
| **模組裁減** | 【官方】`configure` 頁面有一整排 `--without-http_*_module` 選項，可在編譯時關閉，例如 `--without-http_fastcgi_module`、`--without-http_gzip_module`、`--without-http_proxy_module` | 【未驗證】可選擇要載入的模組 | 【未驗證】沒有查證 |
| **授權** | 【官方】`LICENSE` 是 BSD 類條款（重新散布須保留版權聲明與免責聲明） | 【未驗證】Apache License 2.0 | 【未驗證】沒有查證 |

### 8.3 選型的考量

- 【建議】先問四件事：RAM 與 flash 有多大、是否需要 CGI（例如設定頁用 CGI 寫）、是否需要反向代理或快取或很多連線、團隊熟悉哪一個。圖中的門檻都是示意，本文沒有給數字。
- 【整理】nginx 的優勢主要來自第 3、6、7 節：事件驅動、反向代理與快取；它沒有 CGI 模組，需要 CGI 時要另接 FastCGI 等。
- 【未驗證】對最小的設備，nginx 可能偏大，輕量伺服器更合適；這點沒有量過體積。
- 【建議】決定之前，在目標硬體上實測 RAM 占用、flash 體積與延遲，本文沒有做。

### 8.4 本節的限制

- **沒有統計**：「哪個用得多」沒有任何數據支持。
- **只有 nginx 一側查過官方頁面**：授權、可裁減模組、FastCGI 與 CGI 的模組清單來自 `https://nginx.org/LICENSE`、`https://nginx.org/en/docs/configure.html` 與 `https://nginx.org/en/docs/http/ngx_http_fastcgi_module.html`。
- **其他伺服器的特性都是一般理解**，沒有查證版本差異；請以各自的官方文件為準。

---

## 9. 驗證說明與限制

- **沒有實測。** 我沒有安裝或執行過 Nginx，沒有驗證任何設定或數值。
- **來源是文件的原始檔，不是網站頁面**：`nginx.org` 在撰寫時連不上（DNS 無法解析），我讀的是 GitHub `nginx/nginx.org` `main` 分支的 XML；措辭與版本可能和線上版不同。
- **讀到的完整度**：beginners_guide、request_processing、events、load_balancing、ngx_core_module、ngx_http_upstream_module 完整讀到；development_guide（約 22 萬字元）以分段方式完整讀到；ngx_http_proxy_module 只有前約 4 萬字元逐字，其餘為摘要（`proxy_pass` 的詳細說明沒有逐字讀到，所以本文只引用 beginners_guide 的例子）。
- **5.2.1 的來源不同**：第 5.2.1 節來自 2026-12-18 讀取的 nginx.org 渲染後的 `ngx_http_core_module` 頁面（只讀了 `location` 一節），與全文其餘章節的 GitHub XML 來源不同；predicate location 標示為 1.31.5 加入，你的版本可能沒有。
- **2.6 的來源不同**：第 2.6 節的指令說明來自 2026-12-18 讀取的 nginx.org 渲染後的 `ngx_core_module` 頁面（只讀了 `worker_connections`、`worker_rlimit_nofile`、`worker_processes`、`accept_mutex`、`multi_accept` 等幾個指令），與全文其餘章節的 GitHub XML 來源不同；其中的估算與示意數字是我的推論，沒有實測。
- **圖 `nginx-arch-concurrency.svg`**：2.6 的概念與估算示意圖，只整理 2.6、第 2.2 節與第 3 節已有的內容；圖中「約 worker_processes × worker_connections」「一個客戶端佔兩條連線」「約為額度的一半」與 4 × 512 的算式都是【推論】或示意，不是實測。
- **第 8 節的來源與圖**：第 8 節 nginx 一側的事實來自 2026-12-18 讀取的 nginx.org 渲染頁面（`LICENSE`、`configure`、`ngx_http_fastcgi_module`，只看了授權文字、模組選項清單與模組簡介）；Apache、lighttpd、uhttpd、BusyBox httpd 的特性**沒有查證**。圖 `nginx-arch-embedded.svg` 是選型的示意流程，判斷門檻沒有數據，不是實測。
- **圖與 5.2.1 不一致**：圖 `nginx-arch-request.svg` 只畫了前綴與正規表示式兩步，**尚未包含** `=`、`^~` 修飾符與 predicate location，本次沒有改圖。
- **沒有查到的**：
  - master 是否「綁定」listen socket（只有 listen socket 的建立、cycle 繼承與 binary 升級的原文；見第 2.4 節）。
  - `accept_mutex`、`reuseport`（GitHub 原始檔沒有出現；`accept_mutex` 已在 2.6 補上官方頁面的說明，`reuseport` 仍未展開）。
  - 「non-blocking」字樣（沒有出現；第 3 節已標明是我的歸納）。
  - 各指令屬於哪個 context、location 在哪個 phase 選出、常見指令對應的 phase。
  - `least_time` 是否為商業版功能。
  - 第 8 節中 Apache、lighttpd、uhttpd、BusyBox httpd、Boa、mini_httpd、GoAhead 的特性與嵌入式設備的實際使用比例。
- **沒有涵蓋**：TLS／HTTPS、HTTP/2 與 HTTP/3、`stream` 與 `mail` 模組、Nginx Plus、效能調校的完整清單、日誌與監控、安全強化。
- **版本**：文件原始檔對應 `main` 分支；你使用的 Nginx 版本可能有差異。

---

## 10. 參考

**【官方】nginx.org 文件原始檔（GitHub `nginx/nginx.org`，`main` 分支）**

- `xml/en/docs/beginners_guide.xml`
- `xml/en/docs/http/request_processing.xml`
- `xml/en/docs/events.xml`
- `xml/en/docs/http/load_balancing.xml`
- `xml/en/docs/dev/development_guide.xml`
- `xml/en/docs/ngx_core_module.xml`
- `xml/en/docs/http/ngx_http_upstream_module.xml`
- `xml/en/docs/http/ngx_http_proxy_module.xml`（前約 4 萬字元逐字）

**【官方】nginx.org 渲染後的頁面（2026-12-18 讀取，補充 2.6、5.2.1、第 8 節）**

- `https://nginx.org/en/docs/ngx_core_module.html`（2.6）
- `https://nginx.org/en/docs/http/ngx_http_core_module.html`（5.2.1，只讀 `location` 一節）
- `https://nginx.org/en/docs/configure.html`（第 8 節）
- `https://nginx.org/en/docs/http/ngx_http_fastcgi_module.html`（第 8 節）
- `https://nginx.org/LICENSE`（第 8 節）

上面「文件原始檔」清單對應的其他網站頁面，撰寫時連不上，未開啟。

**本筆記庫**

- [網路安全檢查](Network-Security-Checklist.md)：核心原則、CWE Top 25 與 OWASP Top 10
- [CWE Top 25 的 MR 審查](CWE-Top25-Review-Process.md)：合併程式碼之前的審查流程
- [模糊測試](Fuzzing-Methods-and-Tools.md)：找記憶體越界與異常輸入的問題
- [嵌入式 Linux 安全檢查](Embedded-Linux-Security-Checklist.md)：檢查項目、出貨清單與檢測工具
- [Linux Audit 與 SELinux](Linux-Audit.md)：設備上的監控、反應與阻擋
- [ARTEX 防守筆記](ARTEX-Defense.md)：AI 自動化攻擊的偵測與防禦
- [用 Nmap 與 ZAP 檢查自家網路設備](Nmap-ZAP-Check.md)：從外部掃描與測試網頁介面
- [發版安全檢查流程](Release-Security-Process.md)：何時檢查、發版門檻與紀錄
- [DPDK](DPDK.md)：在 user space 高速收送封包的運作方式

# 模糊測試：方法、工具與怎麼選

> 資料日期：2026-12-21  
> 資料來源：fuzzing 的定義取自 cwe.mitre.org 的 CWE-416、122、20、79（2026-12-21 讀取，見 [網路安全檢查](Network-Security-Checklist.md) 第 4.5 節）；各工具取自它們的官方文件網站（aflplus.plus、llvm.org、clang.llvm.org、go.dev、google.github.io/oss-fuzz、rust-fuzz.github.io、boofuzz.readthedocs.io，2026-12-21 讀取）；版本與發佈日期取自 PyPI、crates.io、npm 的中繼資料。**沒有實測，沒有安裝或執行過任何一個工具。**  
> 讀法：**【官方】** 取自上述官方頁面（短引文，英文原文）；**【套件庫】** 取自套件庫的中繼資料；**【整理】** 是我的歸納；**【建議】** 是我的建議，沒有實測；**【未驗證】** 是我憑一般理解寫的，沒有查證。  
> ⚠️ 本文是整理，不含攻擊程式碼或針對特定系統的步驟。**模糊測試只對自己有權管理的系統進行，並事先取得授權。**

## 先看結論

- **模糊測試**是用大量多樣的輸入呼叫程式，找出當機、記憶體破壞或資源耗盡這類問題；官方標示它對記憶體安全類弱點（CWE-416、122）的效果為 High（第 1 節）。
- **方法**可依輸入怎麼產生分成八種：隨機、變異式、生成式、覆蓋率引導、結構感知、有狀態、定向、差異式（第 2 節）。
- **libFuzzer 官方已是維護模式**：原作者轉去做另一個引擎 Centipede，仍會修重要 bug，但不要期待大的新功能。很多教學仍把它當主力，要留意（第 3 節）。
- **各語言的路徑不同**：C／C++ 用 AFL++ 或 libFuzzer；Go 從 1.18 起內建；Rust 用 cargo-fuzz（目前只支援 libFuzzer）；網路協定可用 boofuzz（第 3、4 節）。
- **搭配 Sanitizer**：ASan 抓越界與釋放後使用，UBSan 抓未定義行為，MSan 抓未初始化，TSan 抓資料競爭；官方提醒這些工具只回報錯誤，不指出最初的原因（第 2.3 節）。
- **OSS-Fuzz 閉源專案不符合資格**，要自架 ClusterFuzz 或 ClusterFuzzLite（第 4.6 節）。
- **沒有涵蓋**：honggfuzz、syzkaller、Jazzer（Java）、Atheris、Centipede 的細節（官方文件在 GitHub，沒讀）；工具之間的效能比較；嵌入式設備上的實際可行性（第 9 節）。

---

## 1. 什麼是模糊測試

【官方】CWE-416、122 的 Detection Methods：

> Fuzz testing (fuzzing) is a powerful technique for generating large numbers of diverse inputs - either randomly or algorithmically - and dynamically invoking the code with those inputs. Even with random inputs, it is often capable of generating unexpected results such as crashes, memory corruption, or resource consumption. Fuzzing effectively produces repeatable test cases that clearly indicate bugs, which helps developers to diagnose the issues.

- 【官方】官方標示 fuzzing 對 CWE-416（釋放後使用）、CWE-122（堆積溢位）的效果為 **High**。
- 【官方】CWE-20（輸入驗證不當）的判讀方式：給軟體非預期的輸入時，它不該當掉或變得不穩定，而且應該產生**應用程式自己控制的錯誤訊息**；如果出現例外或直譯器產生的錯誤訊息，就代表輸入沒有在應用邏輯內被偵測與處理。
- 【官方】AddressSanitizer 這類工具需要特別構造的輸入（例如 fuzzer 產生的）才能走到有錯誤的程式碼，而且只回報錯誤狀況，不指出最初的錯誤原因（CWE-416、122）。
- 【整理】黑箱、灰箱、白箱的比較，以及閉源的程式為什麼擋不住模糊測試，見 [網路安全檢查](Network-Security-Checklist.md) 第 4.5 節。

---

## 2. 方法

### 2.1 依輸入怎麼產生

【整理】這個分類是我的歸納，官方只說輸入可以「randomly or algorithmically」產生；覆蓋率引導的描述取自 libFuzzer 與 Go 的官方文件。

| 方法 | 做法 | 特點 |
|---|---|---|
| **隨機** | 完全隨機的位元組 | 最簡單，但大多數輸入會被程式一開始就擋掉，很難走深 |
| **變異式（mutation）** | 拿一些正常的範例輸入，隨機改幾個位元組、刪除、複製、插入 | 只需要幾個範例檔案 |
| **生成式（generation）** | 依檔案格式或協定的規格自己組出輸入，再刻意放入異常值 | 能通過格式檢查走到更深，但要先寫好格式描述 |
| **覆蓋率引導（coverage-guided）** | 觀察程式執行了哪些程式碼，保留能走到新路徑的輸入，再繼續變異 | 目前最常用；libFuzzer、Go 都屬於這類（【官方】） |
| **結構感知（structure-aware）** | 理解輸入的結構，只在合法結構內變異 | 不容易產生一開始就被拒絕的輸入；libFuzzer 文件另有專門的說明頁（本文沒讀） |
| **有狀態（stateful）** | 針對多步驟對話的協定，依序送出一連串訊息，在不同階段變異 | 適合網路協定與連線流程 |
| **定向（directed）** | 讓輸入盡量走向某個特定的程式位置 | 用來驗證懷疑的地方 |
| **差異式（differential）** | 同一個輸入送給兩個實作，比對結果是否不同 | 能找到沒有當掉但行為不一致的錯誤 |

- 【官方】libFuzzer：「an in-process, coverage-guided, evolutionary fuzzing engine」，用 LLVM 的 SanitizerCoverage 插樁取得覆蓋率資訊。
- 【官方】Go：「Go fuzzing uses coverage guidance to intelligently walk through the code being fuzzed to find and report failures to the user.」

### 2.2 依測試的目標

【整理】

- **檔案解析器**：圖片、字型、壓縮檔、文件格式。
- **網路協定與服務**：從外面送封包或請求，屬於黑箱或灰箱。
- **函式庫介面（harness）**：寫一小段程式，把輸入餵給某個函式，這是最常見的做法。
- **命令列參數與環境變數**。
- **作業系統核心與系統呼叫**。
- **網頁應用與 API**：對欄位與參數送異常值；【官方】CWE-79 的黑箱測試屬於這類，效果標示為 Moderate。
- **嵌入式設備**：序列埠、更新檔格式、無線協定等；【未驗證】實際能測什麼要看設備。

### 2.3 怎麼判斷「出問題了」

【官方】clang.llvm.org 的各 Sanitizer 文件：

| 工具 | 偵測什麼（官方） | 官方標示的成本 |
|---|---|---|
| **AddressSanitizer（ASan）** | 堆積、堆疊、全域的越界存取；釋放後使用；返回後使用；離開範圍後使用；重複釋放與無效釋放；記憶體洩漏（實驗性） | 典型拖慢 2 倍；使用更多真實記憶體與堆疊（堆疊最多約 3 倍） |
| **UndefinedBehaviorSanitizer（UBSan）** | 陣列下標越界（邊界可靜態判斷時）、位移超出型別範圍、解參照未對齊或 NULL 指標、有號整數溢位、浮點轉換溢位等 | 「small runtime cost and no impact on address space layout or ABI」 |
| **MemorySanitizer（MSan）** | 使用未初始化的記憶體 | 典型拖慢 3 倍；真實記憶體 2 倍（含來源追蹤 3 倍）；不支援靜態連結 |
| **ThreadSanitizer（TSan）** | 資料競爭（data race） | 典型拖慢約 5 到 15 倍；記憶體約 5 到 10 倍 |

- 【官方】libFuzzer：通常搭配 ASan、UBSan，或兩者；MSan 的支援是實驗性的。
- 【整理】另外最基本的判斷是當機、卡住（逾時）與斷言失敗；沒有檢查工具的話，不會當掉的越界就看不出來。

### 2.4 輔助技巧

| 技巧 | 說明 | 來源 |
|---|---|---|
| **種子語料庫（corpus）** | 覆蓋率引導的 fuzzer 依賴範例輸入；最好有多樣的合法與不合法輸入 | 【官方】libFuzzer |
| **字典** | 給常見的關鍵字，讓變異更容易通過格式檢查 | 【官方】libFuzzer 的 `-dict` |
| **輸入縮小** | 在保留相同特徵的前提下縮小輸入 | 【官方】libFuzzer 的 `-reduce_inputs`；AFL++ 的 `afl-tmin`、`afl-cmin` |
| **可重複的測試案例** | fuzzing 會產生可重複的測試案例，有助於診斷 | 【官方】CWE-416、122 |
| **把當機的輸入留作回歸測試** | 之後每次變更都重跑 | 【建議】 |

---

## 3. 工具一覽

【官方】欄位來自各官方網站；【套件庫】欄位來自 PyPI、crates.io、npm。

| 工具 | 類型 | 目標 | 官方說明的重點 | 狀態 |
|---|---|---|---|---|
| **AFL++** | 覆蓋率引導的 fuzzer 框架 | 有原始碼的目標、僅有二進位檔、網路服務等 | AFL 的後繼；多種插樁模式、語料最小化工具 | 官網部分內容看起來較舊，目前版本【未驗證】 |
| **libFuzzer** | 行程內、覆蓋率引導的引擎 | 與 Clang 搭配的函式庫 | 實作 `LLVMFuzzerTestOneInput`，編譯加 `-fsanitize=fuzzer` | **官方：維護模式，原作者轉做 Centipede** |
| **Centipede** | 另一個 fuzzing 引擎 | — | 只知道 libFuzzer 文件提到它、OSS-Fuzz 支援它 | 細節【未驗證】 |
| **Go 內建 fuzzing** | 語言內建 | Go | 1.18 起；`go test -fuzz` | 官方文件 |
| **cargo-fuzz** | 呼叫 fuzzer 的指令 | Rust | 本身不是 fuzzer，目前只支援 libFuzzer | 【套件庫】0.13.2（2026-06-09） |
| **boofuzz** | 網路協定 fuzzing 框架 | 網路協定、序列埠、乙太網路層與 IP 層 | Sulley 的後繼；Python 函式庫 | 【套件庫】0.4.2（2023-10-06）；維護狀況【未驗證】 |
| **OSS-Fuzz** | 開源專案的持續 fuzzing 服務 | 多種語言 | 支援 libFuzzer、AFL++、Honggfuzz、Centipede | 閉源專案不符合資格 |
| **Sanitizer** | 檢查工具 | C／C++ | 見第 2.3 節 | 官方文件 |
| **Atheris** | 覆蓋率引導的 fuzzer | Python | 【套件庫】簡介：「A coverage-guided fuzzer for Python and Python extensions」 | 【套件庫】3.1.0（2026-06-17）；其餘【未驗證】 |
| **Jazzer.js** | fuzzer | JavaScript | 【套件庫】npm 套件 `@jazzer.js/core` | 【套件庫】4.0.0（2026-04-15）；其餘【未驗證】 |
| **honggfuzz** | fuzzer | C／C++ | 只知道 OSS-Fuzz 支援它 | 其餘【未驗證】；【套件庫】crates.io 有 Rust 的封裝 `honggfuzz` 0.5.63（2026-11-22） |
| **syzkaller、Jazzer（Java）** | — | 核心、Java | 官方文件在 GitHub，沒讀 | 全部【未驗證】 |

> 注意：npm 上名稱剛好是 `jazzer` 的套件是無關的別的東西，不是 Jazzer。

---

## 4. 工具細節

### 4.1 AFL++

- 【官方】「AFLplusplus is the daughter of the American Fuzzy Lop fuzzer … created initially to incorporate all the best features developed in the years for the fuzzers in the AFL family and not merged in AFL cause it is not updated since November 2017.」
- 【官方】框架內容：fuzzer 本體 `afl-fuzz`；原始碼插樁模組（LLVM mode、afl-as、GCC plugin）；二進位插樁模組（QEMU mode、Unicorn mode、QBDI mode）；語料最小化工具（`afl-tmin`、`afl-cmin`）；輔助函式庫。
- 【官方】文件頁列出可 fuzz 的目標：有原始碼的目標、僅有二進位檔、GUI 程式、函式庫、網路服務、非 Linux 平台。
- ⚠️ 官網 Features 頁寫「supports llvm up to version 11」、「QEMU 5.1」，**看起來是舊內容**，不能當作目前版本資訊。

### 4.2 libFuzzer

- 【官方】fuzz target 是一個接收位元組陣列的函式，官方的範例如下；它不依賴 libFuzzer，所以「possible and even desirable to use it with other fuzzing engines e.g. AFL and/or Radamsa」，libFuzzer 與 AFL 也可共用同一份語料庫：

```cpp
extern "C" int LLVMFuzzerTestOneInput(const uint8_t *Data, size_t Size) {
  DoSomethingInterestingWithMyAPI(Data, Size);
  return 0;  // Values other than 0 and -1 are reserved for future use.
}
```

- 【官方】編譯與連結時加 `-fsanitize=fuzzer`；需要與 Clang 版本相符；通常搭配 ASan、UBSan。
- 【官方】**狀態**：「The original authors of libFuzzer have stopped active work on it and switched to working on another fuzzing engine, Centipede. LibFuzzer is still fully supported in that important bugs will get fixed. However, please do not expect major new features or code reviews, other than for bug fixes.」
- 【整理】所以新專案選擇引擎時，不要只因為教學多就選 libFuzzer；但它仍可用，而且 cargo-fuzz 等工具建立在它之上。

### 4.3 Go 內建 fuzzing

- 【官方】「Go supports fuzzing in its standard toolchain beginning in Go 1.18. Native Go fuzz tests are supported by OSS-Fuzz.」
- 【官方】規則：函式名稱 `FuzzXxx` 且只接受 `*testing.F`；放在 `*_test.go`；每個 fuzz test 只能有一個 fuzz target；種子語料用 `(*testing.F).Add` 或 `testdata/fuzz` 目錄。
- 【官方】fuzz 參數只能是：`string`、`[]byte`、各種 `int`／`uint`、`float32`／`float64`、`bool`。
- 【官方】執行：預設 `go test` 當單元測試跑種子；`go test -fuzz=FuzzTestName` 才開始 fuzzing；`-fuzztime` 預設無限期；`-fuzzminimizetime` 預設 60 秒。
- 【官方】建議：fuzz target 要快且確定性，不要依賴全域狀態。

### 4.4 cargo-fuzz（Rust）

- 【官方】「cargo-fuzz is the recommended tool for fuzz testing Rust code. cargo-fuzz is itself not a fuzzer, but a tool to invoke a fuzzer. Currently, the only fuzzer it supports is libFuzzer (through the libfuzzer-sys crate)」
- 【套件庫】crates.io：`cargo-fuzz` 0.13.2、`libfuzzer-sys` 0.4.13（2026-06-04）、`arbitrary` 1.5.0（2026-10-06，簡介為「從非結構化資料產生結構化資料的 trait」）。
- 【整理】所以 Rust 的主要 fuzzing 路徑目前建立在處於維護模式的 libFuzzer 上。

### 4.5 boofuzz

- 【官方】「Boofuzz is a fork of and the successor to the venerable Sulley fuzzing framework … The goal: fuzz everything.」並說 Sulley「has fallen out of maintenance」。
- 【官方】功能：資料產生、儀器化（失敗偵測）、失敗後重置目標、記錄測試資料；內建支援序列埠、乙太網路層與 IP 層、UDP 廣播；測試結果可匯出 CSV；失敗偵測可擴充。
- 【官方】`pip install boofuzz`，是用來寫 fuzzer 腳本的 Python 函式庫；公開的協定函式庫（boofuzz-ftp、boofuzz-http）「not at all close to full protocol coverage」。
- 【套件庫】PyPI 最新版 0.4.2，發佈於 2023-10-06；授權 GPL-2.0-only。**距今較久，維護狀況未驗證。**

### 4.6 OSS-Fuzz

- 【官方】「OSS-Fuzz aims to make common open source software more secure and stable by combining modern fuzzing techniques with scalable, distributed execution.」
- 【官方】支援的引擎：libFuzzer、AFL++、Honggfuzz、Centipede，搭配 Sanitizer；另有 ClusterFuzz（分散式執行與回報工具）。
- 【官方】支援語言：C／C++、Rust、Go、Python、Java／JVM、JavaScript、Lua；支援 x86_64 與 i386 的建置。
- 【官方】收錄條件：開源專案，且要有「significant user base and/or be critical to the global IT infrastructure」。
- 【官方】**不符合資格的專案（例如閉源）可以自行架設 ClusterFuzz 或 ClusterFuzzLite。** ClusterFuzzLite 的細節【未驗證】。
- 【官方】歷史：2016 年因 Heartbleed 而推出。

---

## 5. 怎麼選

![模糊測試要用哪種工具的七個問題：一，有原始碼能重新編譯嗎，沒有就只能走二進位，AFL++ 有二進位模式（官方），或從網路介面黑箱測試；二，是 C 或 C++ 嗎，用 AFL++ 或 libFuzzer 搭配 ASan，libFuzzer 官方已是維護模式；三，是 Go 或 Rust 嗎，Go 1.18 起內建，Rust 用 cargo-fuzz；四，是網路協定或序列埠嗎，用 boofuzz；五，是 Python、Java、JavaScript 嗎，Atheris、Jazzer 等未驗證，OSS-Fuzz 支援這些語言；六，要持續執行嗎，開源且重要用 OSS-Fuzz，閉源自架 ClusterFuzz 或 ClusterFuzzLite；七，不論哪種都搭配 Sanitizer；除標示官方的，其餘是建議，沒有實測](figures/fuzzing-tool-choice.svg)

【建議】依你的情況：

| 情況 | 建議的組合 |
|---|---|
| 自己寫的 C／C++ 解析程式，有原始碼 | 覆蓋率引導的 fuzzer（AFL++ 或 libFuzzer）＋ ASan、UBSan，寫成 harness 放進 CI |
| Go 專案 | 直接用內建的 `go test -fuzz`，種子放 `testdata/fuzz` |
| Rust 專案 | cargo-fuzz；注意它建立在維護模式的 libFuzzer 上 |
| 只有執行檔、沒有原始碼 | AFL++ 的二進位模式（QEMU、Unicorn、QBDI，官方）；或從外部介面黑箱測試 |
| 網路服務或自訂協定 | boofuzz 或 AFL++ 的網路服務做法；有狀態的協定要設計多步驟 |
| 開源且重要的專案，要持續 fuzzing | OSS-Fuzz |
| 閉源，要持續 fuzzing | 自架 ClusterFuzz 或 ClusterFuzzLite |
| 網頁應用 | 黑箱測試工具加人工審查（CWE-79 官方標示 Moderate） |

---

## 6. 導入流程

【建議】

1. **選目標**：先挑處理外部輸入的程式碼，例如解析器、協定處理、檔案載入。
2. **寫 harness**：讓一個函式接收位元組並丟給目標；要快、確定性、不依賴全域狀態（Go 官方也這樣建議）。
3. **準備種子語料與字典**：多樣的合法與不合法輸入。
4. **加上檢查工具**：C／C++ 開 ASan 與 UBSan，視需要加 MSan、TSan。
5. **跑起來並監控**：觀察覆蓋率有沒有成長、是否卡在某處。
6. **處理發現**：縮小輸入、診斷原因（記得 ASan 只指出錯誤，不指出最初的原因）、修正、把輸入留作回歸測試。
7. **納入流程**：每次變更跑一小段，重要版本跑久一點；開源專案可考慮 OSS-Fuzz，閉源可自架。
8. **記錄**：目標、種子、跑的時間、發現與修正，下次延續。

---

## 7. 網路服務與嵌入式設備

- 【官方】AFL++ 的文件列出可處理「Binary-only」目標與「Network services」；原始碼插樁之外有 QEMU、Unicorn、QBDI 的二進位插樁模式。
- 【官方】boofuzz 內建序列埠、乙太網路層與 IP 層、UDP 廣播的支援，並提供失敗偵測與失敗後重置目標。
- 【未驗證】嵌入式設備常見的限制：記憶體與儲存空間小、沒有 ASan 的執行環境、不易重置。常見的做法是把解析程式碼抽出來在主機上用 fuzzer 測，或用模擬器執行；實際可行性要看設備，本文沒有查證。
- 【建議】對外的服務要監控異常當掉與重啟，並限制重試頻率（見 [網路安全檢查](Network-Security-Checklist.md) 第 5.3 節 A09）。

---

## 8. 安全與授權

- **只對自己有權管理的系統測試**，並事先取得書面授權；未經授權對他人的系統測試可能違法。
- 在隔離環境進行：fuzzing 可能讓服務當掉、產生大量資料或觸發副作用。
- 發現弱點要依負責任的方式通報與修補，不要公開未修補的細節。
- 本文不提供針對特定產品的攻擊程式碼或步驟。

---

## 9. 驗證說明與限制

- **沒有實測。** 我沒有安裝或執行過任何工具，沒有驗證任何指令或參數。
- **官方來源**（2026-12-21 讀取）：CWE-416、122、20、79 的 Detection Methods；aflplus.plus（首頁、Docs、Features）；llvm.org 的 LibFuzzer；clang.llvm.org 的 AddressSanitizer、UndefinedBehaviorSanitizer、MemorySanitizer、ThreadSanitizer；go.dev 的 Go Fuzzing；google.github.io 的 OSS-Fuzz 首頁與 Accepting New Projects；rust-fuzz.github.io 的 cargo-fuzz；boofuzz.readthedocs.io 的首頁。
- **官網內容可能較舊**：aflplus.plus 的 Features 頁寫的 LLVM、QEMU 版本看起來是舊的，所以 AFL++ 的目前版本與支援範圍未驗證。
- **版本與日期來自套件庫**，只反映套件發佈，不等於工具本身的最新狀態。
- **沒有讀的**：honggfuzz、syzkaller、Jazzer（Java）、Atheris、Centipede、ClusterFuzz、ClusterFuzzLite 的官方文件（在 GitHub，不在可讀範圍）；libFuzzer 文件的結構感知 fuzzing 細節。
- **沒有涵蓋**：工具之間的效能與找到漏洞數量的比較（網站上的「trophies」清單是各專案自述，沒有獨立驗證）；嵌入式設備上的實際可行性；硬體與韌體 fuzzing；符號執行與形式化方法。
- **第 2.1 的分類與第 5、6 節是我的整理與建議**，不是官方分類。
- **時效**：工具的狀態會變（例如 libFuzzer 目前是維護模式），請以官方最新說明為準。

---

## 10. 參考

**【官方】cwe.mitre.org（2026-12-21 讀取）**

- `https://cwe.mitre.org/data/definitions/416.html`、`122.html`、`20.html`、`79.html`（同一路徑）

**【官方】各工具的官方文件（2026-12-21 讀取）**

- AFL++：`https://aflplus.plus/`、`https://aflplus.plus/docs/`、`https://aflplus.plus/features/`
- libFuzzer：`https://llvm.org/docs/LibFuzzer.html`
- Sanitizer：`https://clang.llvm.org/docs/AddressSanitizer.html`、`UndefinedBehaviorSanitizer.html`、`MemorySanitizer.html`、`ThreadSanitizer.html`（同一路徑）
- Go：`https://go.dev/doc/security/fuzz/`
- OSS-Fuzz：`https://google.github.io/oss-fuzz/`、`https://google.github.io/oss-fuzz/getting-started/accepting-new-projects/`
- cargo-fuzz：`https://rust-fuzz.github.io/book/cargo-fuzz.html`
- boofuzz：`https://boofuzz.readthedocs.io/en/stable/`

**【套件庫】**

- PyPI：`boofuzz`、`atheris`；crates.io：`cargo-fuzz`、`libfuzzer-sys`、`arbitrary`、`honggfuzz`；npm：`@jazzer.js/core`

**本筆記庫**

- [網路安全檢查](Network-Security-Checklist.md)

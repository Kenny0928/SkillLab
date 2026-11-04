---
slug: vision-model-formats
type: concept
title: 影像辨識模型的檔案格式
lead: 同一個影像辨識模型，可以存成 .pt、ONNX、TFLite 等不同的檔案。這份講義說明這些格式差在哪裡、怎麼互相轉換、各自在哪種裝置上跑，以及載入來路不明的模型檔有什麼風險。
meta:
  範圍: 影像辨識（電腦視覺）的模型
  範例: yolo26n（Ultralytics 8.4）
  電腦: Windows、macOS、Linux，Python 3.13（uv）
badge: 初稿
updated: 2026-10
here: 影像辨識模型的檔案格式
next: [YOLO 模型家族](yolo.html)
---

## 模型檔裡存了什麼

> 「yolo26n.pt 和 yolo26n.onnx 是同一個模型嗎？」

是同一個模型，只是存法不同。拿來做推論的模型檔，最多包含三種內容：

| 內容 | 是什麼 | 例子 |
|---|---|---|
| 架構 | 影像進來之後依序做哪些運算 | 用卷積擷取邊緣和紋理、把中間結果放大或縮小、算出框和分數 |
| 權重 | 每個運算用到的數值，由訓練得到 | yolo26n 約 250 萬個數字 |
| 中繼資料 | 使用模型時需要知道的其他資訊 | 類別名稱、輸入大小、任務種類 |

訓練框架的格式（第 03 節）還可能多存一些**訓練狀態**，例如最佳化器的數值、訓練到第幾輪，接著訓練時才用得到。

不同格式存的內容不一樣。有的只存權重，載入時要另外有程式碼定義架構；有的把架構和權重都存起來，任何支援這個格式的程式都能直接執行。這個差別決定了檔案要搭配什麼軟體、能不能接著訓練、能不能放到手機或開發板上。

> [!NOTE]
> 這份講義只談影像辨識（電腦視覺）的模型。大型語言模型常見的 GGUF 等格式，原理相通，但工具和用法不同，不在這裡討論。

:::terms
- **架構（architecture）**：模型由哪些運算組成、運算之間怎麼連接。
- **權重（weights）**：架構中每個運算用到的數值，訓練就是在調整它們。
- **參數量（parameters）**：權重數值的總個數，常用來表示模型大小。
- **中繼資料（metadata）**：描述模型的附加資訊，例如類別名稱、輸入大小。
- **卷積（convolution）**：用一小格權重在影像上滑動計算，擷取邊緣、紋理這類局部特徵，是影像模型最主要的運算。
- **訓練狀態**：接著訓練才需要的資料，例如最佳化器（optimizer）的數值、目前的 epoch。
:::

## 總表

| 格式 | 副檔名 | 出自 | 存了什麼 | 用途 | 執行需要 |
|---|---|---|---|---|---|
| PyTorch | `.pt`、`.pth` | Meta（PyTorch） | 依程式而定，可能只有權重，也可能是整個物件 | 訓練、研究 | PyTorch，常常還要原本的程式碼 |
| safetensors | `.safetensors` | Hugging Face | 只有權重 | 分享權重 | 原本的程式碼和框架 |
| Keras | `.keras`（舊版 `.h5`） | Google（Keras） | 架構、權重、訓練設定 | 訓練 | TensorFlow 或 Keras |
| SavedModel | 資料夾 | Google（TensorFlow） | 架構、權重 | 訓練、伺服器部署 | TensorFlow |
| ONNX | `.onnx` | 多家公司共同制定 | 架構、權重、中繼資料 | 交換、部署 | ONNX Runtime 等，不需要 PyTorch |
| OpenVINO | `.xml`＋`.bin` | Intel | 架構（.xml）、權重（.bin） | 部署 | OpenVINO，Intel CPU 最快 |
| TensorRT | `.engine`（也叫 `.plan`） | NVIDIA | 針對某一種顯示卡最佳化後的模型 | 部署 | NVIDIA 顯示卡、Jetson |
| Core&nbsp;ML | `.mlpackage`（舊版 `.mlmodel`） | Apple | 架構、權重、中繼資料 | 部署 | iPhone、iPad、Mac |
| LiteRT（TFLite） | `.tflite` | Google | 架構、權重 | 部署 | Android、樹莓派、微控制器；電腦用 Python 的 ai-edge-litert 套件；瀏覽器用 LiteRT.js |
| TensorFlow.js | `model.json`＋`.bin` | Google | 架構（.json）、權重（.bin） | 部署 | 瀏覽器；2024 年後幾乎沒有更新 |
| NCNN | `.param`＋`.bin` | 騰訊 | 架構（.param）、權重（.bin） | 部署 | 手機、樹莓派 |

看副檔名就能大致判斷：由兩個檔案組成的格式，通常一個存架構、一個存權重，兩個要放在一起才能用。

- **TFLite 改名 LiteRT**：Google 在 2024 年 9 月改名，副檔名還是 .tflite，網路上兩個名字都會看到。
- **TensorFlow.js**：Google 現在主推在瀏覽器執行 .tflite 的 LiteRT.js。舊的網頁專案還能用 TensorFlow.js，新的專案優先考慮 LiteRT.js 或 ONNX Runtime Web。

## 訓練格式和部署格式

### 訓練格式

PyTorch、Keras、SavedModel 是**訓練框架**自己的格式。它們保留了接著訓練所需的一切，所以可以拿來繼續訓練（例如[從取樣到辨識](od-workflow.html#s5)說的遷移學習）。代價是執行時要裝整個框架，而且常常還需要定義模型的原始程式碼。在 macOS 上實測，裝好的 PyTorch 約 540&nbsp;MB；下面說的部署用執行環境 ONNX Runtime 只要約 76&nbsp;MB。

Ultralytics 的 .pt 把整個模型物件存進去，所以載入時一定要裝 ultralytics 套件。檔案裡除了模型，還有訓練設定（train_args）、訓練成績、最佳化器的欄位、版本、日期和授權，在[自己打開看看](#s8)可以親眼看到。

### 部署格式

部署格式只為了一件事：用訓練好的模型做推論，而且越快越好、依賴的軟體越少越好。它們通常：

- 不能接著訓練。
- 不需要 PyTorch 或 TensorFlow，只要一個體積小得多的**執行環境**（runtime），例如 ONNX Runtime。
- 會針對特定硬體最佳化，例如把幾個連續的運算合併成一個。常見的例子是把 BatchNorm 併進前一個卷積：BatchNorm 在訓練時幫助數值穩定，推論時它只是固定的乘法和加法，可以直接算進卷積的權重裡，運算和參數都變少。

有些部署格式綁得很死：TensorRT 的 .engine 預設只能在產生它的那一種顯示卡、同一版 TensorRT、同一種作業系統上執行，換一台電腦通常要重新產生。

### 轉換

各家格式之間很少直接互轉，最常見的做法是以 ONNX 當中間站：

:::diagram 格式轉換 {#convert}
左邊兩個來源：PyTorch（.pt）、TensorFlow／Keras。中間是 ONNX（.onnx），標「中間站」。右邊分出去五個目的地：TensorRT（NVIDIA 顯示卡）、OpenVINO（Intel CPU）、NCNN（手機、樹莓派）、ESP-DL（ESP32-S3、ESP32-P4）、ONNX Runtime（直接執行）。另外從 TensorFlow／Keras 直接拉一條箭頭到 LiteRT（.tflite），從 PyTorch 直接拉一條到 Core ML，表示有些格式有自己的轉換路線。箭頭上不寫字。
:::

ONNX 由 Microsoft 和 Facebook 在 2017 年發起，2019 年起由 Linux 基金會旗下的 LF AI & Data 管理，目的就是讓不同框架訓練的模型能互相交換。Ultralytics 匯出其他格式時，很多也是先轉成 ONNX 再往下轉。

轉換不一定成功，結果也不一定和原本完全一樣：

- **不支援的運算**：較新的模型用了某個運算，舊版的目標格式還沒有，轉換就會失敗。ONNX 用 **opset** 版本號表示支援到哪些運算。
- **數值差異**：不同的執行環境計算順序不同，再加上精度改變（下一節），信心度可能差一點點。
- **前後處理**：縮放影像、把模型的原始輸出整理成框，有時不在模型檔裡。用 Ultralytics 載入（`YOLO("yolo26n.onnx")`）時，套件會自動處理；直接用 ONNX Runtime 這類執行環境時，就要自己寫。

所以轉換完，要用同一批影像比較轉換前後的結果，確認框和信心度差不多，才拿去部署。

:::terms
- **訓練框架（framework）**：用來定義和訓練模型的軟體，例如 PyTorch、TensorFlow。
- **執行環境（runtime）**：只負責執行模型、做推論的軟體，例如 ONNX Runtime、LiteRT。
- **轉換（conversion）**：把模型從一種格式改存成另一種，也常稱為匯出（export）。
- **BatchNorm（batch normalization，批次正規化）**：把每一層輸出的數值調整到穩定範圍的運算，訓練時用來加快收斂。
- **opset**：ONNX 的運算版本號。版本越新，支援的運算越多，但舊的執行環境可能讀不了。
:::

## 精度與量化

權重是一大堆數字，每個數字用幾個位元（bit）存，叫**精度**。8 個位元是 1 個位元組（byte），所以 FP32 的每個數字佔 4 位元組：

| 精度 | 每個數字 | yolo26n 的權重約 | 說明 |
|---|---|---|---|
| FP32 | 4 位元組 | 10&nbsp;MB | 訓練時的標準精度 |
| FP16 | 2 位元組 | 5&nbsp;MB | 一半大小，結果幾乎一樣 |
| INT8 | 1 位元組 | 2.5&nbsp;MB | 整數，要經過量化 |

實際的檔案就是這樣：官方的 yolo26n.pt 用 FP16 存，約 5&nbsp;MB；匯出的 ONNX 預設用 FP32，約 10&nbsp;MB。

位元數越少，檔案越小、記憶體用得越少，在支援的硬體上也算得越快；代價是數字變得不那麼精確，準確度可能下降。

### 量化

把 FP32 的權重換成 INT8 這類整數，叫**量化**。FP16 只是少存幾位，INT8 則要決定「哪個範圍的小數對應到 −128 到 127」，這需要拿一批有代表性的影像跑過模型，統計每一層數值的範圍，這批影像叫**校正資料**。校正資料要像實際使用時的畫面，否則量化後的模型準確度會下降得比較多。

- 電腦和手機：FP32 或 FP16 就夠了，INT8 是為了更快。
- 微控制器：多半用 INT8，有些函式庫也支援 INT16。
- Edge TPU（Google Coral 的 USB 加速棒、擴充卡上的晶片）這類專門跑神經網路的晶片：只能跑全部量化成 INT8 的模型。

Ultralytics 匯出時用 `quantize=16`（FP16）或 `quantize=8`（INT8）指定精度；8.4.80 版以前的寫法是 `half=True`、`int8=True`。INT8 用 `data=` 指定的資料集設定檔裡的影像當校正資料；沒有指定時，會改用 Ultralytics 內建的小資料集 coco8。自己訓練的模型一定要指定自己的資料集，用不相干的影像校正，準確度可能明顯下降；量化完要再用測試集量一次。

:::terms
- **精度（precision）**：每個數字用多少位元存。這裡指數值精度，和評估指標的 Precision（精確率）是不同的東西。
- **FP32、FP16**：32 位元、16 位元的浮點數（有小數點的數字）。
- **INT8**：8 位元整數，範圍 −128 到 127。
- **量化（quantization）**：把權重和運算改用位元數較少的數字表示。
- **校正資料（calibration data）**：量化時用來統計數值範圍的一批影像。
:::

## 載入陌生模型的風險

> 「只是一個模型檔，打開會有什麼危險？」

要看是哪種格式。

### pickle：載入就是執行

PyTorch 的 .pt 預設用 Python 的 **pickle** 存。pickle 在讀檔時可以呼叫任何 Python 函式，所以有人可以做一個模型檔，載入的瞬間就在你的電腦上執行指令。載入陌生人的 .pt，和執行陌生人寫的程式一樣。

PyTorch 從 2.6 版（2025 年 1 月）起，`torch.load` 預設只允許讀出權重，遇到其他東西就報錯，這就是 `weights_only=True`。但很多套件為了載入完整的模型物件，會自己改回 `weights_only=False`，Ultralytics 也是：它的 .pt 存的是整個模型物件，只讀權重就載不進來。YOLO 權重的安全載法見 [YOLO 模型家族](yolo.html#s6)第 06 節。

### 比較安全的格式

- **safetensors**：Hugging Face 為了這個問題設計的格式，只存權重的數字和形狀，讀檔時不會執行任何程式。Hugging Face 上的影像模型大多已經提供 safetensors，例如 ViT、DETR、RT-DETR；Ultralytics 的 YOLO 則仍然只放 .pt。
- **ONNX、TFLite**：存的是運算步驟和數字，一般的執行環境不會在載入時執行任意程式。
- **Keras**：.keras 檔可以包含自訂的程式（Lambda 層，讓使用者在模型裡直接寫 Python 函式的一種層），`load_model` 的 `safe_mode` 預設開啟，會擋下它。Keras 3 只建議用 .keras，舊的 .h5 列為舊格式。

格式安全，不代表模型可靠：它可能是被刻意訓練成在特定情況下認錯，或者根本不是說明頁寫的那個模型。來源信不信得過，還是要自己判斷。

:::terms
- **pickle**：Python 內建的物件存檔格式，讀檔時可以執行程式。
- **safetensors**：只存張量數值的權重格式，讀檔不會執行程式。
- **張量（tensor）**：多維的數字陣列，權重就是一個個張量。
:::

## 微控制器上的模型

ESP32 這類微控制器沒有作業系統，記憶體只有幾百 KB 到幾 MB，跑模型的方式和電腦很不一樣：

- **模型編進韌體**：沒有檔案系統可以讀 .tflite 檔時，把模型檔的每個位元組寫成 C 語言（Arduino 用的語言）裡的一個大陣列，和程式一起編譯、燒進板子。
- **幾乎都是 INT8**：記憶體和運算能力都不夠跑浮點數的大模型。
- **模型要很小**：輸入影像常縮到 96×96 到 224×224，類別也只有幾類。

常見的兩條路：

| | TFLite Micro（LiteRT for Microcontrollers） | ESP-DL |
|---|---|---|
| 出自 | Google | 樂鑫（Espressif） |
| 模型來源 | .tflite（INT8） | ONNX 用樂鑫的量化工具 ESP-PPQ 量化，轉成 .espdl |
| ESP32 系列 | 樂鑫的移植版支援 ESP32、ESP32-S3、ESP32-C3、ESP32-P4 等 | 主力是 ESP32-S3、ESP32-P4；經典款 ESP32 也能跑，但沒有加速，官方訓練好的模型也不支援 |

小模型在經典款 ESP32 上還是跑得動。TFLite Micro 的人物偵測範例（96×96 灰階影像，只判斷「有沒有人」），樂鑫的數字是 ESP32 一張約 0.38 秒、ESP32-S3 約 0.05 秒。

但 ESP32-CAM 跑 YOLO 這種偵測模型就太慢了，實際的速度比較見 [YOLO 模型家族](yolo.html#s7)第 07 節。所以[微專題 02](monitor-esp32cam.html) 讓 ESP32-CAM 負責拍、電腦負責辨識。

:::terms
- **韌體（firmware）**：燒進微控制器的程式。
- **TFLite Micro**：在微控制器上執行 .tflite 模型的函式庫。
- **ESP-DL**：樂鑫為自家晶片做的深度學習函式庫。
:::

## 怎麼選

先問自己：要**接著訓練**，還是要**拿去用**？

| 目的或裝置 | 建議的格式 |
|---|---|
| 接著訓練、微調 | 原框架的格式：.pt、.keras |
| 自己的電腦，用 Ultralytics 寫程式 | 直接用 .pt 就好 |
| 給別人用、交作業、放到沒有 PyTorch 的電腦 | ONNX：跨平台，執行環境小，載入時不會執行程式 |
| Hugging Face 上分享 ViT、DETR 這類模型 | safetensors（YOLO 目前不用這個格式） |
| Intel CPU 的電腦，要更快 | OpenVINO |
| NVIDIA 顯示卡、Jetson | TensorRT，只在要部署的那台機器上產生，不適合分享給別人 |
| iPhone、iPad、Mac App | Core&nbsp;ML |
| Android 手機 | LiteRT（.tflite） |
| 瀏覽器 | LiteRT.js（.tflite）、ONNX Runtime Web（.onnx）；舊專案用 TensorFlow.js |
| 樹莓派 | NCNN 最快，用 Ultralytics 一樣是寫 Python；也可以用 ONNX 或 .tflite |
| 微控制器 | INT8 的 .tflite，或 ESP-DL |

### 怎麼匯出

YOLO 模型用 Ultralytics 匯出，`format=` 換成表上的格式名稱就好。指令和每種格式的名稱見 [YOLO 模型家族](yolo.html#s7)第 07 節：

```sh
uv run yolo export model=best.pt format=onnx
```

```py
# 寫在 Python 程式裡
from ultralytics import YOLO
YOLO("best.pt").export(format="onnx")
```

匯出的檔案會放在 best.pt 旁邊。

### Teachable Machine 匯出的選項

[影像辨識](vision.html#s5)講義介紹的 Teachable&nbsp;Machine，訓練完可以匯出這幾種：

| 選項 | 實際的格式 | 適合 |
|---|---|---|
| TensorFlow.js | model.json＋.bin | 放在網頁裡用 |
| TensorFlow | Keras 的 .h5，或 SavedModel | 在電腦上用 TensorFlow 執行 |
| TensorFlow Lite | .tflite，分成浮點數、量化、Edge TPU 三種 | 手機、樹莓派；電腦上也能用 ai-edge-litert 執行，不必裝整個 TensorFlow；量化版可以給微控制器 |

「Tiny Image」專案用 96×96 的灰階影像，可以匯出微控制器用的 TFLite Micro 模型。

## 自己打開看看

### 用 Netron 看架構

[Netron](https://netron.app) 是開源的模型檢視器。網頁版把模型檔拖進去，就能看到每一層運算怎麼連接、每個權重的形狀，以及輸入輸出的大小。從原始碼看，檔案是在瀏覽器裡讀取的，但官方沒有明文保證不上傳，有保密需求的模型可以改用下載版。

它支援 ONNX、TFLite、Keras、Core&nbsp;ML、OpenVINO、safetensors，也支援 ESP-DL 的 .espdl。PyTorch 的 .pt 只看得到模組的階層，看不到完整的運算流程；TensorRT 的 .engine 打不開。要看架構，先匯出成 ONNX 最清楚。

把 yolo26n.onnx 拖進去，可以看到：

- 最上面是輸入 images，形狀 `1×3×640×640`：一張影像、三個顏色通道、640×640 像素。
- 中間是一長串運算，最多的是 Conv（卷積）。
- 最下面是輸出 output0，形狀 `1×84×8400`：8400 個候選位置，每個位置 84 個數字，前 4 個是框，後 80 個是每一類的分數。從 8400 個候選裡挑出信心度夠高的框，是應用程式（或 Ultralytics）在模型之外做的事。
- 點最上面的模型名稱，可以看到 Ultralytics 寫進去的中繼資料：類別名稱、輸入大小、任務種類。

### 用程式比較 .pt 和 ONNX

model_peek.py 打開模型檔，印出裡面存了什麼。加上 `--export` 會先把 .pt 匯出成 ONNX，再把兩個並排比較：

```sh
uv add ultralytics onnx onnxruntime onnxslim
uv run model_peek.py yolo26n.pt --export
```

@code python/model_peek.py

```text
從 yolo26n.pt 匯出 ONNX……（要幾秒）

══ yolo26n.pt（PyTorch） ═════════════════════════════════
檔案大小  5.3 MB
最上層    dict，15 個 key：
          date, version, license, docs, epoch,
          best_fitness, model, ema, updates, optimizer,
          scaler, train_args, train_metrics,
          train_results, git
版本      Ultralytics 8.3.222
日期      2025-12-15
授權      AGPL-3.0
類別      80 個：person、bicycle、car、motorcycle …
權重      366 個張量，2,572,280 個參數
          合併 BatchNorm 後 2,408,932
資料型別  float16：2,572,280 個
訓練設定  imgsz=640  epochs=245  data=coco.yaml

══ yolo26n.onnx（ONNX） ══════════════════════════════════
檔案大小  9.5 MB
opset     18
輸入      images  [1, 3, 640, 640]  float32
輸出      output0  [1, 84, 8400]  float32
運算      368 個節點，最常見的 5 種：
          Conv 102、Mul 90、Sigmoid 88、Concat 23、Add 22
權重      223 個 initializer，2,450,938 個參數
資料型別  float32：2,450,938 個
          int64：29 個（形狀之類的小常數）
metadata  15 項（匯出的程式寫進去的）
  description  Ultralytics YOLO26n model trained on /home…
  author       Ultralytics
  date         2026-10-14T15:49:20.689031+08:00
  version      8.4.177
  license      AGPL-3.0 License (https://ultralytics.com/…
  docs         https://docs.ultralytics.com
  stride       32
  task         detect
  head         Detect
  batch        1
  imgsz        [640, 640]
  names        80 個：person、bicycle、car、motorcycle …
  args         {'data': None, 'batch': 1, 'fraction': 1.0…
  channels     3
  end2end      False

══ 對照 ══════════════════════════════════════════════════
            yolo26n.pt    yolo26n.onnx
大小        5.3 MB        9.5 MB
參數量      2,572,280     2,450,938
資料型別    float16       float32
類別名稱    有            有（metadata）
要 PyTorch  要            不用

參數量不同：匯出時把 BatchNorm 併進 Conv，數字變少；
ONNX 另外把每個格點的座標存成常數，所以比合併後多一點。
```

從輸出可以對照前面幾節：

- **.pt 不只存模型**：15 個 key 裡有最佳化器（optimizer）、訓練成績、訓練設定，這些是接著訓練才用得到的（第 03 節）。版本和日期是官方訓練這個模型的時候。
- **ONNX 只存推論要的東西**：運算（節點）、權重（initializer）、輸入輸出的形狀，加上中繼資料。metadata 的 date 是你匯出的時間，每個人跑出來都不一樣。
- **精度不同**：.pt 是 float16，ONNX 是 float32，所以參數差不多、檔案卻大了將近一倍（第 04 節）。
- **讀 ONNX 不需要 PyTorch**：model_peek.py 只看 .onnx 時，不會載入 PyTorch。
- **匯出時有最佳化**：BatchNorm 這種運算被合併進前一個卷積，參數量因此變少（第 03 節「部署格式」）。

> [!NOTE]
> 檔案大小用 1024 進位計算，和 Ultralytics 的訊息一致。macOS 的 Finder 用 1000 進位，會顯示 5.5&nbsp;MB 和 9.9&nbsp;MB。

## 名詞對照

| 名詞 | 英文 | 出現在 |
|---|---|---|
| 架構 | architecture | [01](#s1) |
| 權重、參數量 | weights、parameters | [01](#s1) |
| 中繼資料 | metadata | [01](#s1) |
| 卷積 | convolution | [01](#s1) |
| 訓練狀態 | training state | [01](#s1) |
| 訓練框架 | framework | [03](#s3) |
| 執行環境 | runtime | [03](#s3) |
| 轉換、匯出 | conversion、export | [03](#s3) |
| 批次正規化 | BatchNorm | [03](#s3) |
| opset | opset | [03](#s3) |
| 精度 | precision | [04](#s4) |
| 浮點數 | floating point（FP32、FP16） | [04](#s4) |
| 整數 | integer（INT8） | [04](#s4) |
| 量化 | quantization | [04](#s4) |
| 校正資料 | calibration data | [04](#s4) |
| pickle | pickle | [05](#s5) |
| 張量 | tensor | [05](#s5) |
| 韌體 | firmware | [06](#s6) |

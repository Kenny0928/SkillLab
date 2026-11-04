"""
模型檔偷看：打開 .pt 和 .onnx，看兩種格式各存了什麼
執行：uv run model_peek.py [模型檔 …] [--export]（在專案資料夾裡執行）
  模型檔    要看的檔案，用空白隔開（預設 yolo26n.pt；官方模型不存在時會自動下載）
            只看 .pt 和 .onnx，其他格式請用 Netron 網頁版（netron.app）打開
  --export  給的是 .pt、而同名的 .onnx 還沒有時，先匯出 ONNX，再兩個都看
看完 .pt 和 .onnx 各至少一個，最後會印一張對照表。
需要套件：ultralytics onnx（uv add ultralytics onnx）
          --export 另外要 onnxruntime onnxslim（uv add onnxruntime onnxslim）
"""

import argparse
import ast
import logging
import unicodedata
from collections import Counter
from pathlib import Path

LABEL = 10   # 左邊標籤欄的寬度（中文字算兩格）
WIDTH = 58   # 一行最多幾格，太長就截斷，貼進講義才不會折行


def width(text):
    """終端機裡的寬度：中文字佔兩格。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def clip(text, room):
    """超過 room 格就截斷，結尾加「…」。"""
    if width(text) <= room:
        return text
    while width(text) > room - 1:
        text = text[:-1]
    return text + "…"


def row(label, value=""):
    """一行「標籤  值」，標籤補空白對齊；值太長就截斷。"""
    print(label + " " * max(LABEL - width(label), 1) + clip(str(value), WIDTH - LABEL))


def more(value):
    """接續上一行的值，前面空出標籤欄。"""
    row("", value)


def title(text):
    print()
    head = f"══ {text} "
    print(head + "═" * (WIDTH - width(head)))


def size_mb(path):
    """檔案大小，和 Ultralytics 匯出時印的一樣用 1024 進位。"""
    return f"{path.stat().st_size / 1024 / 1024:.1f} MB"


def names_text(names):
    """類別名稱 {0: 'person', …} 寫成「80 個：person、bicycle …」，排得下幾個就列幾個。"""
    values = [str(v) for v in (names.values() if isinstance(names, dict) else names)]
    text = f"{len(values)} 個："
    for i, v in enumerate(values):
        if i and width(f"{text}、{v} …") > WIDTH - LABEL:
            return text + " …"
        text += ("、" if i else "") + v
    return text


def short_dtype(name):
    """torch.float16、FLOAT 這些寫法統一成 float16、float32。"""
    name = name.replace("torch.", "").lower()
    return {"float": "float32", "double": "float64"}.get(name, name)


def find_model(name):
    """檔案不存在時，官方模型自動下載；其他的回傳 None。"""
    path = Path(name)
    if path.exists():
        return path
    if path.suffix == ".pt" and path.parent == Path("."):
        from ultralytics.utils import downloads

        if path.name in downloads.GITHUB_ASSETS_NAMES:
            print(f"找不到 {name}，從 Ultralytics 下載……")
            return Path(downloads.attempt_download_asset(name))
    return None


def peek_pt(path):
    """讀 .pt，印出內容，回傳對照表要用的數字。"""
    import torch  # 只有 .pt 需要 PyTorch；讀 .onnx 完全不用

    title(f"{path.name}（PyTorch）")
    row("檔案大小", size_mb(path))

    # weights_only=False：照 pickle 記錄的內容把整個模型物件還原。
    # pickle 載入時可以執行檔案裡夾帶的程式，所以只對信得過的檔案這樣做，
    # 原因見講義「載入陌生模型的風險」一節。
    # pickle 裡記的是 Ultralytics 的類別，所以還要裝 ultralytics 才讀得出來。
    ckpt = torch.load(path, map_location="cpu", weights_only=False)

    # Ultralytics 存的是一個 dict；別人存的也可能直接是模型或 state_dict
    if isinstance(ckpt, dict):
        keys = list(ckpt)
        row("最上層", f"dict，{len(keys)} 個 key：")
        line = ""
        for k in keys:  # key 一個個排，排滿一行就換行
            if line and width(f"{line}, {k},") > WIDTH - LABEL:
                more(line + ",")
                line = ""
            line = f"{line}, {k}" if line else k
        more(line)
    else:
        row("最上層", type(ckpt).__name__)
        ckpt = {"model": ckpt}

    if "version" in ckpt:
        row("版本", f"Ultralytics {ckpt['version']}")
        row("日期", str(ckpt.get("date", "-"))[:10])
        row("授權", str(ckpt.get("license", "-")).split(" (")[0])  # 去掉括號裡的網址

    # 訓練中途的存檔，ema 是平滑過的權重，比 model 好；訓練完的檔案 ema 是 None
    # 都沒有的話，這個 dict 本身就是 state_dict（名稱對應張量）
    model = ckpt["ema"] if ckpt.get("ema") is not None else ckpt.get("model", ckpt)
    names = getattr(model, "names", None)
    row("類別", names_text(names) if names else "沒有存類別名稱")

    # 權重：模型物件用 parameters()；只存 state_dict 的話，裡面全是張量
    if isinstance(model, torch.nn.Module):
        tensors = list(model.parameters())
    elif isinstance(model, dict):
        tensors = [t for t in model.values() if torch.is_tensor(t)]
    else:
        tensors = []
    params = sum(t.numel() for t in tensors)
    dtypes = Counter()
    for t in tensors:
        dtypes[short_dtype(str(t.dtype))] += t.numel()
    row("權重", f"{len(tensors)} 個張量，{params:,} 個參數")

    fused = None
    if hasattr(model, "fuse"):
        # 官網表格和 ONNX 都是 Conv、BatchNorm 合併（fuse）之後的數字
        model.float().fuse(verbose=False)
        fused = sum(p.numel() for p in model.parameters())
        more(f"合併 BatchNorm 後 {fused:,}")
    for i, (dt, n) in enumerate(dtypes.most_common()):
        row("" if i else "資料型別", f"{dt}：{n:,} 個")

    args = ckpt.get("train_args") or {}
    if args:
        data = Path(str(args.get("data", "-"))).name  # 只留檔名，路徑太長
        row("訓練設定", f"imgsz={args.get('imgsz')}  epochs={args.get('epochs')}  data={data}")

    return {
        "大小": size_mb(path),
        "參數量": f"{params:,}",
        "資料型別": "、".join(dtypes) or "-",
        "類別名稱": "有" if names else "沒有",
        "要 PyTorch": "要",
    }


def peek_onnx(path):
    """讀 .onnx，印出內容，回傳對照表要用的數字。"""
    import onnx
    from onnx import TensorProto

    title(f"{path.name}（ONNX）")
    row("檔案大小", size_mb(path))
    model = onnx.load(path)
    graph = model.graph
    opset = next((o.version for o in model.opset_import if o.domain in ("", "ai.onnx")), "-")
    row("opset", opset)

    def shape(v):
        t = v.type.tensor_type
        dims = [d.dim_value or d.dim_param or "?" for d in t.shape.dim]
        return f"{v.name}  {dims}  {short_dtype(TensorProto.DataType.Name(t.elem_type))}"

    weights = {i.name for i in graph.initializer}
    for v in graph.input:
        if v.name not in weights:  # 舊版匯出會把權重也列成輸入，跳過
            row("輸入", shape(v))
    for v in graph.output:
        row("輸出", shape(v))

    ops = Counter(n.op_type for n in graph.node)
    row("運算", f"{len(graph.node)} 個節點，最常見的 5 種：")
    more("、".join(f"{op} {n}" for op, n in ops.most_common(5)))

    # initializer：圖裡寫死的數字，大部分是權重，也有形狀之類的小常數
    dtypes = Counter()
    for i in graph.initializer:
        n = 1
        for d in i.dims:
            n *= d
        dtypes[short_dtype(TensorProto.DataType.Name(i.data_type))] += n
    floats = sum(n for dt, n in dtypes.items() if dt.startswith("float"))
    row("權重", f"{len(graph.initializer)} 個 initializer，{floats:,} 個參數")
    for i, (dt, n) in enumerate(dtypes.most_common()):
        note = "" if dt.startswith("float") else "（形狀之類的小常數）"
        row("" if i else "資料型別", f"{dt}：{n:,} 個{note}")

    meta = {p.key: p.value for p in model.metadata_props}
    names = None
    if meta:
        row("metadata", f"{len(meta)} 項（匯出的程式寫進去的）")
        key = max(len(k) for k in meta) + 2  # key 欄的寬度
        for k, v in meta.items():
            if k == "names":
                try:
                    names = ast.literal_eval(v)
                    v = names_text(names)
                except (ValueError, SyntaxError):
                    pass
            print("  " + k.ljust(key) + clip(v, WIDTH - 2 - key))
    else:
        row("metadata", "沒有")

    return {
        "大小": size_mb(path),
        "參數量": f"{floats:,}",
        "資料型別": "、".join(dt for dt in dtypes if dt.startswith("float")) or "-",
        "類別名稱": "有（metadata）" if names else "沒有",
        "要 PyTorch": "不用",
    }


def export_onnx(pt):
    """同名的 .onnx 沒有就匯出一個，回傳 .onnx 的路徑。"""
    onnx_path = pt.with_suffix(".onnx")
    if onnx_path.exists():
        print(f"{onnx_path.name} 已經有了，不重新匯出")
        return onnx_path
    from ultralytics import YOLO
    from ultralytics.utils import LOGGER

    print(f"從 {pt.name} 匯出 ONNX……（要幾秒）")
    LOGGER.setLevel(logging.WARNING)  # 匯出的訊息很長，先關掉
    try:
        out = YOLO(str(pt)).export(format="onnx")
    finally:
        LOGGER.setLevel(logging.INFO)
    return Path(out)


def compare(results):
    """.pt 和 .onnx 都看過，就並排對照。"""
    pts = [r for r in results if r[0].suffix == ".pt"]
    onnxs = [r for r in results if r[0].suffix == ".onnx"]
    if not (pts and onnxs):
        return
    cols = pts + onnxs
    col = max(14, *(width(p.name) + 2 for p, _ in cols))
    title("對照")
    print(" " * 12 + "".join(p.name + " " * (col - width(p.name)) for p, _ in cols).rstrip())
    for key in ["大小", "參數量", "資料型別", "類別名稱", "要 PyTorch"]:
        label = key + " " * (12 - width(key))
        print(label + "".join(r[key] + " " * max(col - width(r[key]), 1) for _, r in cols).rstrip())
    print()
    print("參數量不同：匯出時把 BatchNorm 併進 Conv，數字變少；")
    print("ONNX 另外把每個格點的座標存成常數，所以比合併後多一點。")


def main():
    parser = argparse.ArgumentParser(description="看 .pt 和 .onnx 模型檔裡存了什麼")
    parser.add_argument("models", nargs="*", default=["yolo26n.pt"], help="模型檔")
    parser.add_argument("--export", action="store_true", help="從 .pt 匯出同名 .onnx 一起看")
    args = parser.parse_args()

    results = []
    for name in args.models:
        suffix = Path(name).suffix.lower()
        if suffix not in (".pt", ".onnx"):
            print(f"\n{name}：這支程式只看 .pt 和 .onnx，")
            print("其他格式用 Netron 網頁版（netron.app）打開")
            continue
        path = find_model(name)
        if path is None:
            print(f"\n找不到 {name}：檔名打錯了，或不在目前的資料夾")
            continue
        paths = [path]
        if args.export and suffix == ".pt":
            paths.append(export_onnx(path))
        for p in paths:
            try:
                info = peek_pt(p) if p.suffix.lower() == ".pt" else peek_onnx(p)
            except Exception as e:  # 檔案壞了、下載到的其實是網頁……
                print(f"讀不出來：{type(e).__name__}: {clip(str(e), WIDTH)}")
                print("檔案可能壞了，或下載到的其實是網頁")
                continue
            results.append((p, info))

    compare(results)


if __name__ == "__main__":
    main()

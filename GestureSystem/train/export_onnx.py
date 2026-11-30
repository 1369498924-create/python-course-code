# -*- coding: utf-8 -*-
"""
export_onnx.py
==============
任务一/任务二 的部署环节：把 PyTorch 训练得到的两个模型导出为 ONNX，
并用 onnxruntime 推理，验证「导出前（PyTorch）」与「导出后（ONNX）」输出一致。

流程：
    1. 检测模型：调用 YOLOv5 官方 export.py（best.pt → hand_det.onnx，opset 12 + 简化）
    2. 分类模型：torch.onnx.export（gesture_cls_best.pt → gesture_cls.onnx）
    3. onnxsim 计算图简化，减小冗余节点
    4. 一致性校验：同一批真实数据分别用 PyTorch / onnxruntime 推理，比较最大绝对误差、
       检测框匹配 IoU、分类 Top-1 一致率，结果写入 runs/export_report.json

用法：
    python train/export_onnx.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import torch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import load_config                    # noqa: E402
from core.detector import HandDetector                     # noqa: E402
from core.image_utils import imread_unicode, letterbox     # noqa: E402
from utils.logger import get_logger, setup_logging         # noqa: E402

YOLO_REPO = Path(r"C:\Users\方越\Desktop\智能设计与开发课堂代码\yolov5\yolov5")
DET_WEIGHTS = Path(r"C:\hand_ds\runs2\train\det_real\weights\best.pt")
CLS_WEIGHTS = PROJECT_ROOT / "models" / "gesture_cls_best.pt"
HAND_TEST_DIR = Path(r"C:\hand_ds\hand_real\images\test")
GESTURE_TEST_DIR = Path(r"C:\hand_ds\gesture\test")
DET_IMGSZ = 480


# ----------------------------------------------------------------------------
# 1) 检测模型导出
# ----------------------------------------------------------------------------
def export_detector(log) -> Path:
    """调用 YOLOv5 的 export.py 导出检测模型，并复制到工程 models 目录。"""
    if not DET_WEIGHTS.is_file():
        raise FileNotFoundError(f"未找到检测权重：{DET_WEIGHTS}")

    cmd = [sys.executable, "export.py", "--weights", str(DET_WEIGHTS),
           "--imgsz", str(DET_IMGSZ), "--batch-size", "1", "--include", "onnx",
           "--opset", "12", "--simplify", "--device", "cpu"]
    log.info("执行导出命令：%s", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=str(YOLO_REPO), capture_output=True, text=True,
                          encoding="utf-8", errors="ignore")
    if proc.returncode != 0:
        log.error("导出失败：%s", (proc.stderr or proc.stdout)[-2000:])
        raise RuntimeError("YOLOv5 export.py 执行失败，详见日志")

    src = DET_WEIGHTS.with_suffix(".onnx")
    if not src.is_file():
        raise FileNotFoundError(f"未生成 ONNX 文件：{src}")
    dst = PROJECT_ROOT / "models" / "hand_det.onnx"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    log.info("检测模型已导出：%s（%.2f MB）", dst, dst.stat().st_size / 1e6)
    return dst


# ----------------------------------------------------------------------------
# 2) 分类模型导出
# ----------------------------------------------------------------------------
def build_classifier(ckpt_path: Path):
    """按保存的 checkpoint 重建 ResNet18（10 类）。"""
    from torchvision import models
    ckpt = torch.load(ckpt_path, map_location="cpu")
    model = models.resnet18(weights=None)
    model.fc = torch.nn.Linear(model.fc.in_features, ckpt.get("num_classes", 10))
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    return model, ckpt.get("img_size", 112)


def export_classifier(log) -> Path:
    """导出分类模型为 ONNX 并用 onnxsim 简化。"""
    if not CLS_WEIGHTS.is_file():
        raise FileNotFoundError(f"未找到分类权重：{CLS_WEIGHTS}")

    model, img_size = build_classifier(CLS_WEIGHTS)
    dst = PROJECT_ROOT / "models" / "gesture_cls.onnx"
    dummy = torch.randn(1, 3, img_size, img_size)
    dst.parent.mkdir(parents=True, exist_ok=True)

    torch.onnx.export(
        model, dummy, str(dst),
        input_names=["images"], output_names=["logits"],
        opset_version=12, do_constant_folding=True,
        dynamic_axes={"images": {0: "batch"}, "logits": {0: "batch"}},
    )
    log.info("分类模型已导出：%s（%.2f MB）", dst, dst.stat().st_size / 1e6)

    # onnxsim 简化（去掉常量折叠后的冗余节点）
    try:
        from onnxsim import simplify
        model_onnx = onnx.load(str(dst))
        simplified, ok = simplify(model_onnx)
        if ok:
            onnx.save(simplified, str(dst))
            log.info("onnxsim 简化成功：%s → %.2f MB", dst, dst.stat().st_size / 1e6)
    except Exception as exc:
        log.warning("onnxsim 简化失败（不影响推理）：%s", exc)
    return dst


# ----------------------------------------------------------------------------
# 3) 一致性校验
# ----------------------------------------------------------------------------
def verify_detector(onnx_path: Path, log) -> dict:
    """对比 YOLOv5 PyTorch 输出与 ONNX 输出：原始张量最大误差 + 检测框 IoU。"""
    # 注意：YOLOv5 仓库与工程都存在 utils/models 包名，必须先清掉工程侧的同名模块，
    # 再把这俩仓库路径插到最前面，否则 models.experimental 里 `import utils.downloads` 会走错包。
    for _k in list(sys.modules):
        if _k in ("utils", "models") or _k.startswith("utils.") or _k.startswith("models."):
            del sys.modules[_k]
    sys.path.insert(0, str(YOLO_REPO))
    from models.experimental import attempt_load           # type: ignore

    torch_model = attempt_load(str(DET_WEIGHTS), device="cpu")
    torch_model.eval()

    cfg = load_config()
    onnx_det = HandDetector(cfg.detector, str(onnx_path))

    files = sorted(HAND_TEST_DIR.glob("*.jpg"))[:15]
    raw_diffs, iou_list, count_pair = [], [], []

    for f in files:
        img = imread_unicode(f)
        if img is None:
            continue

        # PyTorch 前向（与 ONNX 相同的预处理）
        lb, r, pad = letterbox(img, DET_IMGSZ, stride=32)
        x = lb[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0
        with torch.no_grad():
            out_t = torch_model(torch.from_numpy(x)[None])[0]
        arr_t = out_t.cpu().numpy() if torch.is_tensor(out_t) else np.asarray(out_t)
        arr_t = arr_t[0] if arr_t.ndim == 3 else arr_t

        # ONNX 前向
        sess = onnx_det.session
        arr_o = sess.run([onnx_det.output_name], {onnx_det.input_name: x[None]})[0]
        arr_o = np.asarray(arr_o)
        arr_o = arr_o[0] if arr_o.ndim == 3 else arr_o
        if arr_o.shape[0] < arr_o.shape[1]:
            arr_o = arr_o.T
            arr_t = arr_t.T
        raw_diffs.append(float(np.abs(arr_t - arr_o).max()))

        # 解码后的检测框对比（IoU 匹配）
        def to_boxes(pred):
            obj = pred[:, 4]
            cls = pred[:, 5:]
            sc = obj * (cls.max(1) if cls.size else 1)
            keep = sc > 0.25
            from core.image_utils import nms, scale_boxes, xywh2xyxy
            b = scale_boxes(xywh2xyxy(pred[keep, :4]), r, pad, img.shape[:2])
            s = sc[keep]
            idx = nms(b, s, 0.45)[:6] if len(b) else []
            return b[idx] if len(b) else np.zeros((0, 4))

        bt, bo = to_boxes(arr_t), to_boxes(arr_o)
        count_pair.append([len(bt), len(bo)])
        for k in range(min(len(bt), len(bo))):
            a, b = bt[k], bo[k]
            iw = max(0, min(a[2], b[2]) - max(a[0], b[0]))
            ih = max(0, min(a[3], b[3]) - max(a[1], b[1]))
            inter = iw * ih
            union = ((a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - inter)
            iou_list.append(float(inter / union) if union > 0 else 0.0)

    res = {
        "onnx_file": onnx_path.name,
        "onnx_size_mb": round(onnx_path.stat().st_size / 1e6, 2),
        "samples": len(raw_diffs),
        "max_abs_diff_raw": round(max(raw_diffs) if raw_diffs else -1, 3),
        "mean_abs_diff_raw": round(float(np.mean(raw_diffs)) if raw_diffs else -1, 3),
        "min_iou_after_export": round(min(iou_list), 4) if iou_list else None,
        "mean_iou_after_export": round(float(np.mean(iou_list)), 4) if iou_list else None,
        "box_count_pairs": count_pair,
        "provider": onnx_det.provider,
    }
    log.info("检测模型一致性：原始输出最大误差 %.3f，检测框平均 IoU %.4f",
             res["max_abs_diff_raw"], res["mean_iou_after_export"] or 0)
    return res


def verify_classifier(onnx_path: Path, log) -> dict:
    """对比分类模型 PyTorch 与 ONNX 的 logits 误差与 Top-1 一致率。"""
    model, img_size = build_classifier(CLS_WEIGHTS)
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    in_name, out_name = sess.get_inputs()[0].name, sess.get_outputs()[0].name

    files = []
    for c in range(10):
        files += sorted((GESTURE_TEST_DIR / str(c)).glob("*.jpg"))[:5]

    diffs, agree, n = [], 0, 0
    for f in files:
        img = imread_unicode(f)
        if img is None:
            continue
        import cv2
        x = cv2.resize(img, (img_size, img_size), interpolation=cv2.INTER_AREA)
        x = cv2.cvtColor(x, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / \
            np.array([0.229, 0.224, 0.225], np.float32)
        x = np.ascontiguousarray(x.transpose(2, 0, 1)[None])

        with torch.no_grad():
            t = model(torch.from_numpy(x)).numpy()
        o = sess.run([out_name], {in_name: x})[0]
        diffs.append(float(np.abs(t - o).max()))
        agree += int(t.argmax(1)[0] == o.argmax(1)[0])
        n += 1

    res = {
        "onnx_file": onnx_path.name,
        "onnx_size_mb": round(onnx_path.stat().st_size / 1e6, 2),
        "samples": n,
        "max_abs_diff_logits": round(max(diffs) if diffs else -1, 5),
        "mean_abs_diff_logits": round(float(np.mean(diffs)) if diffs else -1, 5),
        "top1_agreement": round(agree / max(n, 1), 4),
    }
    log.info("分类模型一致性：logits 最大误差 %.5f，Top-1 一致率 %.2f%%",
             res["max_abs_diff_logits"], res["top1_agreement"] * 100)
    return res


# ----------------------------------------------------------------------------
def main() -> None:
    setup_logging(load_config().logging, PROJECT_ROOT)
    log = get_logger("export")
    log.info("开始导出 ONNX 模型")

    det_onnx = export_detector(log)
    cls_onnx = export_classifier(log)

    report = {"detector": verify_detector(det_onnx, log),
              "classifier": verify_classifier(cls_onnx, log)}

    out = PROJECT_ROOT / "runs" / "export_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("一致性校验报告已保存：%s", out)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

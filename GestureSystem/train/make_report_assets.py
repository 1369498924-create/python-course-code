# -*- coding: utf-8 -*-
"""
make_report_assets.py
=====================
生成实验报告需要的素材图（与训练/评估产物一起构成报告插图）：

1. runs/report_assets/gesture_samples.jpg —— 手势分类数据集 0~9 每类取样拼图
2. runs/report_assets/real_data_samples.jpg —— 手部检测数据集（YOLO 标注框）取样拼图
3. runs/det_real/ —— 从训练输出目录复制曲线、混淆矩阵、PR/F1 曲线等图

用法：
    python train/make_report_assets.py
"""

from __future__ import annotations

import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from core.image_utils import imread_unicode, imwrite_unicode     # noqa: E402

GESTURE_ROOT = Path(r"C:\hand_ds\gesture\train")           # 0~9 分类目录
HAND_ROOT = Path(r"C:\hand_ds\hand_real")                  # images/labels/{train,val,test}
DET_RUN = Path(r"C:\hand_ds\runs2\train\det_real")         # 新版检测训练输出
OUT_DIR = PROJECT_ROOT / "runs" / "report_assets"
DET_OUT = PROJECT_ROOT / "runs" / "det_real"


def make_gesture_samples(per_class: int = 2, tile: int = 128) -> None:
    """每个数字取 per_class 张，拼成 10 列 × N 行的样例图。"""
    rng = random.Random(42)
    rows = []
    for r in range(per_class):
        tiles = []
        for c in range(10):
            files = sorted((GESTURE_ROOT / str(c)).glob("*.jpg"))
            if not files:
                continue
            f = rng.choice(files)
            img = imread_unicode(f)
            if img is None:
                img = np.full((tile, tile, 3), 40, np.uint8)
            img = cv2.resize(img, (tile, tile), interpolation=cv2.INTER_AREA)
            img = cv2.copyMakeBorder(img, 26, 6, 4, 4, cv2.BORDER_CONSTANT, value=(28, 28, 28))
            cv2.putText(img, f"class {c}", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                        (0, 235, 120), 1, cv2.LINE_AA)
            tiles.append(img)
        rows.append(np.hstack(tiles))
    out = OUT_DIR / "gesture_samples.jpg"
    imwrite_unicode(out, np.vstack(rows))
    print("已生成", out)


def make_hand_samples(n: int = 6, size=(480, 270)) -> None:
    """随机取 n 张手部检测图，画出 YOLO 标注框，2 列排布。"""
    img_dir = HAND_ROOT / "images" / "train"
    lbl_dir = HAND_ROOT / "labels" / "train"
    files = sorted(img_dir.glob("*.jpg"))
    rng = random.Random(7)

    valid = []
    for f in files:
        lb = lbl_dir / (f.stem + ".txt")
        if lb.exists() and lb.read_text().strip():
            valid.append(f)
    pick = rng.sample(valid, min(n, len(valid)))

    tiles = []
    for f in pick:
        img = imread_unicode(f)
        if img is None:
            continue
        h, w = img.shape[:2]
        for line in (lbl_dir / (f.stem + ".txt")).read_text().splitlines():
            p = line.split()
            if len(p) < 5:
                continue
            cx, cy, bw, bh = map(float, p[1:5])
            x1, y1 = int((cx - bw / 2) * w), int((cy - bh / 2) * h)
            x2, y2 = int((cx + bw / 2) * w), int((cy + bh / 2) * h)
            cv2.rectangle(img, (x1, y1), (x2, y2), (0, 220, 0), 3)
            cv2.putText(img, "hand", (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX,
                        0.7, (0, 220, 0), 2, cv2.LINE_AA)
        img = cv2.resize(img, size)
        tiles.append(img)

    rows = [np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)]
    out = OUT_DIR / "real_data_samples.jpg"
    imwrite_unicode(out, np.vstack(rows))
    print("已生成", out)


def copy_det_artifacts() -> None:
    """把训练输出里的图表复制到工程 runs/det_real，便于报告引用与打包。"""
    if not DET_RUN.is_dir():
        print("检测训练目录不存在，跳过复制：", DET_RUN)
        return
    DET_OUT.mkdir(parents=True, exist_ok=True)
    keep = ["results.png", "results.csv", "confusion_matrix.png", "PR_curve.png",
            "F1_curve.png", "P_curve.png", "R_curve.png", "labels.jpg",
            "labels_correlogram.jpg", "train_batch0.jpg",
            "val_batch0_labels.jpg", "val_batch0_pred.jpg"]
    for name in keep:
        src = DET_RUN / name
        if src.is_file():
            shutil.copyfile(src, DET_OUT / name)
    print("已复制检测训练图表到", DET_OUT)


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    make_gesture_samples()
    make_hand_samples()
    copy_det_artifacts()

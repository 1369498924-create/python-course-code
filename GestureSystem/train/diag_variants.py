# -*- coding: utf-8 -*-
"""
diag_variants.py
================
定位「摄像头下 2/3/4/6/7/8/9 识别不准」的具体成因。

对课程测试集的每张手部图，构造 4 种在摄像头/检测裁剪里真实会出现的畸变，
分别送进同一套分类器，对比每种畸变下各类的准确率：
  A 原图                      —— 基线（应接近 99%）
  B 外扩 1.4 倍、手居中        —— 检测框偏松（框里有背景）
  C 外扩 1.4 倍、手偏到角落    —— 框偏且手不在中心（最常见）
  D 水平镜像                  —— 摄像头预览镜像 / 用另一只手
  E 外扩 1.4 倍 + 镜像         —— B 与 D 叠加
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import load_config                       # noqa: E402
from core.classifier import GestureClassifier                 # noqa: E402
from utils.logger import setup_logging                        # noqa: E402

GESTURE_TEST = Path(r"C:\hand_ds\gesture\test")
N_PER_CLASS = 12


def expand(img: np.ndarray, ratio: float, offset: tuple[float, float]) -> np.ndarray:
    h, w = img.shape[:2]
    ch, cw = int(h * ratio), int(w * ratio)
    canvas = np.full((ch, cw, 3), 200, np.uint8)
    y = int((ch - h) * offset[1])
    x = int((cw - w) * offset[0])
    canvas[y:y + h, x:x + w] = img
    return canvas


def main() -> None:
    setup_logging(load_config().logging, ROOT)
    cls = GestureClassifier(load_config().classifier,
                            str(ROOT / "models" / "gesture_cls.onnx"),
                            providers=["CPUExecutionProvider"])

    variants = {
        "A 原图": lambda im: im,
        "B 外扩1.4倍居中": lambda im: expand(im, 1.4, (0.5, 0.5)),
        "C 外扩1.4倍偏心": lambda im: expand(im, 1.4, (0.15, 0.2)),
        "D 水平镜像": lambda im: cv2.flip(im, 1),
        "E 外扩+镜像": lambda im: cv2.flip(expand(im, 1.4, (0.15, 0.2)), 1),
    }
    stats = {k: defaultdict(list) for k in variants}

    for digit in range(10):
        files = sorted((GESTURE_TEST / str(digit)).glob("*"))[:N_PER_CLASS]
        files = [f for f in files if f.suffix.lower() in {".jpg", ".png", ".jpeg"}]
        for f in files:
            im = cv2.imread(str(f))
            if im is None:
                continue
            for name, fn in variants.items():
                pred, prob, _ = cls.classify(fn(im))
                stats[name][digit].append(1 if pred == str(digit) else 0)

    print(f"{'畸变':<16}" + "".join(f"{d:>6}" for d in range(10)) + f"{'总':>8}")
    for name in variants:
        cells = [np.mean(stats[name][d]) if stats[name][d] else 0 for d in range(10)]
        allv = [v for d in range(10) for v in stats[name][d]]
        print(f"{name:<16}" + "".join(f"{c:>6.0%}" for c in cells) + f"{np.mean(allv):>8.1%}")


if __name__ == "__main__":
    main()

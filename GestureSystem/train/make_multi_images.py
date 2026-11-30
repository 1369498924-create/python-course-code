# -*- coding: utf-8 -*-
"""把两张不同数字的手势裁剪图贴到同一张 640×480 画面上，用于演示「多手势加法」。"""

import random
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.image_utils import imread_unicode, imwrite_unicode  # noqa: E402

GEST = Path(r"C:\hand_ds\gesture\test")
OUT = ROOT / "demo_multi_images"
PAIRS = [(2, 5), (3, 4), (1, 6), (7, 2)]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)
    for a, b in PAIRS:
        canvas = np.full((480, 640, 3), 210, np.uint8)     # 浅灰桌面，模拟拍手背景
        noise = np.random.randint(-12, 12, (480, 640, 1)).astype(np.int16)
        canvas = np.clip(canvas.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        for digit, cx in ((a, 165), (b, 475)):
            files = sorted((GEST / str(digit)).glob("*.jpg"))
            f = rng.choice(files)
            img = imread_unicode(f)
            if img is None:
                continue
            h, w = img.shape[:2]
            scale = rng.uniform(1.2, 1.5) * (300.0 / h)
            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)
            h, w = img.shape[:2]
            x0 = max(0, min(640 - w, int(cx - w / 2)))
            y0 = max(0, min(480 - h, rng.randint(10, 480 - h - 10)))
            canvas[y0:y0 + h, x0:x0 + w] = img
        out = OUT / f"multi_{a}_{b}.jpg"
        imwrite_unicode(out, canvas)
        print("已生成", out)


if __name__ == "__main__":
    main()

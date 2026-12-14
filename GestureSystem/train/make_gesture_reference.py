# -*- coding: utf-8 -*-
"""
make_gesture_reference.py
=========================
生成「0-9 标准手势对照图」：每类取 5 张课程 GestureAll 训练集代表图，
右侧标注该数字在数据集里的典型比法。

用途：① 交作业/答辩时说明手势约定；② 自己对照着比，排查「我比的和数据集不一样」。
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.image_utils import imread_unicode       # noqa: E402

SRC = Path(r"C:\hand_ds\gesture\train")
OUT = ROOT / "runs" / "report_assets" / "gesture_reference.png"
N_PER_CLASS = 5
CELL = 200
LABEL_W = 120
DESC_W = 470
FONT = r"C:\Windows\Fonts\msyh.ttc"

DESC = {
    0: ["拇指与食指捏成圆圈，", "其余三指自然弯曲（OK 形）"],
    1: ["只伸出食指，", "其余四指握拳"],
    2: ["食指与中指伸出成 V，", "其余握拳"],
    3: ["拇指、食指、中指伸出，", "无名指与小指弯曲"],
    4: ["食指~小指四指伸直，", "拇指收向掌心"],
    5: ["五指全部张开，", "掌心正对镜头"],
    6: ["数据集内比法不统一：", "多为竖起两指、其余弯折"],
    7: ["数据集内比法不统一：", "多为竖起三指"],
    8: ["数据集内比法不统一：", "多为张开三指 + 拇指外撇"],
    9: ["数据集内比法不统一：", "多为四指并拢伸直"],
}


def font(size: int):
    try:
        return ImageFont.truetype(FONT, size)
    except Exception:
        return ImageFont.load_default()


def main() -> None:
    rows = []
    for d in range(10):
        files = sorted(p for p in (SRC / str(d)).glob("*")
                       if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
        if not files:
            continue
        step = max(1, len(files) // N_PER_CLASS)
        picks = files[::step][:N_PER_CLASS]
        cells = []
        for p in picks:
            im = imread_unicode(p)
            if im is None:
                continue
            h, w = im.shape[:2]
            s = min((CELL - 8) / h, (CELL - 8) / w)
            im = cv2.resize(im, (max(1, int(w * s)), max(1, int(h * s))),
                            interpolation=cv2.INTER_AREA)
            canvas = np.full((CELL, CELL, 3), 245, np.uint8)
            y = (CELL - im.shape[0]) // 2
            x = (CELL - im.shape[1]) // 2
            canvas[y:y + im.shape[0], x:x + im.shape[1]] = im
            cells.append(canvas)
        while len(cells) < N_PER_CLASS:
            cells.append(np.full((CELL, CELL, 3), 245, np.uint8))
        rows.append(np.hstack([np.full((CELL, LABEL_W, 3), 255, np.uint8)] + cells
                              + [np.full((CELL, DESC_W, 3), 255, np.uint8)]))

    sheet = np.vstack(rows)
    W = sheet.shape[1]
    pil = Image.fromarray(sheet[:, :, ::-1])
    dr = ImageDraw.Draw(pil)
    f_digit = font(84)
    f_desc = font(26)
    for i, d in enumerate(range(10)):
        y0 = i * CELL
        dr.text((26, y0 + CELL // 2 - 46), str(d), font=f_digit, fill=(20, 20, 20))
        x_txt = LABEL_W + N_PER_CLASS * CELL + 14
        for k, line in enumerate(DESC.get(d, [])):
            dr.text((x_txt, y0 + 46 + k * 38), line, font=f_desc, fill=(60, 60, 60))
        dr.line([(0, y0 + CELL - 1), (W, y0 + CELL - 1)], fill=(205, 205, 205), width=2)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    pil.save(OUT)
    print(f"已生成 {OUT}（{W}×{sheet.shape[0]}）")


if __name__ == "__main__":
    main()

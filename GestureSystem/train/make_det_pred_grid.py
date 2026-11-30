# -*- coding: utf-8 -*-
"""用训练好的 YOLOv5 ONNX 检测器在测试集真实图片上出框，拼成报告用的预测效果图。"""

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import load_config        # noqa: E402
from core.detector import HandDetector         # noqa: E402
from core.image_utils import imread_unicode, imwrite_unicode  # noqa: E402

TEST_IMAGES = Path(r"C:\hand_ds\hand_real\images\test")
TEST_LABELS = Path(r"C:\hand_ds\hand_real\labels\test")
OUT = ROOT / "runs" / "report_assets" / "det_pred_grid.jpg"
TILE = (480, 360)


def boxes_of(label_file: Path) -> int:
    if not label_file.exists():
        return 0
    return len([ln for ln in label_file.read_text(encoding="utf-8").splitlines() if ln.strip()])


def pick(n: int = 6):
    picks = []
    for img in sorted(TEST_IMAGES.glob("*.jpg")):
        lab = TEST_LABELS / (img.stem + ".txt")
        nb = boxes_of(lab)
        if 1 <= nb <= 2:
            im = imread_unicode(img)
            if im is not None and min(im.shape[:2]) >= 320:
                picks.append(img)
        if len(picks) >= n:
            break
    return picks


def main() -> None:
    cfg = load_config()
    det = HandDetector(cfg.detector, cfg.resolve(cfg.detector.model_path))
    tiles = []
    for img_path in pick():
        img = imread_unicode(img_path)
        res = det.detect(img)
        draw = img.copy()
        for d in res:
            x1, y1, x2, y2 = (int(v) for v in d.xyxy)
            cv2.rectangle(draw, (x1, y1), (x2, y2), (0, 220, 0), 2)
            cv2.putText(draw, f"hand {d.conf:.2f}", (x1 + 3, max(y1 - 6, 14)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 220, 0), 2, cv2.LINE_AA)
        tile = cv2.resize(draw, TILE, interpolation=cv2.INTER_AREA)
        tiles.append(tile)
    while len(tiles) % 3:
        tiles.append(np.zeros((TILE[1], TILE[0], 3), np.uint8))
    rows = [np.hstack(tiles[i:i + 3]) for i in range(0, len(tiles), 3)]
    grid = np.vstack(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    imwrite_unicode(OUT, grid)
    print("已生成", OUT, grid.shape)


if __name__ == "__main__":
    main()

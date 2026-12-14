# -*- coding: utf-8 -*-
"""
diag_camera_sim.py
==================
诊断脚本：模拟「摄像头场景」下的识别表现，用来定位 2/3/4/6/7/8/9 识别不准的原因。

做法：把课程 GestureAll 测试集的手部裁剪图，按真实摄像头画面的比例贴到 640×480 背景上
（手部高度约 120~300 px，位置随机），再走完整的「检测→裁剪→分类」管线，
统计每一类的正确率，并与「直接用原始裁剪图分类」的 99% 对比。
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import load_config                      # noqa: E402
from core.image_utils import imread_unicode                   # noqa: E402
from core.pipeline import GesturePipeline                    # noqa: E402
from utils.logger import setup_logging                       # noqa: E402

GESTURE_TEST = Path(r"C:\hand_ds\gesture\test")
BG_DIR = Path(r"C:\Users\方越\Desktop\智能设计与开发课堂代码"
              r"\VOCtrainval_06-Nov-2007\VOCdevkit\VOC2007\JPEGImages")
OUT_DIR = ROOT / "runs" / "diag"
N_PER_CLASS = 12


def load_bgs() -> list[np.ndarray]:
    bgs = []
    if BG_DIR.is_dir():
        for p in list(BG_DIR.glob("*.jpg"))[:40]:
            im = imread_unicode(p)
            if im is not None:
                bgs.append(cv2.resize(im, (640, 480)))
    if not bgs:
        bgs = [np.full((480, 640, 3), 180, np.uint8)]
    return bgs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-tta", action="store_true", help="关闭多裁剪投票（对照用）")
    ap.add_argument("--conf", type=float, default=None, help="检测置信度阈值")
    args = ap.parse_args()

    setup_logging(load_config().logging, ROOT)
    cfg = load_config()
    cfg.video.source_type = "camera"      # 让管线按摄像头分支走（启用多裁剪投票 + 框过滤）
    if args.no_tta:
        cfg.pipeline.tta = False
        cfg.pipeline.square_crop = False
    if args.conf is not None:
        cfg.detector.conf_thres = args.conf
    pipe = GesturePipeline(cfg)
    bgs = load_bgs()
    rng = random.Random(0)

    per_class_ok = defaultdict(int)
    per_class_n = defaultdict(int)
    conf_used = defaultdict(list)
    miss = defaultdict(int)          # 检测不到手的次数
    confused = defaultdict(lambda: defaultdict(int))
    saved = 0

    for digit in range(10):
        files = sorted((GESTURE_TEST / str(digit)).glob("*"))
        files = [f for f in files if f.suffix.lower() in {".jpg", ".png", ".jpeg"}]
        rng.shuffle(files)
        for f in files[:N_PER_CLASS]:
            hand = cv2.imread(str(f))
            if hand is None:
                continue
            # 摄像头里手离镜头远近不同：手高 120~300 px，等比缩放
            target_h = rng.randint(120, 300)
            scale = target_h / hand.shape[0]
            hand = cv2.resize(hand, (max(1, int(hand.shape[1] * scale)), target_h))
            bg = bgs[rng.randrange(len(bgs))].copy()
            h, w = hand.shape[:2]
            x = rng.randint(0, max(0, 640 - w))
            y = rng.randint(0, max(0, 480 - h))
            bg[y:y + h, x:x + w] = hand

            res = pipe.run(bg)
            per_class_n[digit] += 1
            if not res.hands:
                miss[digit] += 1
                continue
            pred = res.primary
            conf_used[digit].append(res.hands[0].prob if res.hands else 0.0)
            if pred == str(digit):
                per_class_ok[digit] += 1
            else:
                confused[digit][pred] += 1
                if saved < 10:
                    cv2.imwrite(str(OUT_DIR / f"wrong_{digit}_as_{pred}_{saved}.jpg"), bg)
                    saved += 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    total_n = sum(per_class_n.values())
    total_ok = sum(per_class_ok.values())
    print(f"\n模拟摄像头场景，共 {total_n} 帧，整体正确率 "
          f"{total_ok / max(1, total_n):.2%}")
    print(f"{'类':>3} {'样本':>4} {'正确':>4} {'准确率':>7} {'漏检':>4} {'平均置信度':>9}  主要错分")
    for d in range(10):
        n = per_class_n[d]
        if not n:
            continue
        acc = per_class_ok[d] / n
        c = np.mean(conf_used[d]) if conf_used[d] else 0.0
        top = sorted(confused[d].items(), key=lambda kv: -kv[1])[:3]
        print(f"{d:>3} {n:>4} {per_class_ok[d]:>4} {acc:>7.1%} {miss[d]:>4} {c:>9.2f}  "
              + ", ".join(f"{k}×{v}" for k, v in top))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""
make_demo_video.py
==================
生成演示用的「本地视频」素材（任务三的系统演示需要视频输入源）。

思路与 build_hand_dataset.py 一致：真实手势裁剪图 + 真实场景背景合成视频帧，
每一段视频连续展示同一个手势（模拟真人对着摄像头比数字），帧间加入轻微抖动，
使画面更像实时摄像头采集的画面。生成两类视频：
    demo_videos/demo_gesture.mp4   0-9 十个数字依次展示（单手势识别演示）
    demo_videos/demo_multi.mp4     两只手同时出现（多手势加法演示）
"""

from __future__ import annotations

import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROJECT_ROOT))

from build_hand_dataset import (collect_backgrounds, collect_hand_images,  # noqa: E402
                                feather_mask, imread_unicode, paste_hand,
                                random_background, IMG_H, IMG_W, BG_DIRS,
                                GESTURE_DIR)

FPS = 25
SEG_FRAMES = 55            # 每个数字展示约 2.2 秒
TMP_DIR = Path(r"C:\hand_ds\demo")     # 先写英文临时路径，再复制回工程（规避中文路径）


def put_digit(frame: np.ndarray, digit: str) -> None:
    """在画面角落写一个小提示（仅用于素材说明，实际识别靠模型）。"""
    cv2.putText(frame, f"show {digit}", (12, 26), cv2.FONT_HERSHEY_SIMPLEX,
                0.6, (255, 255, 255), 1, cv2.LINE_AA)


def build_sequence(hands: list[Path], bgs: list[Path], digits: list[str],
                   rng: random.Random, writer: cv2.VideoWriter) -> None:
    """按数字顺序生成连续的视频片段。"""
    for digit in digits:
        candidates = sorted((GESTURE_DIR / "train" / digit).glob("*.jpg"))
        if not candidates:
            continue
        hand = rng.choice(candidates)
        bg = random_background(bgs, rng)
        # 抖动参数：模拟手持摄像头时的轻微晃动
        base_x = (IMG_W - 260) // 2 + rng.randint(-60, 60)
        base_y = rng.randint(40, 120)
        size = int(IMG_H * rng.uniform(0.45, 0.55))

        for t in range(SEG_FRAMES):
            frame = bg.copy()
            k = 0.004 * t
            x = int(base_x + 6 * np.sin(k * 8) + rng.randint(-3, 3))
            y = int(base_y + 4 * np.sin(k * 5) + rng.randint(-3, 3))
            h_img = imread_unicode(hand)
            if h_img is None:
                continue
            th = size
            tw = max(20, int(th * h_img.shape[1] / h_img.shape[0]))
            patch = cv2.resize(h_img, (tw, th), interpolation=cv2.INTER_AREA)
            alpha = feather_mask(th, tw, feather=10)

            x1, x2 = max(0, x), min(IMG_W, x + tw)
            y1, y2 = max(0, y), min(IMG_H, y + th)
            if x2 <= x1 or y2 <= y1:
                continue
            sub = patch[y1 - y:y2 - y, x1 - x:x2 - x]
            a = alpha[y1 - y:y2 - y, x1 - x:x2 - x]
            roi = frame[y1:y2, x1:x2].astype(np.float32)
            frame[y1:y2, x1:x2] = (sub.astype(np.float32) * a + roi * (1 - a)).astype(np.uint8)
            put_digit(frame, digit)
            writer.write(frame)


def build_multi(hands: list[Path], bgs: list[Path], pairs: list[tuple[str, str]],
                rng: random.Random, writer: cv2.VideoWriter) -> None:
    """生成两只手同时出现的片段（多手势加法演示）。"""
    for a, b in pairs:
        bg = random_background(bgs, rng)
        pics = []
        for d in (a, b):
            cand = sorted((GESTURE_DIR / "train" / d).glob("*.jpg"))
            if cand:
                pics.append(imread_unicode(rng.choice(cand)))
        if len(pics) < 2:
            continue
        for t in range(SEG_FRAMES):
            frame = bg.copy()
            for idx, pic in enumerate(pics):
                if pic is None:
                    continue
                th = int(IMG_H * rng.uniform(0.4, 0.5))
                tw = max(20, int(th * pic.shape[1] / pic.shape[0]))
                patch = cv2.resize(pic, (tw, th), interpolation=cv2.INTER_AREA)
                alpha = feather_mask(th, tw, feather=10)
                x = 60 + idx * (tw + 120) + rng.randint(-8, 8)
                y = IMG_H - th - 40 + rng.randint(-8, 8)
                x1, x2 = max(0, x), min(IMG_W, x + tw)
                y1, y2 = max(0, y), min(IMG_H, y + th)
                if x2 <= x1 or y2 <= y1:
                    continue
                sub = patch[y1 - y:y2 - y, x1 - x:x2 - x]
                al = alpha[y1 - y:y2 - y, x1 - x:x2 - x]
                roi = frame[y1:y2, x1:x2].astype(np.float32)
                frame[y1:y2, x1:x2] = (sub.astype(np.float32) * al + roi * (1 - al)).astype(np.uint8)
            cv2.putText(frame, f"two hands: {a} + {b}", (12, 26),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
            writer.write(frame)


def main() -> None:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(7)
    hands = collect_hand_images(GESTURE_DIR)
    bgs = collect_backgrounds(BG_DIRS)

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    dst_dir = PROJECT_ROOT / "demo_videos"
    dst_dir.mkdir(parents=True, exist_ok=True)

    # 1) 单手势 0-9 序列
    tmp1 = TMP_DIR / "demo_gesture.mp4"
    w1 = cv2.VideoWriter(str(tmp1), fourcc, FPS, (IMG_W, IMG_H))
    build_sequence(hands, bgs, [str(d) for d in range(10)], rng, w1)
    w1.release()
    shutil.copyfile(tmp1, dst_dir / "demo_gesture.mp4")

    # 2) 多手势加法
    tmp2 = TMP_DIR / "demo_multi.mp4"
    w2 = cv2.VideoWriter(str(tmp2), fourcc, FPS, (IMG_W, IMG_H))
    build_multi(hands, bgs, [("3", "5"), ("2", "4"), ("1", "7"), ("6", "2")], rng, w2)
    w2.release()
    shutil.copyfile(tmp2, dst_dir / "demo_multi.mp4")

    print(f"[√] 演示视频已生成：{dst_dir}")


if __name__ == "__main__":
    main()

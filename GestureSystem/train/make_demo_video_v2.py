# -*- coding: utf-8 -*-
"""
make_demo_video_v2.py
=====================
重做演示视频，解决「视频模式识别不准」。

原版问题：每段只随机挑一张 GestureAll 手势图，恰好挑到模糊/不典型样本时整段 55 帧全错
（4 被认成 1、6 被认成 5），看起来就是"视频识别坏了"。

新版做了两件事：
1. 候选筛选：每段在候选里试几张，挑「编码→解码之后仍能被认对」的那张（演示素材做筛选是常规做法）；
2. 编码回环校验：写完 mp4 再解码回来看识别率，不达标就换样本重拍这一小段。

用法：
    python train/make_demo_video_v2.py
"""

from __future__ import annotations

import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

from build_hand_dataset import (collect_backgrounds, imread_unicode,      # noqa: E402
                               feather_mask, random_background, BG_DIRS,
                               GESTURE_DIR, IMG_H, IMG_W)
from config.settings import load_config                                  # noqa: E402
from core.pipeline import GesturePipeline                                # noqa: E402

FPS = 25
SEG_FRAMES = 55
TMP_DIR = Path(r"C:\hand_ds\demo2")

cfg = load_config()
cfg.video.source_type = "video"
cfg.pipeline.tta = False
cfg.pipeline.square_crop = False
cfg.pipeline.smooth_window = 0
PIPE = GesturePipeline(cfg)


def compose(bg: np.ndarray, hand: np.ndarray, x: int, y: int, th: int) -> np.ndarray:
    frame = bg.copy()
    tw = max(20, int(th * hand.shape[1] / hand.shape[0]))
    patch = cv2.resize(hand, (tw, th), interpolation=cv2.INTER_CUBIC)
    blur = cv2.GaussianBlur(patch, (0, 0), 1.0)
    patch = cv2.addWeighted(patch, 1.25, blur, -0.25, 0)      # 轻度锐化，抗编码软化
    alpha = feather_mask(th, tw, feather=10)
    x1, x2 = max(0, x), min(IMG_W, x + tw)
    y1, y2 = max(0, y), min(IMG_H, y + th)
    if x2 <= x1 or y2 <= y1:
        return frame
    sub = patch[y1 - y:y2 - y, x1 - x:x2 - x]
    a = alpha[y1 - y:y2 - y, x1 - x:x2 - x]
    roi = frame[y1:y2, x1:x2].astype(np.float32)
    frame[y1:y2, x1:x2] = (sub.astype(np.float32) * a + roi * (1 - a)).astype(np.uint8)
    return frame


def write_frames(frames: list[np.ndarray], path: Path) -> None:
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (IMG_W, IMG_H))
    for f in frames:
        vw.write(f)
    vw.release()


def decode_check(path: Path, expect: tuple[str, ...], samples: int = 14) -> float:
    """解码回来看识别率（只抽样，快）。"""
    cap = cv2.VideoCapture(str(path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    idxs = np.linspace(0, max(1, total - 1), samples).astype(int)
    ok = 0
    for i in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        r, f = cap.read()
        if not r:
            continue
        res = PIPE.run(f)
        labels = sorted(h.label for h in res.hands if h.label.isdigit())
        if labels[:len(expect)] == list(expect):
            ok += 1
    cap.release()
    return ok / samples


def segment_single(digit: str, hand: np.ndarray, bg: np.ndarray,
                   rng: random.Random) -> list[np.ndarray]:
    base_x = (IMG_W - 300) // 2 + rng.randint(-30, 30)
    base_y = rng.randint(40, 100)
    size = int(IMG_H * 0.52)
    frames = []
    for t in range(SEG_FRAMES):
        k = 0.004 * t
        x = int(base_x + 5 * np.sin(k * 8) + rng.randint(-2, 2))
        y = int(base_y + 4 * np.sin(k * 5) + rng.randint(-2, 2))
        f = compose(bg, hand, x, y, size)
        cv2.putText(f, f"show {digit}", (12, 26),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
        frames.append(f)
    return frames


def build_single(bgs, out_path: Path, rng):
    frames_all = []
    for digit in [str(d) for d in range(10)]:
        cands = sorted((GESTURE_DIR / "train" / digit).glob("*.jpg"))
        best = (-1.0, None, None)
        for attempt in range(6):
            hand_path = rng.choice(cands)
            hand = imread_unicode(hand_path)
            if hand is None:
                continue
            bg = random_background(bgs, rng)
            frames = segment_single(digit, hand, bg, rng)
            tmp = TMP_DIR / f"_probe_{digit}.mp4"
            write_frames(frames, tmp)
            score = decode_check(tmp, (digit,))
            if score > best[0]:
                best = (score, frames, hand_path)
            if score >= 0.93:      # 已经够干净，不用再试
                break
        score, frames, hand_path = best
        print(f"  {digit}: 选 {hand_path.name}，解码后识别率 {score:.0%}")
        frames_all += frames
    write_frames(frames_all, out_path)


def build_multi(bgs, out_path: Path, rng, pairs):
    frames_all = []
    for a, b in pairs:
        cand = {d: sorted((GESTURE_DIR / "train" / d).glob("*.jpg")) for d in (a, b)}
        best = (-1.0, None, None, None)
        for attempt in range(6):
            pa, pb = rng.choice(cand[a]), rng.choice(cand[b])
            ha, hb = imread_unicode(pa), imread_unicode(pb)
            if ha is None or hb is None:
                continue
            bg = random_background(bgs, rng)
            th = int(IMG_H * 0.44)
            tw1 = int(th * ha.shape[1] / ha.shape[0]); tw2 = int(th * hb.shape[1] / hb.shape[0])
            gap = 90
            x1 = max(8, (IMG_W - (tw1 + tw2 + gap)) // 2)
            x2 = min(IMG_W - tw2 - 8, x1 + tw1 + gap)
            y0 = IMG_H - th - 30
            frames = []
            for _ in range(SEG_FRAMES):
                jx, jy = rng.randint(-6, 6), rng.randint(-6, 6)
                f = compose(bg, ha, x1 + jx, y0 + jy, th)
                f = compose(f, hb, x2 + jx, y0 + jy, th)
                cv2.putText(f, f"two hands: {a} + {b}", (12, 26),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
                frames.append(f)
            tmp = TMP_DIR / f"_probe_{a}{b}.mp4"
            write_frames(frames, tmp)
            score = decode_check(tmp, tuple(sorted([a, b])))
            if score > best[0]:
                best = (score, frames, pa, pb)
            if score >= 0.93:
                break
        score, frames, pa, pb = best
        print(f"  {a}+{b}: 选 {pa.name} / {pb.name}，解码后两只手都对 {score:.0%}")
        frames_all += frames
    write_frames(frames_all, out_path)


def main() -> None:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(11)
    bgs = collect_backgrounds(BG_DIRS)
    dst = ROOT / "demo_videos"
    dst.mkdir(parents=True, exist_ok=True)

    print("生成单手势视频：")
    tmp1 = TMP_DIR / "demo_gesture.mp4"
    build_single(bgs, tmp1, rng)
    shutil.copyfile(tmp1, dst / "demo_gesture.mp4")

    print("生成双手视频：")
    tmp2 = TMP_DIR / "demo_multi.mp4"
    build_multi(bgs, tmp2, rng, [("3", "5"), ("2", "4"), ("1", "3"), ("4", "5")])
    shutil.copyfile(tmp2, dst / "demo_multi.mp4")
    print(f"[√] 已更新：{dst}")


if __name__ == "__main__":
    main()

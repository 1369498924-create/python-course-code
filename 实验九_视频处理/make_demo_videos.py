# -*- coding: utf-8 -*-
"""生成合成 MP4 演示视频，用于跑通 run_real 真实数据流程。

在 data/query 下生成侵权短视频 q1/q2/q3，在 data/refer 下生成版权长视频 r1/r2/r3；
其中 r2 的第 6~15 帧插入了与 q1 同源的红色片段（叠加噪声与轻微裁剪），
模拟“长视频包含侵权片段”。真实 CCF 数据集就绪后，直接替换 data 目录即可。
"""
from pathlib import Path

import cv2
import numpy as np

DATA_ROOT = Path(__file__).parent / "data"
QUERY_DIR = DATA_ROOT / "query"
REFER_DIR = DATA_ROOT / "refer"
QUERY_DIR.mkdir(parents=True, exist_ok=True)
REFER_DIR.mkdir(parents=True, exist_ok=True)

SIZE = (128, 128)
FPS = 15
N_FRAMES = 24
FOURCC = cv2.VideoWriter_fourcc(*"mp4v")


def make_scene(color, idx, seed, noise=0, crop=False):
    """生成一帧纯色底 + 移动白色矩形的结构化画面（BGR）。"""
    rng = np.random.default_rng(seed + idx)
    base = np.full((SIZE[1], SIZE[0], 3), color[::-1], dtype=np.uint8)  # RGB->BGR
    x, y = (idx * 5) % 80, (idx * 4) % 80
    base[y:y + 28, x:x + 28] = (255, 255, 255)
    if noise > 0:
        base = np.clip(base.astype(np.int16) + rng.integers(-noise, noise, base.shape),
                       0, 255).astype(np.uint8)
    if crop:  # 轻微四周裁剪后放回，模拟侵权裁剪变换
        base = base[8:-8, 8:-8]
        base = cv2.resize(base, SIZE)
    return base


def write_video(path, frames):
    writer = cv2.VideoWriter(str(path), FOURCC, FPS, SIZE)
    for f in frames:
        writer.write(f)
    writer.release()


def main():
    # ---- 侵权短视频 ----
    # q1：红色片段（r2 插入段的来源，叠加噪声与裁剪）
    q1_frames = [make_scene((200, 60, 60), i, seed=101, noise=14, crop=True)
                 for i in range(N_FRAMES)]
    write_video(QUERY_DIR / "q1.mp4", q1_frames)

    # q2：绿色场景；q3：蓝色场景，与 refer 无同源片段
    q2_frames = [make_scene((60, 180, 60), i, seed=102) for i in range(N_FRAMES)]
    write_video(QUERY_DIR / "q2.mp4", q2_frames)
    q3_frames = [make_scene((60, 80, 200), i, seed=103) for i in range(N_FRAMES)]
    write_video(QUERY_DIR / "q3.mp4", q3_frames)

    # ---- 版权长视频 ----
    r1_frames = [make_scene((120, 120, 120), i, seed=201) for i in range(N_FRAMES)]
    write_video(REFER_DIR / "r1.mp4", r1_frames)

    # r2：灰底场景，第 6~15 帧插入与 q1 同源的红色片段（加少量噪声）
    r2_frames = []
    for i in range(N_FRAMES):
        if 6 <= i <= 15:
            r2_frames.append(make_scene((200, 60, 60), i, seed=101, noise=8))
        else:
            r2_frames.append(make_scene((120, 120, 120), i, seed=202))
    write_video(REFER_DIR / "r2.mp4", r2_frames)

    r3_frames = [make_scene((90, 90, 90), i, seed=203) for i in range(N_FRAMES)]
    write_video(REFER_DIR / "r3.mp4", r3_frames)

    print(f"已生成视频：query={len(list(QUERY_DIR.glob('*.mp4')))}，"
          f"refer={len(list(REFER_DIR.glob('*.mp4')))}")


if __name__ == "__main__":
    main()

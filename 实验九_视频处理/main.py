# -*- coding: utf-8 -*-
"""实验九：用 PyTorch 进行视频处理 —— 短视频版权检测主程序。

两种运行方式：
1. 真实数据集（CCF 视频版权检测开源数据集）：
       python main.py --data-root ./data
2. 无真实数据时的内置演示（自动生成模拟帧，验证完整流水线）：
       python main.py --demo
"""
import argparse
import csv
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

import config
from keyframe_extractor import KeyFrameExtractor
from feature_extractor import Img2Vec
from similarity import l2_normalize
from train import train


# ----------------------------- 真实数据流程 -----------------------------
def run_real(data_root, frames_root, batch_size):
    data_root = Path(data_root)
    query_dir, refer_dir = data_root / "query", data_root / "refer"
    extractor = KeyFrameExtractor(frames_root)

    print("==> 抽取短视频关键帧")
    q_frames, q_times = extractor.extract_all(query_dir)
    print("==> 抽取长视频关键帧")
    r_frames, r_times = extractor.extract_all(refer_dir)

    if not q_frames or not r_frames:
        raise FileNotFoundError(
            f"未在 {query_dir} / {refer_dir} 下找到 MP4 视频，可改用 --demo 跑通流程。"
        )

    print("==> ResNet-18 提取帧特征")
    encoder = Img2Vec(batch_size=batch_size)
    vid2features = {}
    for frames in (q_frames, r_frames):
        for vid, paths in frames.items():
            vid2features[vid] = l2_normalize(encoder.get_vec(paths))

    results = train(vid2features, list(q_frames), list(r_frames), q_times, r_times)
    save_results(results, data_root / "predictions.csv")
    return results


def save_results(results, out_path):
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["query_video", "refer_video", "query_ms", "refer_ms", "score"])
        for q_vid, (r_vid, tq, tr, score, _) in results.items():
            if r_vid is None:
                writer.writerow([q_vid, "未匹配", "", "", "0.0000"])
            else:
                writer.writerow([q_vid, r_vid, f"{tq[0]}-{tq[1]}",
                                 f"{tr[0]}-{tr[1]}", f"{score:.4f}"])
    print(f"==> 预测结果已保存：{out_path}")


# ----------------------------- 内置演示流程 -----------------------------
def _make_frame(out_dir, vid, idx, color, seed, copied=None):
    """生成一张结构化模拟帧：纯色底 + 位置随帧号变化的白色矩形。

    copied 为另一张图时复制其内容并叠加少量噪声，模拟“长视频截取了短视频片段”。
    """
    out_path = Path(out_dir) / f"{vid}_{idx:05d}.jpg"
    rng = np.random.default_rng(seed + idx)
    if copied is not None:
        arr = np.asarray(copied, dtype=np.int16)
        arr = np.clip(arr + rng.integers(-12, 12, arr.shape), 0, 255).astype(np.uint8)
    else:
        arr = np.full((64, 64, 3), color, dtype=np.uint8)
        x, y = (idx * 4) % 40, (idx * 3) % 40
        arr[y:y + 16, x:x + 16] = 255
    Image.fromarray(arr).save(out_path)
    return out_path


def _histogram_features(paths, bins=8):
    """演示专用轻量特征：RGB 三通道颜色直方图（真实数据使用 ResNet-18 提取）。"""
    feats = []
    for p in paths:
        arr = np.asarray(Image.open(p).convert("RGB"), dtype=np.float32) / 255.0
        hist = [np.histogram(arr[:, :, ch], bins=bins, range=(0, 1))[0] for ch in range(3)]
        feats.append(np.concatenate(hist))
    return l2_normalize(np.asarray(feats, dtype=np.float32))


def run_demo(batch_size, n_frames=10):
    tmp = Path(tempfile.mkdtemp(prefix="video_demo_"))
    print(f"==> 演示数据目录：{tmp}")

    # 各视频帧底色（RGB），便于演示特征聚类
    q_colors = {"q1": (200, 60, 60), "q2": (60, 180, 60), "q3": (60, 80, 200)}
    r_colors = {"r1": (120, 120, 120), "r2": (120, 120, 120), "r3": (90, 90, 90)}

    q_dir, r_dir = tmp / "query", tmp / "refer"
    q_dir.mkdir(), r_dir.mkdir()
    q_frames, q_times, r_frames, r_times = {}, {}, {}, {}

    q_imgs = {}
    for qi, (vid, color) in enumerate(q_colors.items(), start=1):
        paths, imgs = [], []
        for idx in range(n_frames):
            p = _make_frame(q_dir, vid, idx, color, seed=qi * 100)
            paths.append(p)
            imgs.append(Image.open(p).convert("RGB"))
        q_frames[vid], q_times[vid] = paths, [i * 0.5 for i in range(n_frames)]
        q_imgs[vid] = imgs

    for ri, (vid, color) in enumerate(r_colors.items(), start=1):
        paths, imgs = [], []
        for idx in range(n_frames):
            copied = None
            # r2 复制 q1 的第 2~7 帧（加噪声），模拟“长视频包含侵权片段”
            if vid == "r2" and 2 <= idx <= 7:
                copied = q_imgs["q1"][idx]
            p = _make_frame(r_dir, vid, idx, color, seed=ri * 100, copied=copied)
            paths.append(p)
            imgs.append(Image.open(p).convert("RGB"))
        r_frames[vid], r_times[vid] = paths, [i * 0.5 for i in range(n_frames)]

    # 2) 演示用直方图特征 + L2 归一化；真实数据替换为 Img2Vec ResNet-18 特征
    vid2features = {}
    for frames in (q_frames, r_frames):
        for v, paths in frames.items():
            vid2features[v] = _histogram_features(paths)

    results = train(vid2features, list(q_frames), list(r_frames),
                    q_times, r_times, min_sim=0.7)

    # 3) 演示真值对照：q1 的侵权片段来自 r2
    print("==> 演示真值：q1 对应 r2（含复制片段）；预期 q1 -> r2")
    return results


def parse_args():
    parser = argparse.ArgumentParser(description="实验九：PyTorch 视频版权检测")
    parser.add_argument("--demo", action="store_true", help="使用内置模拟数据跑通完整流程")
    parser.add_argument("--data-root", default=str(config.DATA_ROOT), help="真实数据集根目录")
    parser.add_argument("--frames-root", default=str(config.FRAME_ROOT), help="关键帧输出目录")
    parser.add_argument("--batch-size", type=int, default=config.BATCH_SIZE)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    if args.demo:
        run_demo(args.batch_size)
    else:
        run_real(args.data_root, args.frames_root, args.batch_size)

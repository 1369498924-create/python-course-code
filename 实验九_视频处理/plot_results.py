# -*- coding: utf-8 -*-
"""根据内置演示数据复现特征与匹配结果，生成报告配图。

输出（位于 outputs/ 目录）：
1. similarity_heatmap.png  query 短视频 × refer 长视频 的视频级相似度热力图；
2. alignment_timeline.png  最优匹配 q1 -> r2 的帧级对齐时序示意图；
3. predictions.csv         演示模式下的匹配结果（与真实数据流程同列结构）。
"""
import csv
import tempfile
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

import main
from similarity import l2_normalize, cal_dists
from train import train

# 中文字体设置，避免图中中文乱码
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

OUT_DIR = Path(__file__).parent / "outputs"
OUT_DIR.mkdir(exist_ok=True)


def build_demo(n_frames=10):
    """复现 main.run_demo 中的模拟帧与轻量直方图特征。"""
    tmp = Path(tempfile.mkdtemp(prefix="video_demo_plot_"))
    q_dir, r_dir = tmp / "query", tmp / "refer"
    q_dir.mkdir(), r_dir.mkdir()

    q_colors = {"q1": (200, 60, 60), "q2": (60, 180, 60), "q3": (60, 80, 200)}
    r_colors = {"r1": (120, 120, 120), "r2": (120, 120, 120), "r3": (90, 90, 90)}

    q_frames, q_times, r_frames, r_times = {}, {}, {}, {}
    q_imgs = {}

    for qi, (vid, color) in enumerate(q_colors.items(), start=1):
        paths, imgs = [], []
        for idx in range(n_frames):
            p = main._make_frame(q_dir, vid, idx, color, seed=qi * 100)
            paths.append(p)
            imgs.append(Image.open(p).convert("RGB"))
        q_frames[vid], q_times[vid] = paths, [i * 0.5 for i in range(n_frames)]
        q_imgs[vid] = imgs

    for ri, (vid, color) in enumerate(r_colors.items(), start=1):
        paths, imgs = [], []
        for idx in range(n_frames):
            copied = q_imgs["q1"][idx] if vid == "r2" and 2 <= idx <= 7 else None
            p = main._make_frame(r_dir, vid, idx, color, seed=ri * 100, copied=copied)
            paths.append(p)
            imgs.append(Image.open(p).convert("RGB"))
        r_frames[vid], r_times[vid] = paths, [i * 0.5 for i in range(n_frames)]

    vid2features = {}
    for frames in (q_frames, r_frames):
        for v, paths in frames.items():
            vid2features[v] = main._histogram_features(paths)

    results = train(vid2features, list(q_frames), list(r_frames),
                    q_times, r_times, min_sim=0.7)
    return vid2features, q_frames, r_frames, results


def video_similarity_matrix(vid2features, q_vids, r_vids):
    """视频级相似度：query 每帧在参考视频中取最大余弦相似度，再按帧取均值。"""
    mat = np.zeros((len(q_vids), len(r_vids)))
    for i, q in enumerate(q_vids):
        qf = vid2features[q]
        for j, r in enumerate(r_vids):
            rf = vid2features[r]
            _, _, sorted_dists = cal_dists(qf, rf)
            sims = 1.0 - sorted_dists[:, 0]      # 每帧最近邻相似度
            mat[i, j] = sims.mean()
    return mat


def plot_heatmap(mat, q_vids, r_vids):
    fig, ax = plt.subplots(figsize=(6.2, 4.6))
    im = ax.imshow(mat, cmap="YlOrRd", vmin=0, vmax=1)
    ax.set_xticks(range(len(r_vids)), r_vids)
    ax.set_yticks(range(len(q_vids)), q_vids)
    ax.set_xlabel("版权长视频 refer")
    ax.set_ylabel("侵权短视频 query")
    ax.set_title("视频级余弦相似度矩阵（演示数据）")
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            ax.text(j, i, f"{mat[i, j]:.3f}", ha="center", va="center",
                    color="black" if mat[i, j] < 0.7 else "white")
    fig.colorbar(im, ax=ax, label="平均最近邻余弦相似度")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "similarity_heatmap.png", dpi=160)
    plt.close(fig)


def plot_alignment(results, q_vid="q1"):
    r_vid, q_seg, r_seg, score, pairs = results[q_vid]
    pairs = pairs or []
    fig, ax = plt.subplots(figsize=(8.2, 3.6))

    # 两条时间轴：上方 refer，下方 query
    ax.hlines(1, 0, 9.5, color="#888", lw=2)
    ax.hlines(0, 0, 9.5, color="#888", lw=2)
    ax.text(-0.6, 1, r_vid, va="center", ha="right", fontsize=11)
    ax.text(-0.6, 0, q_vid, va="center", ha="right", fontsize=11)

    for qf, rf in pairs:
        ax.plot([rf, qf], [1, 0], color="#d9534f", lw=1.2, alpha=0.8)
        ax.scatter(rf, 1, color="#d9534f", zorder=3, s=35)
        ax.scatter(qf, 0, color="#d9534f", zorder=3, s=35)

    ax.set_yticks([0, 1], [q_vid, r_vid])
    ax.set_xlabel("关键帧序号")
    ax.set_title(f"帧级对齐时序：{q_vid} -> {r_vid}（对齐得分={score:.3f}）")
    ax.set_ylim(-0.5, 1.5)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "alignment_timeline.png", dpi=160)
    plt.close(fig)


def save_predictions(results):
    out = OUT_DIR / "predictions.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["query_video", "refer_video", "query_ms", "refer_ms", "score"])
        for q_vid, (r_vid, tq, tr, score, _) in results.items():
            if r_vid is None:
                w.writerow([q_vid, "未匹配", "", "", "0.0000"])
            else:
                w.writerow([q_vid, r_vid, f"{tq[0]}-{tq[1]}",
                            f"{tr[0]}-{tr[1]}", f"{score:.4f}"])
    return out


if __name__ == "__main__":
    vid2features, q_frames, r_frames, results = build_demo()
    q_vids, r_vids = list(q_frames), list(r_frames)

    mat = video_similarity_matrix(vid2features, q_vids, r_vids)
    plot_heatmap(mat, q_vids, r_vids)
    plot_alignment(results, "q1")
    csv_path = save_predictions(results)

    print("相似度矩阵：")
    print("        " + "  ".join(f"{r:>7}" for r in r_vids))
    for i, q in enumerate(q_vids):
        print(f"{q:>5}  " + "  ".join(f"{mat[i, j]:7.3f}" for j in range(len(r_vids))))
    print(f"配图已保存至 {OUT_DIR}")
    print(f"结果表：{csv_path}")

# -*- coding: utf-8 -*-
"""对 data/ 下的合成视频跑 ResNet-18 特征，生成真实流程相似度矩阵热力图。"""
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config
from keyframe_extractor import KeyFrameExtractor
from feature_extractor import Img2Vec
from similarity import l2_normalize, cal_dists

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

BASE_DIR = Path(__file__).parent
OUT_DIR = BASE_DIR / "outputs"


def main():
    extractor = KeyFrameExtractor(config.FRAME_ROOT)
    q_frames, q_times = extractor.extract_all(config.QUERY_DIR)
    r_frames, r_times = extractor.extract_all(config.REFER_DIR)

    encoder = Img2Vec(batch_size=config.BATCH_SIZE)
    vid2features = {}
    for frames in (q_frames, r_frames):
        for vid, paths in frames.items():
            vid2features[vid] = l2_normalize(encoder.get_vec(paths))

    q_vids, r_vids = list(q_frames), list(r_frames)
    mat = np.zeros((len(q_vids), len(r_vids)))
    for i, q in enumerate(q_vids):
        qf = vid2features[q]
        for j, r in enumerate(r_vids):
            rf = vid2features[r]
            _, _, sorted_dists = cal_dists(qf, rf)
            mat[i, j] = (1.0 - sorted_dists[:, 0]).mean()

    fig, ax = plt.subplots(figsize=(6.2, 4.6))
    im = ax.imshow(mat, cmap="YlOrRd", vmin=0, vmax=1)
    ax.set_xticks(range(len(r_vids)), r_vids)
    ax.set_yticks(range(len(q_vids)), q_vids)
    ax.set_xlabel("版权长视频 refer")
    ax.set_ylabel("侵权短视频 query")
    ax.set_title("ResNet-18 特征视频级余弦相似度矩阵（合成视频）")
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            ax.text(j, i, f"{mat[i, j]:.3f}", ha="center", va="center",
                    color="black" if mat[i, j] < 0.7 else "white")
    fig.colorbar(im, ax=ax, label="平均最近邻余弦相似度")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "real_resnet_heatmap.png", dpi=160)
    plt.close(fig)

    print("ResNet 相似度矩阵：")
    print("        " + "  ".join(f"{r:>7}" for r in r_vids))
    for i, q in enumerate(q_vids):
        print(f"{q:>5}  " + "  ".join(f"{mat[i, j]:7.3f}" for j in range(len(r_vids))))


if __name__ == "__main__":
    main()

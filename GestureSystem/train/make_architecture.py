# -*- coding: utf-8 -*-
"""生成报告用的系统总体架构图（matplotlib 绘制，字号与配色统一）。"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                       # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch   # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs" / "report_assets" / "architecture.png"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

TOP = [
    ("视频源抽象\n摄像头 / 本地视频\n图片文件夹", "#dbeafe"),
    ("YOLOv5n 手部检测\n（ONNX Runtime）\nnc=1、480×480", "#bbf7d0"),
    ("裁剪对齐\n外扩 pad 10%\n112×112", "#fde68a"),
    ("ResNet18 手势分类\n（ONNX Runtime）\n0~9 十类", "#fbcfe8"),
    ("结果汇总\n单/双手\n加法", "#e9d5ff"),
    ("PyQt5 界面\n显示", "#fecaca"),
]
BOTTOM = [
    ("离线训练\nYOLOv5 + ResNet18\n(.pt 权重)", "#fef3c7"),
    ("配置模块 config/\nyaml 统一管理\n模型/阈值/抽帧", "#e0e7ff"),
    ("日志模块 utils/\n滚动备份 1MB×5", "#dcfce7"),
    ("视频源模块 video/\n抽帧频率可配", "#cffafe"),
    ("推理线程\nQThread\n信号槽回传", "#fae8ff"),
]


def box(ax, x, y, w, h, text, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                linewidth=1.0, edgecolor="#4b5563", facecolor=color))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=9.2, color="#111827")


def arrow(ax, x1, y1, x2, y2, text=""):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=12,
                                 linewidth=1.2, color="#374151", shrinkA=2, shrinkB=2))
    if text:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.16, text, ha="center", fontsize=8.2,
                color="#374151", bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"))


def main() -> None:
    fig, ax = plt.subplots(figsize=(14.66, 5.0), dpi=150)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 33)
    ax.axis("off")

    w, h = 14.2, 7.2
    y_top = 22.0
    gap = (100 - 6 * w) / 7
    for i, (text, color) in enumerate(TOP):
        x = gap + i * (w + gap)
        box(ax, x, y_top, w, h, text, color)
        if i:
            arrow(ax, x - gap + 0.1, y_top + h / 2, x, y_top + h / 2)
    ax.text(50, 31.6, "手势识别系统总体架构（检测 → 裁剪 → 分类 → 显示）",
            ha="center", fontsize=13, fontweight="bold")
    ax.text(0.6, 20.4, "在线推理", fontsize=9, color="#6b7280")

    # 底部支撑模块
    w2 = 16.0
    gap2 = (100 - 5 * w2) / 6
    y_bot = 3.0
    for i, (text, color) in enumerate(BOTTOM):
        x = gap2 + i * (w2 + gap2)
        box(ax, x, y_bot, w2, 6.0, text, color)
    ax.text(0.6, 1.4, "离线训练与工程支撑", fontsize=9, color="#6b7280")
    ax.text(50, 18.6, "两个模型均导出为 ONNX（models/*.onnx），onnxsim 简化并逐元素校验一致性",
            ha="center", fontsize=8.6, color="#374151")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, bbox_inches="tight", facecolor="white")
    print("已生成", OUT)


if __name__ == "__main__":
    main()

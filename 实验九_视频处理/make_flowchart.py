# -*- coding: utf-8 -*-
"""绘制短视频版权检测整体流水线框图，输出 outputs/flowchart.png。"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

OUT = Path(__file__).parent / "outputs" / "flowchart.png"

# 两行流水线节点：(文本, 颜色)
row1 = [
    ("数据准备\nquery/refer MP4", "#dbeafe"),
    ("关键帧提取\nI 帧 + 时间戳", "#dbeafe"),
    ("ResNet-18\n帧特征 512 维", "#dbeafe"),
    ("L2 归一化\n单位化特征向量", "#dbeafe"),
]
row2 = [
    ("余弦相似度\n矩阵计算", "#fef3c7"),
    ("初筛 Top20\n最近邻距离求和", "#fef3c7"),
    ("DAG 帧级对齐\n最长路径细筛", "#fef3c7"),
    ("输出匹配长视频\n+ 起止时间段", "#dcfce7"),
]


def draw_box(ax, x, y, text, color, w=1.7, h=0.9):
    box = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.05,rounding_size=0.12",
                          linewidth=1.2, edgecolor="#334155", facecolor=color)
    ax.add_patch(box)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
            fontsize=10, color="#0f172a")


def arrow(ax, p1, p2):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=16,
                                 linewidth=1.3, color="#334155"))


fig, ax = plt.subplots(figsize=(11.5, 3.4))
ax.set_xlim(0, 12)
ax.set_ylim(0, 3.2)
ax.axis("off")

w, h = 1.7, 0.9
gap = 0.35
x0, y1, y2 = 0.2, 1.9, 0.5
for i, (text, color) in enumerate(row1):
    x = x0 + i * (w + gap)
    draw_box(ax, x, y1, text, color, w, h)
    if i < len(row1) - 1:
        arrow(ax, (x + w, y1 + h / 2), (x + w + gap, y1 + h / 2))

for i, (text, color) in enumerate(row2):
    x = x0 + i * (w + gap)
    draw_box(ax, x, y2, text, color, w, h)
    if i < len(row2) - 1:
        arrow(ax, (x + w, y2 + h / 2), (x + w + gap, y2 + h / 2))

# 第一行末尾折到第二行开头：下行 -> 左拐 -> 下行
top4_x = x0 + 3 * (w + gap) + w / 2
bot1_x = x0 + w / 2
ax.plot([top4_x, top4_x], [y1, 1.35], color="#334155", linewidth=1.3)
ax.plot([top4_x, bot1_x], [1.35, 1.35], color="#334155", linewidth=1.3)
arrow(ax, (bot1_x, 1.35), (bot1_x, y2 + h))
ax.text((top4_x + bot1_x) / 2, 1.42, "帧特征送入相似度匹配", ha="center",
        fontsize=9, color="#64748b")

ax.set_title("短视频版权检测流水线：关键帧提取 → 帧特征表示 → 两级相似度匹配",
             fontsize=12, pad=10)
fig.tight_layout()
fig.savefig(OUT, dpi=160, bbox_inches="tight")
print("流程图已保存：", OUT)

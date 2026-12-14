# -*- coding: utf-8 -*-
"""
把训练日志画成实验报告用的图：
1. 训练损失 loss 随步数变化曲线（并标出每轮的验证准确率）
2. 各轮验证集准确率对比柱状图
运行：python plot_results.py
"""

import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, "output", "bert_sst2", "trainer_log.json")
OUT_DIR = os.path.join(BASE_DIR, "output", "plots")
os.makedirs(OUT_DIR, exist_ok=True)

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

with open(LOG_PATH, "r", encoding="utf-8") as f:
    logs = json.load(f)

steps = [x["step"] for x in logs if "loss" in x]
losses = [x["loss"] for x in logs if "loss" in x]
evals = [(x["epoch"], x["eval_acc"], x.get("eval_loss", None))
         for x in logs if "eval_acc" in x]
final_step = max(steps) if steps else 1
num_epochs = max([e for e, _, _ in evals]) if evals else 1

fig, ax1 = plt.subplots(figsize=(8, 4.2), dpi=150)
ax1.plot(steps, losses, color="#2f6db3", lw=1.2, label="训练损失 loss")
ax1.set_xlabel("训练步数 (step)")
ax1.set_ylabel("交叉熵损失 loss", color="#2f6db3")
ax1.grid(alpha=0.3)

ax2 = ax1.twinx()
ax2.set_ylabel("验证集准确率 acc (%)", color="#c0504d")
if evals:
    # 把“轮次”换算成对应的训练步数，避免两套 x 轴不一致
    xs = [e / num_epochs * final_step for e, _, _ in evals]
    ys = [a * 100 for _, a, _ in evals]
    ax2.plot(xs, ys, "o-", color="#c0504d", lw=1.5, label="验证集准确率")
    for x, y in zip(xs, ys):
        ax2.annotate(f"{y:.2f}%", (x, y), textcoords="offset points",
                     xytext=(0, 10), ha="center", color="#c0504d", fontsize=9)
ax2.set_ylim(0, 100)
ax1.set_xlim(0, final_step * 1.04)

ax1.set_title("BERT 微调训练过程：损失下降与验证准确率")
fig.tight_layout(pad=1.2)
fig.savefig(os.path.join(OUT_DIR, "training_curve.png"))

if evals:
    fig2, ax = plt.subplots(figsize=(4.6, 3.4), dpi=150)
    epochs = [f"第{int(e)}轮" if float(e).is_integer() else f"{e:.1f}轮" for e, _, _ in evals]
    accs = [a * 100 for _, a, _ in evals]
    bars = ax.bar(epochs, accs, color=["#7f9fc4", "#4f81bd", "#1f4e79"][:len(accs)])
    for b, a in zip(bars, accs):
        ax.text(b.get_x() + b.get_width() / 2, a + 1, f"{a:.2f}%", ha="center", fontsize=9)
    ax.set_ylim(0, 100)
    ax.set_ylabel("dev 准确率 (%)")
    ax.set_title("各轮验证集准确率")
    ax.grid(axis="y", alpha=0.3)
    fig2.tight_layout()
    fig2.savefig(os.path.join(OUT_DIR, "eval_acc_bar.png"))

print("图表已保存到", OUT_DIR)

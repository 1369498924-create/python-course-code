# -*- coding: utf-8 -*-
"""
train_classifier.py
===================
任务二：训练手势数字 0-9 识别模型（ResNet18 + 迁移学习）。

数据组织
--------
课程提供的数据：
    GestureAll/train/{0..9}/*.jpg     共 5364 张（按数字分目录）
    GestureAll/test/{0..9}/*.jpg      共 348 张
本脚本按 9:1 从 train 中分层划分训练集/验证集，test 目录作为最终测试集
（不参与任何训练与调参），保证测试指标客观。

训练策略
--------
* 结构：ResNet18（ImageNet 预训练权重），把 fc 换成 10 类输出（迁移学习）。
* 输入：112×112，与后续 ONNX 部署、系统裁剪输入尺寸完全一致。
* 增强：RandomResizedCrop(0.85~1.0) + 旋转 ±10° + 颜色抖动 + 随机擦除。
  （不做水平翻转：左右翻转会把某些手势变成无意义的手型，属于破坏标签的增强）
* 损失：交叉熵 + label smoothing 0.1；优化器 AdamW；余弦退火学习率。
输出
----
    models/gesture_cls_best.pt        最佳权重
    runs/cls/curve.png                训练/验证曲线
    runs/cls/confusion_matrix.png     混淆矩阵
    runs/cls/metrics.json             各项指标（accuracy / P / R / F1）
    runs/cls/misclassified.jpg        错分样例可视化
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Subset
from torchvision import datasets, models, transforms

# 让脚本既能被 IDE 直接运行，也能在命令行运行
import sys
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from utils.drawing import make_grid                 # noqa: E402
from utils.logger import get_logger, setup_logging  # noqa: E402
from core.image_utils import imwrite_unicode        # noqa: E402
from config.settings import load_config             # noqa: E402

DATA_ROOT = Path(r"C:\Users\方越\Desktop\智能设计与开发期末大作业\GestureAll")
CLASSES = [str(i) for i in range(10)]


def build_transforms(img_size: int):
    """训练/验证两套预处理：验证集只做 resize，保证评估稳定。"""
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(img_size, scale=(0.85, 1.0), ratio=(0.85, 1.15)),
        transforms.RandomRotation(10),
        transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.2, hue=0.03),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        transforms.RandomErasing(p=0.15, scale=(0.02, 0.08)),
    ])
    val_tf = transforms.Compose([
        transforms.Resize((img_size, img_size)),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    return train_tf, val_tf


def stratified_split(dataset: datasets.ImageFolder, val_ratio: float, seed: int
                     ) -> tuple[list[int], list[int]]:
    """按类别分层划分训练/验证下标，保证每类在验证集中都有样本。"""
    rng = np.random.default_rng(seed)
    targets = np.array(dataset.targets)
    train_idx, val_idx = [], []
    for c in range(len(dataset.classes)):
        idx = np.where(targets == c)[0]
        rng.shuffle(idx)
        n_val = max(1, int(len(idx) * val_ratio))
        val_idx += idx[:n_val].tolist()
        train_idx += idx[n_val:].tolist()
    return train_idx, val_idx


def build_model(num_classes: int = 10) -> nn.Module:
    """ResNet18 + 预训练权重，替换最后的全连接层。"""
    model = models.resnet18(weights=models.ResNet18_Weights.IMAGENET1K_V1)
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model


@torch.no_grad()
def evaluate(model: nn.Module, loader: DataLoader, device: torch.device
             ) -> tuple[float, np.ndarray, np.ndarray]:
    """返回 (准确率, 真实标签数组, 预测标签数组)。"""
    model.eval()
    y_true, y_pred = [], []
    for imgs, labels in loader:
        imgs = imgs.to(device, non_blocking=True)
        logits = model(imgs)
        y_pred += logits.argmax(1).cpu().tolist()
        y_true += labels.tolist()
    y_true_a, y_pred_a = np.array(y_true), np.array(y_pred)
    acc = float((y_true_a == y_pred_a).mean()) if len(y_true_a) else 0.0
    return acc, y_true_a, y_pred_a


def plot_curves(history: dict, out_path: Path) -> None:
    """绘制损失与准确率曲线（报告中“训练过程记录”的依据）。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
    plt.rcParams["axes.unicode_minus"] = False
    epochs = range(1, len(history["train_loss"]) + 1)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), dpi=150)

    axes[0].plot(epochs, history["train_loss"], "o-", label="训练损失")
    axes[0].plot(epochs, history["val_loss"], "s-", label="验证损失")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("CrossEntropy Loss")
    axes[0].set_title("损失曲线")
    axes[0].grid(alpha=0.3)
    axes[0].legend()

    axes[1].plot(epochs, [a * 100 for a in history["train_acc"]], "o-", label="训练准确率")
    axes[1].plot(epochs, [a * 100 for a in history["val_acc"]], "s-", label="验证准确率")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Accuracy (%)")
    axes[1].set_title("准确率曲线")
    axes[1].grid(alpha=0.3)
    axes[1].legend()

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)


def plot_confusion(y_true: np.ndarray, y_pred: np.ndarray, out_path: Path) -> np.ndarray:
    """绘制归一化混淆矩阵，并返回原始计数矩阵。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
    plt.rcParams["axes.unicode_minus"] = False

    n = len(CLASSES)
    cm = np.zeros((n, n), dtype=int)
    for t, p in zip(y_true, y_pred):
        cm[t, p] += 1
    cm_norm = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1)

    fig, ax = plt.subplots(figsize=(6.4, 5.4), dpi=150)
    im = ax.imshow(cm_norm, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(n))
    ax.set_yticks(range(n))
    ax.set_xticklabels(CLASSES)
    ax.set_yticklabels(CLASSES)
    ax.set_xlabel("预测标签")
    ax.set_ylabel("真实标签")
    ax.set_title("手势识别混淆矩阵（归一化）")
    for i in range(n):
        for j in range(n):
            v = cm_norm[i, j]
            if v > 0.01:
                ax.text(j, i, f"{v:.2f}", ha="center", va="center",
                        color="white" if v > 0.5 else "black", fontsize=7)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)
    return cm


def per_class_metrics(cm: np.ndarray) -> dict:
    """由混淆矩阵算每类 Precision / Recall / F1。"""
    res = {}
    for i, c in enumerate(CLASSES):
        tp = cm[i, i]
        fp = cm[:, i].sum() - tp
        fn = cm[i, :].sum() - tp
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        res[c] = {"precision": round(float(prec), 4),
                  "recall": round(float(rec), 4),
                  "f1": round(float(f1), 4),
                  "support": int(cm[i, :].sum())}
    return res


def save_misclassified(dataset: datasets.ImageFolder, indices: list[int],
                       y_true: np.ndarray, y_pred: np.ndarray, out_path: Path,
                       max_show: int = 16) -> int:
    """把错分样本拼图保存，便于分析易混类别。"""
    wrong = np.where(y_true != y_pred)[0]
    if len(wrong) == 0:
        return 0
    import cv2
    from core.image_utils import imread_unicode

    tiles = []
    for k in wrong[:max_show]:
        path = dataset.samples[indices[k]][0]
        img = imread_unicode(path)
        if img is None:
            continue
        img = cv2.resize(img, (112, 112), interpolation=cv2.INTER_AREA)
        img = cv2.copyMakeBorder(img, 18, 4, 2, 2, cv2.BORDER_CONSTANT, value=(30, 30, 30))
        txt = f"T{CLASSES[y_true[k]]}/P{CLASSES[y_pred[k]]}"
        cv2.putText(img, txt, (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42,
                    (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(img)
    if tiles:
        imwrite_unicode(out_path, make_grid(tiles, cols=8, tile=(112 + 4, 112 + 22)),
                        [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    return len(wrong)


# ----------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description="训练手势 0-9 分类模型（ResNet18）")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--img-size", type=int, default=112)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--val-ratio", type=float, default=0.1)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--workers", type=int, default=3,
                    help="DataLoader 进程数；Windows 下若取数异常可设为 0（主进程内加载）")
    ap.add_argument("--data-root", type=Path, default=DATA_ROOT)
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "models" / "gesture_cls_best.pt")
    ap.add_argument("--runs", type=Path, default=PROJECT_ROOT / "runs" / "cls")
    args = ap.parse_args()

    log = get_logger("train.cls")
    setup_logging(load_config().logging, PROJECT_ROOT)   # 训练脚本初始化文件+控制台日志
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    log.info("设备：%s | 数据目录：%s", device, args.data_root)

    train_tf, val_tf = build_transforms(args.img_size)
    full = datasets.ImageFolder(str(args.data_root / "train"), transform=train_tf)
    val_ds_raw = datasets.ImageFolder(str(args.data_root / "train"), transform=val_tf)
    test_ds = datasets.ImageFolder(str(args.data_root / "test"), transform=val_tf)
    log.info("类别：%s", full.classes)

    tr_idx, va_idx = stratified_split(full, args.val_ratio, args.seed)
    train_ds = Subset(full, tr_idx)
    val_ds = Subset(val_ds_raw, va_idx)
    log.info("训练集 %d / 验证集 %d / 测试集 %d", len(train_ds), len(val_ds), len(test_ds))

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True,
                              num_workers=args.workers, pin_memory=(device.type == "cuda"),
                              drop_last=True)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False,
                            num_workers=args.workers, pin_memory=(device.type == "cuda"))
    test_loader = DataLoader(test_ds, batch_size=args.batch_size, shuffle=False,
                             num_workers=args.workers, pin_memory=(device.type == "cuda"))

    model = build_model(len(full.classes)).to(device)
    criterion = nn.CrossEntropyLoss(label_smoothing=0.1)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.02)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)

    history = {"train_loss": [], "val_loss": [], "train_acc": [], "val_acc": [], "lr": []}
    best_acc, best_epoch = 0.0, 0
    t_start = time.time()

    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss, correct, total = 0.0, 0, 0
        t_epoch = time.time()
        for step, (imgs, labels) in enumerate(train_loader, start=1):
            imgs, labels = imgs.to(device, non_blocking=True), labels.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            logits = model(imgs)
            loss = criterion(logits, labels)
            loss.backward()
            optimizer.step()

            total_loss += loss.item() * labels.size(0)
            correct += (logits.argmax(1) == labels).sum().item()
            total += labels.size(0)
            # 每 10 个 batch 打印一次进度，便于确认训练没有卡住（Windows 下取数异常时尤其有用）
            if step % 10 == 0:
                log.info("Epoch %2d | batch %3d | loss %.4f | acc %.4f | %.1f img/s",
                         epoch, step, total_loss / total, correct / total,
                         total / max(time.time() - t_epoch, 1e-6))

        train_loss, train_acc = total_loss / total, correct / total
        val_acc, _, val_pred = evaluate(model, val_loader, device)
        # 验证损失（用于曲线，单独前向一次，开销很小）
        model.eval()
        v_loss, v_n = 0.0, 0
        with torch.no_grad():
            for imgs, labels in val_loader:
                imgs, labels = imgs.to(device), labels.to(device)
                v_loss += criterion(model(imgs), labels).item() * labels.size(0)
                v_n += labels.size(0)
        val_loss = v_loss / max(v_n, 1)
        scheduler.step()

        history["train_loss"].append(train_loss)
        history["val_loss"].append(val_loss)
        history["train_acc"].append(train_acc)
        history["val_acc"].append(val_acc)
        history["lr"].append(optimizer.param_groups[0]["lr"])

        if val_acc > best_acc:
            best_acc, best_epoch = val_acc, epoch
            args.out.parent.mkdir(parents=True, exist_ok=True)
            torch.save({"model": "resnet18", "num_classes": len(full.classes),
                        "img_size": args.img_size, "state_dict": model.state_dict(),
                        "val_acc": val_acc, "epoch": epoch}, args.out)

        log.info("Epoch %2d/%d | train_loss %.4f acc %.4f | val_loss %.4f acc %.4f | lr %.5f",
                 epoch, args.epochs, train_loss, train_acc, val_loss, val_acc,
                 optimizer.param_groups[0]["lr"])

    log.info("训练完成，用时 %.1f s，最佳验证准确率 %.4f（第 %d 轮）",
             time.time() - t_start, best_acc, best_epoch)

    # ---------------- 用最佳权重在测试集上评估 ----------------
    ckpt = torch.load(args.out, map_location=device)
    model.load_state_dict(ckpt["state_dict"])
    test_acc, y_true, y_pred = evaluate(model, test_loader, device)
    log.info("测试集准确率：%.4f（%d/%d）", test_acc, int((y_true == y_pred).sum()), len(y_true))

    args.runs.mkdir(parents=True, exist_ok=True)
    plot_curves(history, args.runs / "curve.png")
    cm = plot_confusion(y_true, y_pred, args.runs / "confusion_matrix.png")
    metrics = per_class_metrics(cm)
    n_wrong = save_misclassified(test_ds, list(range(len(test_ds))), y_true, y_pred,
                                 args.runs / "misclassified.jpg")

    # 训练集规模统计，供报告“数据集情况说明”引用
    class_counts = {c: int((np.array(full.targets)[tr_idx] == i).sum())
                    for i, c in enumerate(full.classes)}
    test_counts = {c: int((np.array(test_ds.targets) == i).sum())
                   for i, c in enumerate(test_ds.classes)}

    report = {
        "model": "resnet18 (ImageNet 预训练 + 微调)",
        "input_size": args.img_size,
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "optimizer": f"AdamW lr={args.lr} wd=0.02 cosine",
        "params": sum(p.numel() for p in model.parameters()),
        "train_num": len(train_ds),
        "val_num": len(val_ds),
        "test_num": len(test_ds),
        "train_class_counts": class_counts,
        "test_class_counts": test_counts,
        "best_val_acc": round(best_acc, 4),
        "best_epoch": best_epoch,
        "test_acc": round(test_acc, 4),
        "misclassified": int(n_wrong),
        "per_class": metrics,
        "confusion_matrix": cm.tolist(),
        "history": history,
        "train_seconds": round(time.time() - t_start, 1),
    }
    (args.runs / "metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
    log.info("指标与可视化已保存到 %s", args.runs)


if __name__ == "__main__":
    main()

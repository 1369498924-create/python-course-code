# -*- coding: utf-8 -*-
"""
finetune_camera.py
==================
把 calibrate_camera.py 采到的「本人手势」数据，和课程 GestureAll 训练集混起来微调
ResNet18，专治摄像头下 2/3/4/6/7/8/9 认不准的问题。

思路：
* 以已有的 models/gesture_cls_best.pt 为起点（不从头训，省时且保留原精度）；
* GestureAll 保持 1 份权重，摄像头样本放大 --cam-weight 份，让模型重点适应「你的手 + 你的环境」；
* 数据增广加强：更大尺度抖动、旋转、平移、亮度/对比度、水平镜像（镜像后手势语义不变）、
  随机擦除 —— 镜像增广很关键，能覆盖「摄像头预览镜像」和「换另一只手」的情况；
* 泛化不敢丢：训练后同时在 GestureAll 测试集与摄像头留出集上评估，两个数都要看；
* 导出 models/gesture_cls_camera.onnx（动态 batch），校验与 PyTorch 的 logits 一致。

用法：
    python train/finetune_camera.py                # 默认读 C:\\hand_ds\\gesture_cam
    python train/finetune_camera.py --epochs 8 --cam-weight 25
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import datasets, models, transforms

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.logger import setup_logging                      # noqa: E402

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


# ----------------------------------------------------------------------------
# 数据
# ----------------------------------------------------------------------------
class FolderDataset(Dataset):
    """按「目录名=类别」读取的手势数据集（手势文件夹 0~9）。"""

    def __init__(self, root: Path, tf):
        self.root = Path(root)
        self.tf = tf
        self.samples: list[tuple[Path, int]] = []
        for d in range(10):
            files = sorted(p for p in (self.root / str(d)).glob("*")
                           if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp"})
            for f in files:
                self.samples.append((f, d))
        self.targets = [s[1] for s in self.samples]

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, i: int):
        path, label = self.samples[i]
        img = Image.open(path).convert("RGB")
        return self.tf(img), label


class MixedDataset(Dataset):
    """GestureAll(图片文件夹) + 摄像头样本 的混合数据集，附带采样权重。"""

    def __init__(self, base: Dataset, base_n: int, cam: FolderDataset,
                 cam_weight: float):
        self.base = base
        self.base_n = base_n
        self.cam = cam
        self.weights = [1.0] * base_n + [cam_weight] * len(cam)

    def __len__(self) -> int:
        return self.base_n + len(self.cam)

    def __getitem__(self, i: int):
        if i < self.base_n:
            return self.base[i]
        return self.cam[i - self.base_n]


def build_transforms(img_size: int):
    """微调用的增广：比原训练更狠，覆盖摄像头域差异。"""
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(img_size, scale=(0.55, 1.0), ratio=(0.75, 1.33)),
        transforms.RandomAffine(degrees=12, translate=(0.06, 0.06), scale=(0.9, 1.12)),
        transforms.RandomHorizontalFlip(p=0.5),          # 镜像后手势语义不变，补足左右手/镜像预览
        transforms.ColorJitter(brightness=0.4, contrast=0.4, saturation=0.3, hue=0.06),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
        transforms.RandomErasing(p=0.2, scale=(0.02, 0.12)),
    ])
    val_tf = transforms.Compose([
        transforms.Resize((img_size, img_size)),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])
    return train_tf, val_tf


def build_model(num_classes: int = 10) -> nn.Module:
    model = models.resnet18(weights=None)
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model


@torch.no_grad()
def evaluate(model: nn.Module, loader: DataLoader, device: torch.device
             ) -> tuple[float, np.ndarray, np.ndarray]:
    model.eval()
    preds, gts = [], []
    for x, y in loader:
        x = x.to(device)
        logits = model(x)
        preds.append(logits.argmax(1).cpu().numpy())
        gts.append(y.numpy())
    p = np.concatenate(preds)
    g = np.concatenate(gts)
    return float((p == g).mean()), p, g


def per_class_acc(pred: np.ndarray, gt: np.ndarray) -> dict[str, float]:
    out = {}
    for c in range(10):
        m = gt == c
        out[str(c)] = float((pred[m] == c).mean()) if m.any() else float("nan")
    return out


# ----------------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description="摄像头域自适应微调（分类器）")
    ap.add_argument("--data-root", default=r"C:\hand_ds\gesture", help="GestureAll 根目录")
    ap.add_argument("--cam-root", default=r"C:\hand_ds\gesture_cam", help="摄像头样本目录")
    ap.add_argument("--init", default=str(ROOT / "models" / "gesture_cls_best.pt"))
    ap.add_argument("--out", default=str(ROOT / "models" / "gesture_cls_camera.onnx"))
    ap.add_argument("--ckpt-out", default=str(ROOT / "models" / "gesture_cls_camera.pt"))
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--img-size", type=int, default=112)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--cam-weight", type=float, default=18.0, help="摄像头样本的采样权重倍数")
    ap.add_argument("--holdout", type=float, default=0.2, help="摄像头样本留出比例（用于评估）")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    t0 = time.time()
    device = torch.device(args.device)

    train_tf, val_tf = build_transforms(args.img_size)
    base_root = Path(args.data_root) / "train"
    test_root = Path(args.data_root) / "test"
    cam_root = Path(args.cam_root)

    if not base_root.is_dir():
        print(f"[错误] 找不到 GestureAll 训练集：{base_root}")
        return
    if not cam_root.is_dir() or not any(cam_root.glob("*/")):
        print(f"[错误] 找不到摄像头样本：{cam_root}\n请先运行 python train/calibrate_camera.py")
        return

    base_train = datasets.ImageFolder(str(base_root), transform=train_tf)
    base_test = datasets.ImageFolder(str(test_root), transform=val_tf)

    # 摄像头样本：每类抽 holdout 做验证，其余进训练
    cam_all = FolderDataset(cam_root, train_tf)
    cam_val = FolderDataset(cam_root, val_tf)
    cam_tr_idx, cam_va_idx = [], []
    rng = np.random.default_rng(42)
    for c in range(10):
        idx = [i for i, (_, lb) in enumerate(cam_all.samples) if lb == c]
        rng.shuffle(idx)
        n_val = max(2, int(len(idx) * args.holdout)) if len(idx) >= 6 else len(idx) // 2
        cam_va_idx += idx[:n_val]
        cam_tr_idx += idx[n_val:]
    if not cam_tr_idx:
        print("[错误] 摄像头样本太少（每类至少几张），请重新采集")
        return

    cam_train = FolderDataset(cam_root, train_tf)
    cam_train.samples = [cam_train.samples[i] for i in cam_tr_idx]
    cam_train.targets = [s[1] for s in cam_train.samples]
    cam_val.samples = [cam_val.samples[i] for i in cam_va_idx]
    cam_val.targets = [s[1] for s in cam_val.samples]

    mix = MixedDataset(base_train, len(base_train), cam_train, args.cam_weight)
    sampler = WeightedRandomSampler(mix.weights, num_samples=len(mix), replacement=True)
    train_loader = DataLoader(mix, batch_size=args.batch_size, sampler=sampler,
                              num_workers=args.workers, drop_last=False)
    cam_loader = DataLoader(cam_val, batch_size=args.batch_size, shuffle=False,
                            num_workers=args.workers)
    test_loader = DataLoader(base_test, batch_size=args.batch_size, shuffle=False,
                             num_workers=args.workers)

    print(f"GestureAll 训练 {len(base_train)} 张 | 摄像头训练 {len(cam_train)} 张 "
          f"（留出 {len(cam_val)} 张） | GestureAll 测试 {len(base_test)} 张")

    model = build_model(10).to(device)
    ckpt_path = Path(args.init)
    if ckpt_path.is_file():
        ck = torch.load(str(ckpt_path), map_location=device)
        model.load_state_dict(ck["state_dict"] if "state_dict" in ck else ck)
        print(f"从 {ckpt_path.name} 继续微调")
    else:
        print("[警告] 没有初始权重，改用 ImageNet 预训练权重")
        model = models.resnet18(weights=models.ResNet18_Weights.IMAGENET1K_V1)
        model.fc = nn.Linear(model.fc.in_features, 10)
        model = model.to(device)

    acc0, p0, g0 = evaluate(model, cam_loader, device)
    print(f"微调前：摄像头留出集 {acc0:.2%}")

    crit = nn.CrossEntropyLoss(label_smoothing=0.1)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.02)
    steps = max(1, len(train_loader) * args.epochs)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps)

    hist = {"loss": [], "cam_acc": [], "test_acc": []}
    best_score = -1.0
    best_state: dict | None = None
    for ep in range(1, args.epochs + 1):
        model.train()
        run = 0.0
        n = 0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            opt.zero_grad()
            loss = crit(model(x), y)
            loss.backward()
            opt.step()
            sched.step()
            run += float(loss.item())
            n += 1
        cam_acc, _, _ = evaluate(model, cam_loader, device)
        test_acc, _, _ = evaluate(model, test_loader, device)
        hist["loss"].append(run / max(1, n))
        hist["cam_acc"].append(cam_acc)
        hist["test_acc"].append(test_acc)
        print(f"epoch {ep}/{args.epochs}  loss {run / max(1, n):.4f}  "
              f"摄像头 {cam_acc:.2%}  GestureAll {test_acc:.2%}")
        # 兼顾两头：摄像头留出集为主（0.7），GestureAll 测试集为辅（0.3）
        score = cam_acc * 0.7 + test_acc * 0.3
        if score > best_score:
            best_score = score
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)

    cam_acc, pred, gt = evaluate(model, cam_loader, device)
    test_acc, _, _ = evaluate(model, test_loader, device)
    print(f"\n最终：摄像头留出集 {cam_acc:.2%}（微调前 {acc0:.2%}） | "
          f"GestureAll 测试 {test_acc:.2%}")
    print("摄像头留出集逐类：" + "  ".join(
        f"{k}:{v:.0%}" for k, v in per_class_acc(pred, gt).items() if not np.isnan(v)))

    # ---------------- 导出 ONNX ----------------
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    model.eval().cpu()
    dummy = torch.randn(1, 3, args.img_size, args.img_size)
    torch.onnx.export(model, dummy, str(out), input_names=["input"],
                      output_names=["logits"],
                      dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}},
                      opset_version=12)
    # 简化（可选）
    try:
        import onnx
        from onnxsim import simplify
        m = onnx.load(str(out))
        ms, ok = simplify(m)
        if ok:
            onnx.save(ms, str(out))
    except Exception as exc:                     # noqa: BLE001
        print(f"[提示] onnxsim 跳过：{exc}")

    # 一致性校验
    import onnxruntime as ort
    sess = ort.InferenceSession(str(out), providers=["CPUExecutionProvider"])
    x = torch.randn(3, 3, args.img_size, args.img_size) * 0.5
    with torch.no_grad():
        ref = model(x).numpy()
    got = sess.run(None, {sess.get_inputs()[0].name: x.numpy()})[0]
    diff = float(np.abs(ref - got).max())
    print(f"导出 {out.name}（{out.stat().st_size / 1e6:.1f} MB），"
          f"与 PyTorch logits 最大误差 {diff:.6f}")

    torch.save({"model": "resnet18", "num_classes": 10, "img_size": args.img_size,
                "state_dict": model.state_dict()}, args.ckpt_out)

    report = {
        "init": Path(args.init).name,
        "cam_train": len(cam_train), "cam_holdout": len(cam_val),
        "cam_acc_before": acc0, "cam_acc_after": cam_acc,
        "gestureall_test_acc": test_acc,
        "per_class_cam": per_class_acc(pred, gt),
        "epochs": args.epochs, "cam_weight": args.cam_weight,
        "onnx": out.name, "onnx_max_abs_diff": diff,
        "history": hist, "seconds": round(time.time() - t0, 1),
    }
    rp = ROOT / "runs" / "cls" / "camera_ft.json"
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
        ax[0].plot(hist["loss"], marker="o")
        ax[0].set_title("finetune loss"); ax[0].set_xlabel("epoch")
        ax[1].plot([a * 100 for a in hist["cam_acc"]], marker="o", label="camera holdout")
        ax[1].plot([a * 100 for a in hist["test_acc"]], marker="s", label="GestureAll test")
        ax[1].set_title("accuracy (%)"); ax[1].set_xlabel("epoch"); ax[1].legend()
        fig.tight_layout()
        fig.savefig(ROOT / "runs" / "cls" / "camera_ft_curve.png", dpi=140)
    except Exception:
        pass

    print(f"\n完成，用时 {report['seconds']}s。重新启动 main.py --source camera 即生效。")


if __name__ == "__main__":
    main()

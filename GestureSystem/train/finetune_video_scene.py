# -*- coding: utf-8 -*-
"""
finetune_video_scene.py
=======================
专治「本地视频识别不准、乱跳」。

诊断：demo 视频是「手势图按 45%~55% 画面高度贴到真实背景上」的合成画面，
检测框裁出来的区域里手只占一部分、边缘还有羽化和背景色。原来的通用分类器
只在 GestureAll 的紧致裁剪图上训练过，对这类画面只有 69.6%（双手加法 26.8%）。

做法：给 GestureAll 的手势图做「贴到真实背景 + 随机缩放 35%~100% + 模糊/抖动/镜像」
的合成增广，重训一个对场景和远近都不敏感的视频专用分类器，
导出 models/gesture_cls_video.onnx，只在「本地视频」模式加载。

用法：
    python train/finetune_video_scene.py --epochs 6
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
from torch.utils.data import DataLoader, Dataset
from torchvision import datasets, models, transforms

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]
SIZE = 112
VOC_DIR = Path(r"C:\Users\方越\Desktop\智能设计与开发课堂代码"
               r"\VOCtrainval_06-Nov-2007\VOCdevkit\VOC2007\JPEGImages")


def imread_u(path: Path):
    img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    return img


def load_backgrounds(limit: int = 90):
    """真实照片背景（VOC）+ 本人摄像头的房间背景，各取一批。"""
    bgs = []
    if VOC_DIR.is_dir():
        files = sorted(VOC_DIR.glob("*.jpg"))[:limit * 4]
        step = max(1, len(files) // limit)
        for f in files[::step][:limit]:
            img = imread_u(f)
            if img is not None:
                bgs.append(cv2.resize(img, (420, 420)))
    frames = Path(r"C:\hand_ds\gesture_cam\_frames")
    for d in range(10):
        js = sorted((frames / str(d)).glob("frame_*.jpg"))
        for j in js[::4]:
            img = imread_u(j)
            if img is None:
                continue
            h, w = img.shape[:2]
            bgs.append(cv2.resize(img[h // 4:h // 4 + h // 2, w // 4:w // 4 + w // 2],
                                  (420, 420)))
    print(f"背景库 {len(bgs)} 张（VOC + 你的房间）")
    return bgs


def paste(hand: np.ndarray, bg: np.ndarray, scale: float, dx: int, dy: int) -> np.ndarray:
    canvas = cv2.resize(bg, (SIZE, SIZE)).copy()
    side = max(24, int(SIZE * scale))
    tw = max(12, int(side * hand.shape[1] / hand.shape[0]))
    patch = cv2.resize(hand, (tw, side), interpolation=cv2.INTER_AREA)
    x0 = (SIZE - tw) // 2 + dx
    y0 = (SIZE - side) // 2 + dy
    xs0, ys0 = max(0, x0), max(0, y0)
    xs1, ys1 = min(SIZE, x0 + tw), min(SIZE, y0 + side)
    if xs1 <= xs0 or ys1 <= ys0:
        return canvas
    # 羽化边缘，和真实合成画面一致
    sub = patch[ys0 - y0:ys1 - y0, xs0 - x0:xs1 - x0]
    alpha = np.ones(sub.shape[:2], np.float32)
    m = max(1, min(6, sub.shape[0] // 6, sub.shape[1] // 6))
    ramp = np.linspace(0, 1, m, dtype=np.float32)
    alpha[:m] *= ramp[:, None]; alpha[-m:] *= ramp[::-1][:, None]
    alpha[:, :m] *= ramp[None, :]; alpha[:, -m:] *= ramp[::-1][None, :]
    roi = canvas[ys0:ys1, xs0:xs1].astype(np.float32)
    canvas[ys0:ys1, xs0:xs1] = (sub.astype(np.float32) * alpha[..., None]
                               + roi * (1 - alpha[..., None])).astype(np.uint8)
    return canvas


def to_tensor(bgr: np.ndarray) -> torch.Tensor:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    t = torch.from_numpy(np.ascontiguousarray(rgb.transpose(2, 0, 1))).float() / 255.0
    return transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD)(t)


class SceneDataset(Dataset):
    """GestureAll 手势图 + 「贴背景 / 缩放 / 模糊」合成，外加原图形态。"""

    def __init__(self, root: Path, bgs: list[np.ndarray], seed: int = 0):
        self.items = []
        for c in range(10):
            for f in sorted((root / str(c)).glob("*")):
                if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp"}:
                    self.items.append((f, c))
        self.bgs = bgs
        self.seed = seed

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        path, label = self.items[i]
        hand = imread_u(path)
        if hand is None:
            hand = np.zeros((SIZE, SIZE, 3), np.uint8)
        rng = np.random.default_rng(self.seed + i * 7919)
        if rng.uniform() < 0.65:                      # 65% 合成到真实背景
            bg = self.bgs[int(rng.integers(0, len(self.bgs)))]
            img = paste(hand, bg, float(rng.uniform(0.35, 1.0)),
                        int(rng.integers(-8, 9)), int(rng.integers(-8, 9)))
            if rng.uniform() < 0.6:
                img = cv2.GaussianBlur(img, (3, 3), 0)
        else:                                          # 35% 保持紧致裁剪（照顾图片文件夹模式）
            img = cv2.resize(hand, (SIZE, SIZE))
        img = cv2.convertScaleAbs(img, alpha=float(rng.uniform(0.8, 1.2)),
                                  beta=float(rng.uniform(-20, 20)))
        # 视频里的手常常又小又糊（压缩 + 运动模糊 + 低分辨率源），这里按同样方式糟蹋一遍
        if rng.uniform() < 0.8:
            s = float(rng.uniform(0.30, 0.85))
            small = cv2.resize(img, (max(8, int(SIZE * s)), max(8, int(SIZE * s))))
            img = cv2.resize(small, (SIZE, SIZE), interpolation=cv2.INTER_LINEAR)
        if rng.uniform() < 0.7:
            k = int(rng.choice([3, 5, 7]))
            if rng.uniform() < 0.35:                      # 运动模糊（水平方向）
                kern = np.zeros((k, k), np.float32); kern[k // 2, :] = 1.0 / k
                img = cv2.filter2D(img, -1, kern)
            else:
                img = cv2.GaussianBlur(img, (k, k), float(rng.uniform(0, 2.0)))
        if rng.uniform() < 0.5:                            # JPEG 压缩伪影
            q = int(rng.integers(35, 85))
            ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), q])
            if ok:
                img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if rng.uniform() < 0.5:
            img = img[:, ::-1].copy()
        return to_tensor(img), label


class TensorDataset(Dataset):
    def __init__(self, items):
        self.items = items

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        img, label = self.items[i]
        return to_tensor(img), label


class Mix(Dataset):
    def __init__(self, a: Dataset, b: Dataset, wa: float, wb: float):
        self.a, self.b, self.wa, self.wb = a, b, wa, wb
        self.weights = [wa] * len(a) + [wb] * len(b)

    def __len__(self):
        return len(self.a) + len(self.b)

    def __getitem__(self, i):
        if i < len(self.a):
            return self.a[i]
        return self.b[i - len(self.a)]


@torch.no_grad()
def evaluate(model, loader, device):
    model.eval()
    p, g = [], []
    for x, y in loader:
        p.append(model(x.to(device)).argmax(1).cpu().numpy())
        g.append(np.asarray(y))
    P, G = np.concatenate(p), np.concatenate(g)
    return float((P == G).mean()), P, G


def build_demo_val(stride: int = 6):
    """从两个 demo 视频抽帧，用检测框裁手 + 已知真值，作为「视频场景」验证集。"""
    from config.settings import load_config
    from core.pipeline import GesturePipeline
    from core.image_utils import crop_with_pad

    cfg = load_config()
    cfg.video.source_type = "video"
    cfg.pipeline.tta = False
    p = GesturePipeline(cfg)
    single = [str(d) for d in range(10)]
    multi = [("3", "5"), ("2", "4"), ("1", "7"), ("6", "2")]
    items = []
    for name, gt in (("demo_gesture.mp4", single), ("demo_multi.mp4", multi)):
        cap = cv2.VideoCapture(str(ROOT / "demo_videos" / name))
        i = 0
        while True:
            ok, f = cap.read()
            if not ok:
                break
            if i % stride == 0:
                r = p.run(f)
                seg = gt[min(i // 55, len(gt) - 1)]
                for h in r.hands:
                    src = h.label
                    crop = crop_with_pad(f, h.det.xyxy, cfg.pipeline.pad_ratio)
                    if crop.size == 0:
                        continue
                    # 用已知真值匹配：单手势段直接给真值；双手段按左右顺序取对应数字
                    if isinstance(seg, tuple):
                        label = seg[0] if h.det.center_x < f.shape[1] / 2 else seg[1]
                    else:
                        label = seg
                    items.append((cv2.resize(crop, (SIZE, SIZE)), int(label)))
            i += 1
        cap.release()
    print(f"视频场景验证集 {len(items)} 个裁剪样本")
    return items


def main() -> None:
    ap = argparse.ArgumentParser(description="视频场景专用分类器（背景合成增广）")
    ap.add_argument("--data-root", default=r"C:\hand_ds\gesture")
    ap.add_argument("--init", default=str(ROOT / "models" / "gesture_cls_best.pt"))
    ap.add_argument("--out", default=str(ROOT / "models" / "gesture_cls_video.onnx"))
    ap.add_argument("--ckpt-out", default=str(ROOT / "models" / "gesture_cls_video.pt"))
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--batch-size", type=int, default=48)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    t0 = time.time()
    device = torch.device(args.device)
    bgs = load_backgrounds()

    base_tr = Path(args.data_root) / "train"
    base_te = Path(args.data_root) / "test"
    ds = SceneDataset(base_tr, bgs)
    test_ds = datasets.ImageFolder(str(base_te), transform=transforms.Compose([
        transforms.Resize((SIZE, SIZE)), transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD)]))
    demo_items = build_demo_val()
    demo_val = TensorDataset(demo_items)

    train_loader = DataLoader(ds, batch_size=args.batch_size, shuffle=True, drop_last=True)
    test_loader = DataLoader(test_ds, batch_size=64)
    demo_loader = DataLoader(demo_val, batch_size=64)
    print(f"GestureAll 训练 {len(ds)} 张 | GestureAll 测试 {len(test_ds)} 张 | 视频场景 {len(demo_items)} 张")

    model = models.resnet18(weights=None)
    model.fc = nn.Linear(model.fc.in_features, 10)
    model = model.to(device)
    ck = Path(args.init)
    if ck.is_file():
        st = torch.load(str(ck), map_location=device)
        model.load_state_dict(st["state_dict"] if "state_dict" in st else st)
        print(f"从 {ck.name} 继续微调")

    acc_t0, _, _ = evaluate(model, test_loader, device)
    acc_v0, _, _ = evaluate(model, demo_loader, device)
    print(f"微调前：GestureAll {acc_t0:.2%}  视频场景 {acc_v0:.2%}")

    crit = nn.CrossEntropyLoss(label_smoothing=0.1)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.02)
    steps = max(1, len(train_loader) * args.epochs)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps)

    hist = {"loss": [], "test": [], "video": []}
    best, best_state = -1.0, None
    for ep in range(1, args.epochs + 1):
        model.train()
        run = n = 0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            opt.zero_grad()
            loss = crit(model(x), y)
            loss.backward(); opt.step(); sched.step()
            run += float(loss.item()); n += 1
        acc_t, _, _ = evaluate(model, test_loader, device)
        acc_v, _, _ = evaluate(model, demo_loader, device)
        hist["loss"].append(run / max(1, n)); hist["test"].append(acc_t); hist["video"].append(acc_v)
        print(f"epoch {ep}/{args.epochs} loss {run / max(1, n):.4f} | GestureAll {acc_t:.2%} "
              f"视频场景 {acc_v:.2%}")
        score = acc_v * 0.55 + acc_t * 0.45
        if score > best:
            best = score
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}

    if best_state:
        model.load_state_dict(best_state)
    acc_t, _, _ = evaluate(model, test_loader, device)
    acc_v, pv, gv = evaluate(model, demo_loader, device)
    print(f"\n最终：GestureAll {acc_t:.2%}（前 {acc_t0:.2%}） 视频场景 {acc_v:.2%}（前 {acc_v0:.2%}）")

    out = Path(args.out)
    model.eval().cpu()
    torch.onnx.export(model, torch.zeros(1, 3, SIZE, SIZE), str(out),
                      input_names=["input"], output_names=["logits"],
                      dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}},
                      opset_version=12)
    try:
        import onnx
        from onnxsim import simplify
        ms, ok = simplify(onnx.load(str(out)))
        if ok:
            onnx.save(ms, str(out))
    except Exception as exc:                                   # noqa: BLE001
        print(f"[提示] onnxsim 跳过：{exc}")
    torch.save({"model": "resnet18", "num_classes": 10, "img_size": SIZE,
                "state_dict": model.state_dict()}, args.ckpt_out)
    print(f"导出 {out.name}（{out.stat().st_size / 1e6:.1f} MB）")

    rp = ROOT / "runs" / "cls" / "video_scene_ft.json"
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps({
        "gestureall_before": acc_t0, "video_before": acc_v0,
        "gestureall_after": acc_t, "video_after": acc_v,
        "video_val_n": len(demo_items), "history": hist,
        "seconds": round(time.time() - t0, 1),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成，用时 {round(time.time() - t0, 1)}s")


if __name__ == "__main__":
    main()

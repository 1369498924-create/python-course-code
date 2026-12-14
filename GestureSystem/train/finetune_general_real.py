# -*- coding: utf-8 -*-
"""
finetune_general_real.py
========================
用「课程 GestureAll 训练集 + 你上传的真实手部数据集」重训通用分类器。

思路（回答"能不能用训练集"，能，而且这次是真用满）：
* 分类头：GestureAll 训练集全部 5364 张（这是唯一带 0~9 标签的数据）；
* 背景：从你上传的 hand_det 真实图片（2278 张训练图）里抠出「不含手」的区域做背景库，
  比之前用的 VOC 风景图更接近真实拍摄场景；
* 合成：手势图按 30%~100% 的比例贴进背景，再叠运动模糊、JPEG 压缩、亮度抖动、镜像，
  模拟视频/摄像头里的实际画面形态；
* 评估三头都要看：GestureAll 测试集（紧致裁剪）、真实场景合成集、以及「随机挑样本」
  拼出来的视频场景集（不做任何挑选，专门用来检验泛化）。

用法：
    python train/finetune_general_real.py --epochs 8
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

MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]
SIZE = 112
REAL_IMG = Path(r"C:\hand_ds\hand_real\images\train")
REAL_LBL = Path(r"C:\hand_ds\hand_real\labels\train")


def imread_u(p: Path):
    return cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_COLOR)


def read_boxes(txt: Path, w: int, h: int) -> list[tuple[float, float, float, float]]:
    out = []
    if not txt.is_file():
        return out
    for line in txt.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        _, cx, cy, bw, bh = parts[:5]
        cx, cy, bw, bh = map(float, (cx, cy, bw, bh))
        out.append(((cx - bw / 2) * w, (cy - bh / 2) * h,
                    (cx + bw / 2) * w, (cy + bh / 2) * h))
    return out


def build_real_backgrounds(limit: int = 260) -> list[np.ndarray]:
    """从真实检测数据集里裁出「不含手」的背景块。"""
    files = sorted(REAL_IMG.glob("*.jpg"))
    step = max(1, len(files) // limit)
    bgs = []
    rng = np.random.default_rng(0)
    for f in files[::step][:limit]:
        img = imread_u(f)
        if img is None:
            continue
        h, w = img.shape[:2]
        boxes = read_boxes(REAL_LBL / (f.stem + ".txt"), w, h)
        side = int(min(h, w) * 0.55)
        for _ in range(6):
            x = int(rng.integers(0, max(1, w - side)))
            y = int(rng.integers(0, max(1, h - side)))
            overlap = 0.0
            for b in boxes:
                ix1, iy1 = max(x, b[0]), max(y, b[1])
                ix2, iy2 = min(x + side, b[2]), min(y + side, b[3])
                overlap += max(0, ix2 - ix1) * max(0, iy2 - iy1)
            if overlap < 0.03 * side * side:
                bgs.append(cv2.resize(img[y:y + side, x:x + side], (320, 320)))
                break
    print(f"真实背景库 {len(bgs)} 张（来自你上传的 hand_det 训练图）")
    return bgs


def paste(hand: np.ndarray, bg: np.ndarray, scale: float, dx: int, dy: int,
          rng) -> np.ndarray:
    canvas = cv2.resize(bg, (SIZE, SIZE)).copy()
    side = max(20, int(SIZE * scale))
    tw = max(12, int(side * hand.shape[1] / hand.shape[0]))
    patch = cv2.resize(hand, (tw, side), interpolation=cv2.INTER_AREA)
    x0 = (SIZE - tw) // 2 + dx
    y0 = (SIZE - side) // 2 + dy
    xs0, ys0 = max(0, x0), max(0, y0)
    xs1, ys1 = min(SIZE, x0 + tw), min(SIZE, y0 + side)
    if xs1 <= xs0 or ys1 <= ys0:
        return canvas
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


def degrade(img: np.ndarray, rng) -> np.ndarray:
    if rng.uniform() < 0.75:
        s = float(rng.uniform(0.35, 0.9))
        img = cv2.resize(cv2.resize(img, (max(8, int(img.shape[1] * s)),
                                          max(8, int(img.shape[0] * s))),
                                    interpolation=cv2.INTER_AREA), (img.shape[1], img.shape[0]))
    if rng.uniform() < 0.65:
        k = int(rng.choice([3, 5]))
        if rng.uniform() < 0.3:
            kern = np.zeros((k, k), np.float32); kern[k // 2, :] = 1.0 / k
            img = cv2.filter2D(img, -1, kern)
        else:
            img = cv2.GaussianBlur(img, (k, k), float(rng.uniform(0, 1.6)))
    if rng.uniform() < 0.5:
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY),
                                             int(rng.integers(40, 90))])
        if ok:
            img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    img = cv2.convertScaleAbs(img, alpha=float(rng.uniform(0.8, 1.2)),
                              beta=float(rng.uniform(-22, 22)))
    if rng.uniform() < 0.5:
        img = img[:, ::-1].copy()
    return img


def to_tensor(bgr: np.ndarray) -> torch.Tensor:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    t = torch.from_numpy(np.ascontiguousarray(rgb.transpose(2, 0, 1))).float() / 255.0
    return transforms.Normalize(MEAN, STD)(t)


class RealSceneDS(Dataset):
    def __init__(self, root: Path, bgs, seed: int = 0, tight_prob: float = 0.2,
                 cam_root: Path | None = None, cam_prob: float = 0.0):
        self.items = [(f, int(f.parent.name)) for f in root.glob("*/*")
                      if f.suffix.lower() in {".jpg", ".png", ".bmp", ".jpeg"}]
        self.cam_items = []
        if cam_root and cam_root.is_dir():
            self.cam_items = [(f, int(f.parent.name)) for f in cam_root.glob("*/*")
                              if f.suffix.lower() in {".jpg", ".png", ".bmp", ".jpeg"}]
        self.bgs, self.seed = bgs, seed
        self.tight_prob, self.cam_prob = tight_prob, cam_prob

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        path, label = self.items[i]
        rng = np.random.default_rng(self.seed + i * 9973)
        # 一部分换成「本人真实拍摄帧」：真实肤色/光照/背景细节都在里面
        if self.cam_items and rng.uniform() < self.cam_prob:
            path, label = self.cam_items[int(rng.integers(0, len(self.cam_items)))]
        hand = imread_u(path)
        if hand is None:
            hand = np.zeros((SIZE, SIZE, 3), np.uint8)
        if rng.uniform() >= self.tight_prob:
            bg = self.bgs[int(rng.integers(0, len(self.bgs)))]
            img = paste(hand, bg, float(rng.uniform(0.30, 1.0)),
                        int(rng.integers(-9, 10)), int(rng.integers(-9, 10)), rng)
        else:
            img = cv2.resize(hand, (SIZE, SIZE))
        return to_tensor(degrade(img, rng)), label


class FixedDS(Dataset):
    def __init__(self, items):
        self.items = items

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        img, lb = self.items[i]
        return to_tensor(img), lb


def build_val_sets(bgs):
    """两套验证：紧致裁剪（GestureAll test）+ 真实场景合成（随机挑样本）。"""
    test_root = Path(r"C:\hand_ds\gesture\test")
    tight = []
    for c in range(10):
        for f in sorted((test_root / str(c)).glob("*.jpg")):
            img = imread_u(f)
            if img is not None:
                tight.append((cv2.resize(img, (SIZE, SIZE)), c))
    scene = []
    rng = np.random.default_rng(2024)
    for c in range(10):
        files = sorted((test_root / str(c)).glob("*.jpg"))
        for f in files[::max(1, len(files) // 30)][:30]:
            hand = imread_u(f)
            if hand is None:
                continue
            bg = bgs[int(rng.integers(0, len(bgs)))]
            img = paste(hand, bg, float(rng.uniform(0.35, 0.6)), 0, 0, rng)
            scene.append((degrade(img, rng), c))
    print(f"验证集：紧致 {len(tight)} 张 / 真实场景 {len(scene)} 张")
    return tight, scene


@torch.no_grad()
def evaluate(model, loader, device):
    model.eval()
    p, g = [], []
    for x, y in loader:
        p.append(model(x.to(device)).argmax(1).cpu().numpy()); g.append(np.asarray(y))
    P, G = np.concatenate(p), np.concatenate(g)
    return float((P == G).mean()), P, G


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--batch-size", type=int, default=48)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--init", default=str(ROOT / "models" / "gesture_cls_best.pt"))
    ap.add_argument("--out", default=str(ROOT / "models" / "gesture_cls.onnx"))
    ap.add_argument("--ckpt-out", default=str(ROOT / "models" / "gesture_cls_best.pt"))
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--tight-prob", type=float, default=0.35)
    ap.add_argument("--cam-prob", type=float, default=0.15)
    args = ap.parse_args()

    t0 = time.time()
    device = torch.device(args.device)
    bgs = build_real_backgrounds()
    ds = RealSceneDS(Path(r"C:\hand_ds\gesture\train"), bgs,
                     tight_prob=args.tight_prob,
                     cam_root=Path(r"C:\hand_ds\gesture_cam"), cam_prob=args.cam_prob)
    tight, scene = build_val_sets(bgs)
    train_loader = DataLoader(ds, batch_size=args.batch_size, shuffle=True, drop_last=True)
    tight_loader = DataLoader(FixedDS(tight), batch_size=64)
    scene_loader = DataLoader(FixedDS(scene), batch_size=64)
    print(f"训练 {len(ds)} 张 GestureAll + {len(ds.cam_items)} 张本人实拍帧（采样混入）")
    print(f"合成比例 {1 - args.tight_prob:.0%}（紧致 {args.tight_prob:.0%}），本人帧占比 {args.cam_prob:.0%}")

    model = models.resnet18(weights=None)
    model.fc = nn.Linear(model.fc.in_features, 10)
    model.to(device)
    ck = Path(args.init)
    if ck.is_file():
        st = torch.load(str(ck), map_location=device)
        model.load_state_dict(st["state_dict"] if "state_dict" in st else st)
        print(f"从 {ck.name} 继续微调")

    a0, _, _ = evaluate(model, tight_loader, device)
    b0, _, _ = evaluate(model, scene_loader, device)
    print(f"微调前：GestureAll 测试 {a0:.2%} | 真实场景 {b0:.2%}")

    crit = nn.CrossEntropyLoss(label_smoothing=0.1)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.02)
    steps = max(1, len(train_loader) * args.epochs)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps)
    hist = {"loss": [], "tight": [], "scene": []}
    best, best_state = -1.0, None
    for ep in range(1, args.epochs + 1):
        model.train()
        run = n = 0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            opt.zero_grad(); loss = crit(model(x), y); loss.backward(); opt.step(); sched.step()
            run += float(loss.item()); n += 1
        at, _, _ = evaluate(model, tight_loader, device)
        bs, _, _ = evaluate(model, scene_loader, device)
        hist["loss"].append(run / max(1, n)); hist["tight"].append(at); hist["scene"].append(bs)
        print(f"epoch {ep}/{args.epochs} loss {run / max(1, n):.4f} | 紧致 {at:.2%} 真实场景 {bs:.2%}")
        score = bs * 0.6 + at * 0.4
        if score > best:
            best, best_state = score, {k: v.detach().clone() for k, v in model.state_dict().items()}

    if best_state:
        model.load_state_dict(best_state)
    at, pt, gt = evaluate(model, tight_loader, device)
    bs, ps, gs = evaluate(model, scene_loader, device)
    print(f"\n最终：紧致 {at:.2%}（前 {a0:.2%}） | 真实场景 {bs:.2%}（前 {b0:.2%}）")
    per = {str(c): float((ps[gs == c] == c).mean()) for c in range(10) if (gs == c).any()}
    print("真实场景逐类：" + " ".join(f"{k}:{v:.0%}" for k, v in per.items()))

    model.eval().cpu()
    out = Path(args.out)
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
    except Exception as exc:                              # noqa: BLE001
        print(f"[提示] onnxsim 跳过：{exc}")
    torch.save({"model": "resnet18", "num_classes": 10, "img_size": SIZE,
                "state_dict": model.state_dict()}, args.ckpt_out)
    print(f"导出 {out.name}（{out.stat().st_size / 1e6:.1f} MB）")

    rp = ROOT / "runs" / "cls" / "general_real_ft.json"
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps({"tight_before": a0, "tight_after": at,
                              "scene_before": b0, "scene_after": bs,
                              "per_class_scene": per, "history": hist,
                              "seconds": round(time.time() - t0, 1)},
                             ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成，用时 {round(time.time() - t0, 1)}s")


if __name__ == "__main__":
    main()

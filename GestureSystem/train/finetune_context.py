# -*- coding: utf-8 -*-
"""
finetune_context.py
===================
专治「离远了就全认成 7」。

现象：calibrate 采的数据是近距离、手几乎填满检测框；而实际坐着比手势时，检测框里
手只占一小块（多了手腕、手臂、背景）。分类器对这种「手变小 + 上下文变多」的输入
非常敏感，输出会塌陷到某一个类（实测把 400 帧外扩到 pad=0.6 后，230/400 全被判成 7）。

做法：不重新采集，直接用已有 400 帧原始画面 + 里面的 YOLO 框，合成「不同远近」的样本：
把紧致手部裁剪按 0.45~1.0 的比例贴到 112×112 画布上，背景取自同一帧的非手区域，
再叠亮度/模糊/镜像/随机擦除抖动。这样模型就学会「手大 / 手中 / 手小」都要认对。

用法：
    python train/finetune_context.py --epochs 6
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

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]
SIZE = 112


# ----------------------------------------------------------------------------
# 数据准备
# ----------------------------------------------------------------------------
def read_yolo_box(txt: Path, w: int, h: int):
    if not txt.is_file():
        return None
    parts = txt.read_text(encoding="utf-8").split()
    if len(parts) < 5:
        return None
    cx, cy, bw, bh = map(float, parts[1:5])
    return (max(0.0, (cx - bw / 2) * w), max(0.0, (cy - bh / 2) * h),
            min(w, (cx + bw / 2) * w), min(h, (cy + bh / 2) * h))


def crop_pad(img: np.ndarray, box, pad: float) -> np.ndarray:
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    x1 -= bw * pad; x2 += bw * pad; y1 -= bh * pad; y2 += bh * pad
    h, w = img.shape[:2]
    x1, y1 = int(max(0, x1)), int(max(0, y1))
    x2, y2 = int(min(w, x2)), int(min(h, y2))
    if x2 - x1 < 2 or y2 - y1 < 2:
        return np.zeros((0, 0, 3), np.uint8)
    return img[y1:y2, x1:x2].copy()


def pick_background(img: np.ndarray, box, rng) -> np.ndarray:
    """从同一帧里取一块「不含手」的背景，尺寸随机。"""
    h, w = img.shape[:2]
    x1, y1, x2, y2 = box
    side = int(max(x2 - x1, y2 - y1) * 1.4)
    for _ in range(12):
        bx = int(rng.integers(0, max(1, w - side)))
        by = int(rng.integers(0, max(1, h - side)))
        # 与手框的重叠面积太大就换一个位置
        ix1, iy1 = max(bx, x1), max(by, y1)
        ix2, iy2 = min(bx + side, x2), min(by + side, y2)
        if max(0, ix2 - ix1) * max(0, iy2 - iy1) < 0.05 * side * side:
            return img[by:by + side, bx:bx + side].copy()
    return cv2.resize(img, (160, 160))


def compose(hand: np.ndarray, bg: np.ndarray, scale: float, dx: int, dy: int) -> np.ndarray:
    """把紧致手图按 scale 贴到 112 画布中央（带抖动）。"""
    if bg.shape[0] < 4 or bg.shape[1] < 4:
        bg = np.full((SIZE, SIZE, 3), 120, np.uint8)
    canvas = cv2.resize(bg, (SIZE, SIZE))
    side = int(SIZE * scale)
    hand_r = cv2.resize(hand, (side, side))
    x0 = (SIZE - side) // 2 + dx
    y0 = (SIZE - side) // 2 + dy
    xs0, ys0 = max(0, x0), max(0, y0)
    xs1, ys1 = min(SIZE, x0 + side), min(SIZE, y0 + side)
    if xs1 <= xs0 or ys1 <= ys0:
        return canvas
    canvas[ys0:ys1, xs0:xs1] = hand_r[ys0 - y0:ys1 - y0, xs0 - x0:xs1 - x0]
    return canvas


def to_tensor(bgr: np.ndarray, train: bool, rng=None) -> torch.Tensor:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    t = torch.from_numpy(np.ascontiguousarray(rgb.transpose(2, 0, 1))).float() / 255.0
    t = transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD)(t)
    return t


class ContextDataset(Dataset):
    """合成「不同远近」的手势样本：手在画面里可大可小。"""

    def __init__(self, items: list[tuple[np.ndarray, np.ndarray, int]],
                 train: bool, variants: int = 12, seed: int = 0):
        self.items = items
        self.train = train
        self.variants = max(1, variants) if train else 1
        self.seed = seed

    def __len__(self):
        return len(self.items) * self.variants

    def __getitem__(self, i):
        idx = i // self.variants
        hand, bg, label = self.items[idx]
        rng = np.random.default_rng(self.seed + i * 977)
        if not self.train:
            # 验证：原始紧致裁剪（近距离形态），统一缩放到 112
            return to_tensor(cv2.resize(hand, (SIZE, SIZE)), False), label
        scale = float(rng.uniform(0.42, 1.0))
        dx = int(rng.integers(-7, 8)); dy = int(rng.integers(-7, 8))
        img = compose(hand, bg if rng.uniform() < 0.85 else hand, scale, dx, dy)
        if rng.uniform() < 0.5:
            img = cv2.GaussianBlur(img, (3, 3), 0)
        alpha = float(rng.uniform(0.75, 1.25)); beta = float(rng.uniform(-25, 25))
        img = cv2.convertScaleAbs(img, alpha=alpha, beta=beta)
        if rng.uniform() < 0.5:
            img = img[:, ::-1].copy()
        return to_tensor(img, True), label


class FarDataset(Dataset):
    """验证：手只占一小块（模拟离得远 / 框很松）。"""

    def __init__(self, items: list[tuple[np.ndarray, np.ndarray, int]]):
        self.items = items

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        hand, bg, label = self.items[i]
        return to_tensor(compose(hand, bg, 0.55, 0, 0), False), label


class BaseDataset(Dataset):
    """GestureAll 训练图：同样做「手变小 + 背景」合成，避免两边域差太多。"""

    def __init__(self, root: Path, bgs: list[np.ndarray], seed: int = 0):
        self.ds = datasets.ImageFolder(str(root))
        self.bgs = bgs
        self.seed = seed

    def __len__(self):
        return len(self.ds)

    def __getitem__(self, i):
        path, label = self.ds.samples[i]
        img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
        rng = np.random.default_rng(self.seed + i * 7919)
        if rng.uniform() < 0.45:                 # 近一半样本也贴到真实背景上缩小
            bg = self.bgs[int(rng.integers(0, len(self.bgs)))]
            img = compose(img, bg, float(rng.uniform(0.5, 1.0)),
                          int(rng.integers(-5, 6)), int(rng.integers(-5, 6)))
        if rng.uniform() < 0.5:
            img = cv2.GaussianBlur(img, (3, 3), 0)
        img = cv2.convertScaleAbs(img, alpha=float(rng.uniform(0.8, 1.2)),
                                  beta=float(rng.uniform(-20, 20)))
        if rng.uniform() < 0.5:
            img = img[:, ::-1].copy()
        if img.shape[0] != SIZE or img.shape[1] != SIZE:
            img = cv2.resize(img, (SIZE, SIZE))
        return to_tensor(img, True), label


class Mix(Dataset):
    def __init__(self, base: Dataset, base_w: float, cam: Dataset, cam_w: float):
        self.parts = [(base, len(base), base_w), (cam, len(cam), cam_w)]
        self.total = sum(n for _, n, _ in self.parts)
        self.weights = [w for _, n, w in self.parts for _ in range(n)]

    def __len__(self):
        return self.total

    def __getitem__(self, i):
        for ds, n, _ in self.parts:
            if i < n:
                return ds[i]
            i -= n
        raise IndexError(i)


def build_model(num_classes: int = 10) -> nn.Module:
    m = models.resnet18(weights=None)
    m.fc = nn.Linear(m.fc.in_features, num_classes)
    return m


@torch.no_grad()
def evaluate(model, loader, device):
    model.eval()
    preds, gts = [], []
    for x, y in loader:
        preds.append(model(x.to(device)).argmax(1).cpu().numpy())
        gts.append(y.numpy())
    p, g = np.concatenate(preds), np.concatenate(gts)
    return float((p == g).mean()), p, g


def per_class(p, g):
    return {str(c): float((p[g == c] == c).mean()) for c in range(10) if (g == c).any()}


# ----------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description="远近不变的手势分类器微调")
    ap.add_argument("--frames-root", default=r"C:\hand_ds\gesture_cam\_frames")
    ap.add_argument("--data-root", default=r"C:\hand_ds\gesture")
    ap.add_argument("--init", default=str(ROOT / "models" / "gesture_cls_camera.pt"))
    ap.add_argument("--out", default=str(ROOT / "models" / "gesture_cls_camera.onnx"))
    ap.add_argument("--ckpt-out", default=str(ROOT / "models" / "gesture_cls_camera.pt"))
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--batch-size", type=int, default=48)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--cam-weight", type=float, default=6.0)
    ap.add_argument("--holdout", type=int, default=8, help="每类留出多少帧做验证")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    t0 = time.time()
    device = torch.device(args.device)
    fr = Path(args.frames_root)
    rng = np.random.default_rng(0)

    # 每帧：紧致裁剪(pad 0.10) + 背景块
    items: list[tuple[np.ndarray, np.ndarray, int]] = []
    for c in range(10):
        for jpg in sorted((fr / str(c)).glob("frame_*.jpg")):
            img = cv2.imdecode(np.fromfile(str(jpg), dtype=np.uint8), cv2.IMREAD_COLOR)
            box = read_yolo_box(jpg.with_suffix(".txt"), img.shape[1], img.shape[0])
            if box is None or box[2] - box[0] < 20:
                continue
            hand = crop_pad(img, box, 0.10)
            if hand.size == 0:
                continue
            items.append((hand, pick_background(img, box, rng), c))
    print(f"原始帧可用 {len(items)} 张（每类 {len(items)//10}）")

    tr, va = [], []
    for c in range(10):
        idx = [i for i, (_, _, lb) in enumerate(items) if lb == c]
        n_hold = min(args.holdout, max(2, len(idx) // 4)) if len(idx) >= 6 else len(idx) // 2
        va += idx[:n_hold]          # 按文件名顺序留出（与采集顺序不同类均匀）
        tr += idx[n_hold:]
    tr_items = [items[i] for i in tr]
    va_items = [items[i] for i in va]
    print(f"训练帧 {len(tr_items)} / 验证帧 {len(va_items)}")

    bgs = [it[1] for it in tr_items]
    base_root = Path(args.data_root) / "train"
    base_test = Path(args.data_root) / "test"
    base_ds = BaseDataset(base_root, bgs)
    cam_tr = ContextDataset(tr_items, train=True, variants=12, seed=1)
    cam_va = ContextDataset(va_items, train=False)
    cam_far = FarDataset(va_items)
    test_ds = datasets.ImageFolder(str(base_test), transform=transforms.Compose([
        transforms.Resize((SIZE, SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ]))

    mix = Mix(base_ds, 1.0, cam_tr, args.cam_weight)
    # 采样权重：难类（7 这类"捏指尖"，手一小就糊成一团）额外加权，避免被平均掉
    hard_boost = {7: 3.0, 8: 1.5, 6: 1.5}
    wts = [1.0] * len(base_ds)
    for j in range(len(cam_tr)):
        label = cam_tr.items[j // cam_tr.variants][2]
        wts.append(args.cam_weight * hard_boost.get(label, 1.0))
    sampler = WeightedRandomSampler(wts, num_samples=len(mix), replacement=True)
    train_loader = DataLoader(mix, batch_size=args.batch_size, sampler=sampler)
    va_loader = DataLoader(cam_va, batch_size=args.batch_size)
    far_loader = DataLoader(cam_far, batch_size=args.batch_size)
    test_loader = DataLoader(test_ds, batch_size=args.batch_size)
    print(f"GestureAll {len(base_ds)} 张 | 合成摄像头样本 {len(cam_tr)} 张 | GestureAll 测试 {len(test_ds)} 张")

    model = build_model(10).to(device)
    ck = Path(args.init)
    if ck.is_file():
        st = torch.load(str(ck), map_location=device)
        model.load_state_dict(st["state_dict"] if "state_dict" in st else st)
        print(f"从 {ck.name} 继续微调")

    acc_close0, _, _ = evaluate(model, va_loader, device)
    acc_far0, _, _ = evaluate(model, far_loader, device)
    print(f"微调前：近距离 {acc_close0:.2%}  远距离(手占55%) {acc_far0:.2%}")

    crit = nn.CrossEntropyLoss(label_smoothing=0.1)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.02)
    steps = max(1, len(train_loader) * args.epochs)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps)

    hist = {"loss": [], "close": [], "far": [], "test": []}
    best_score, best_state = -1.0, None
    for ep in range(1, args.epochs + 1):
        model.train()
        run = n = 0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            opt.zero_grad()
            loss = crit(model(x), y)
            loss.backward()
            opt.step()
            sched.step()
            run += float(loss.item()); n += 1
        acc_c, _, _ = evaluate(model, va_loader, device)
        acc_f, pf, gf = evaluate(model, far_loader, device)
        acc_t, _, _ = evaluate(model, test_loader, device)
        hist["loss"].append(run / max(1, n))
        hist["close"].append(acc_c); hist["far"].append(acc_f); hist["test"].append(acc_t)
        # 宏平均（十个数字平权）：防止某个类（如 7）在远距离整体塌掉却被微平均掩盖
        macro_far = float(np.mean(list(per_class(pf, gf).values())))
        print(f"epoch {ep}/{args.epochs} loss {run / max(1, n):.4f} | 近 {acc_c:.2%} "
              f"远 {acc_f:.2%}（宏平均 {macro_far:.2%}） GestureAll {acc_t:.2%}")
        score = acc_f * 0.3 + macro_far * 0.25 + acc_c * 0.2 + acc_t * 0.25
        if score > best_score:
            best_score = score
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}

    if best_state:
        model.load_state_dict(best_state)

    acc_c, pc, gc = evaluate(model, va_loader, device)
    acc_f, pf, gf = evaluate(model, far_loader, device)
    acc_t, _, _ = evaluate(model, test_loader, device)
    print(f"\n最终：近 {acc_c:.2%}（前 {acc_close0:.2%}） 远 {acc_f:.2%}（前 {acc_far0:.2%}） "
          f"GestureAll {acc_t:.2%}")
    print("远距离逐类：" + "  ".join(f"{k}:{v:.0%}" for k, v in per_class(pf, gf).items()))

    out = Path(args.out)
    model.eval().cpu()
    dummy = torch.zeros(1, 3, SIZE, SIZE)
    torch.onnx.export(model, dummy, str(out), input_names=["input"], output_names=["logits"],
                      dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}},
                      opset_version=12)
    try:
        import onnx
        from onnxsim import simplify
        ms, ok = simplify(onnx.load(str(out)))
        if ok:
            onnx.save(ms, str(out))
    except Exception as exc:                                    # noqa: BLE001
        print(f"[提示] onnxsim 跳过：{exc}")

    torch.save({"model": "resnet18", "num_classes": 10, "img_size": SIZE,
                "state_dict": model.state_dict()}, args.ckpt_out)
    print(f"导出 {out.name}（{out.stat().st_size / 1e6:.1f} MB）")

    rp = ROOT / "runs" / "cls" / "camera_context_ft.json"
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps({
        "frames_train": len(tr_items), "frames_val": len(va_items),
        "close_before": acc_close0, "far_before": acc_far0,
        "close_after": acc_c, "far_after": acc_f, "gestureall_test": acc_t,
        "per_class_far": per_class(pf, gf), "history": hist,
        "seconds": round(time.time() - t0, 1),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成，用时 {round(time.time() - t0, 1)}s。重启 main.py --source camera 生效。")


if __name__ == "__main__":
    main()

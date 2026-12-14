"""训练本地菜品分类模型。

思路：
  1. 用本机中文 CLIP 的图像编码器，把 878 道菜的图片（以及翻转/裁剪/调色增强图）
     编码成 512 维向量，冻结 CLIP，不训练它，省显存也省时间。
  2. 在特征上训练一个两层小分类头，输出 878 个菜品的概率。
  3. 同时保存原始图片特征库，推理时可以先用最近邻比对，再和分类头互相校验。

数据：后端/食物图片/dish_0001.jpg ... dish_0878.jpg，标签来自 dishes 表。
产物：D:/本地大模型/models/food_classifier/
  - classifier.pt   分类头 + 类别表 + 阈值
  - index.npz       原始图片特征 + 菜品 id（最近邻用）
  - metrics.json    验证指标
"""
from __future__ import annotations

import io
import json
import os
import random
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torchvision import transforms

BACKEND = Path(r"C:\Users\方越\PycharmProjects3\后端")
IMAGE_DIR = BACKEND / "食物图片"
CLIP_DIR = Path(os.environ.get("CLIP_MODEL", r"D:\本地大模型\models\chinese-clip-vit-base-patch16"))
OUT_DIR = Path(r"D:\本地大模型\models\food_classifier")

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
BATCH = 16
TRAIN_AUGS = 6
VAL_AUGS = 2
EPOCHS = 40


def load_dishes() -> list[dict]:
    import pymysql
    from dotenv import load_dotenv
    load_dotenv(BACKEND / ".env")
    conn = pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"), password=os.getenv("DB_PASSWORD", "root"),
        database=os.getenv("DB_NAME", "canteen"), charset="utf8mb4",
    )
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT id, name, category, kind, image_url FROM `菜品` ORDER BY id")
    rows = cur.fetchall()
    conn.close()
    return rows


def img_path(row: dict) -> Path:
    name = os.path.basename(str(row["image_url"] or ""))
    if not name or not (IMAGE_DIR / name).exists():
        name = f"dish_{int(row['id']):04d}.jpg"
    return IMAGE_DIR / name


def make_augmenter(seed: int):
    torch.manual_seed(seed)
    random.seed(seed)
    return transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.78, 1.0), ratio=(0.82, 1.22)),
        transforms.RandomHorizontalFlip(p=1.0),
        transforms.ColorJitter(brightness=0.22, contrast=0.22, saturation=0.18, hue=0.04),
    ])


def build_variants(path: Path) -> tuple[list[Image.Image], list[Image.Image]]:
    original = Image.open(path).convert("RGB")
    train_imgs = []
    for i in range(TRAIN_AUGS):
        train_imgs.append(make_augmenter(1000 + i)(original))
    val_imgs = []
    for i in range(VAL_AUGS):
        val_imgs.append(make_augmenter(9000 + i)(original))
    return train_imgs, val_imgs


@torch.no_grad()
def encode_images(model, processor, images: list[Image.Image]) -> torch.Tensor:
    feats = []
    for start in range(0, len(images), BATCH):
        batch = images[start:start + BATCH]
        inputs = processor(images=batch, return_tensors="pt")
        pixel = inputs["pixel_values"].to(DEVICE, dtype=torch.float16)
        out = model.get_image_features(pixel_values=pixel)
        out = out if torch.is_tensor(out) else out.pooler_output
        out = out.float().cpu()
        out = out / out.norm(dim=-1, keepdim=True).clamp_min(1e-6)
        feats.append(out)
    return torch.cat(feats, dim=0)


class Head(nn.Module):
    def __init__(self, dim: int, classes: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(dim, 512), nn.GELU(), nn.Dropout(0.2),
            nn.Linear(512, classes),
        )

    def forward(self, x):
        return self.net(x)


def train_head(x: torch.Tensor, y: torch.Tensor, classes: int, seed: int = 0) -> Head:
    torch.manual_seed(seed)
    head = Head(x.shape[1], classes)
    opt = torch.optim.AdamW(head.parameters(), lr=1.2e-3, weight_decay=2e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS)
    loss_fn = nn.CrossEntropyLoss(label_smoothing=0.12)
    loader = torch.utils.data.DataLoader(
        torch.utils.data.TensorDataset(x, y), batch_size=256, shuffle=True, drop_last=False)
    for epoch in range(EPOCHS):
        head.train()
        total, correct, loss_sum = 0, 0, 0.0
        for xb, yb in loader:
            logits = head(xb)
            loss = loss_fn(logits, yb)
            opt.zero_grad()
            loss.backward()
            opt.step()
            loss_sum += float(loss) * len(xb)
            correct += int((logits.argmax(1) == yb).sum())
            total += len(xb)
        sched.step()
        if (epoch + 1) % 10 == 0:
            print(f"  epoch {epoch+1}/{EPOCHS} loss={loss_sum/total:.4f} acc={correct/total:.4f}", flush=True)
    head.eval()
    return head


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    rows = load_dishes()
    print(f"菜品 {len(rows)} 道，图片目录 {IMAGE_DIR}", flush=True)

    from transformers import ChineseCLIPModel, ChineseCLIPProcessor
    model = ChineseCLIPModel.from_pretrained(str(CLIP_DIR)).eval()
    processor = ChineseCLIPProcessor.from_pretrained(str(CLIP_DIR))
    model = model.half().to(DEVICE)
    print(f"CLIP 已加载，device={DEVICE}", flush=True)

    train_feats, train_labels = [], []
    val_feats, val_labels = [], []
    ref_feats, ref_labels = [], []
    names = []
    for idx, row in enumerate(rows):
        path = img_path(row)
        train_imgs, val_imgs = build_variants(path)
        train_feats.append(encode_images(model, processor, train_imgs))
        val_feats.append(encode_images(model, processor, val_imgs))
        ref_feats.append(encode_images(model, processor, [Image.open(path).convert("RGB")]))
        train_labels += [idx] * TRAIN_AUGS
        val_labels += [idx] * VAL_AUGS
        ref_labels.append(idx)
        names.append(row["name"])
        if (idx + 1) % 100 == 0:
            print(f"  已编码 {idx+1}/{len(rows)} 道菜", flush=True)

    x_train = torch.cat(train_feats)
    y_train = torch.tensor(train_labels, dtype=torch.long)
    x_val = torch.cat(val_feats)
    y_val = torch.tensor(val_labels, dtype=torch.long)
    ref = torch.cat(ref_feats)
    print(f"特征提取完成：train={tuple(x_train.shape)} val={tuple(x_val.shape)} 用时 {time.time()-t0:.0f}s", flush=True)

    del model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    # 最终部署头：用训练增强图训练，验证图只做评估
    head = train_head(x_train, y_train, len(rows), seed=7)
    with torch.no_grad():
        logits = head(x_val)
        probs = logits.softmax(1)
        top1 = probs.argmax(1)
        acc1 = float((top1 == y_val).float().mean())
        correct_conf = probs.gather(1, top1[:, None]).squeeze(1)
        # 取一个保留 95% 正确样本的阈值
        thr = float(torch.quantile(correct_conf, 0.05))
    print(f"验证集 top1={acc1:.4f}  推荐阈值={thr:.3f}", flush=True)

    # 开放集评估：留出 10% 类别不参与训练，看会不会把陌生菜硬塞成已知菜
    classes = list(range(len(rows)))
    random.Random(42).shuffle(classes)
    holdout = set(classes[:max(1, len(classes) // 10)])
    train_mask = torch.tensor([i not in holdout for i in y_train.tolist()])
    val_mask = torch.tensor([i in holdout for i in y_val.tolist()])
    sub_head = train_head(x_train[train_mask], y_train[train_mask],
                          len(rows), seed=11)
    with torch.no_grad():
        logits = sub_head(x_val[val_mask])
        probs = logits.softmax(1)
        # 只在这些类别的正确率上评估（模型从没见过这些类）
        holdout_ids = torch.tensor(sorted(holdout))
        pred = probs.argmax(1)
        acc_open = float((pred == y_val[val_mask]).float().mean())
        # 陌生菜被高置信度硬判的比例
        hard = float((probs.max(1).values > thr).float().mean())
    print(f"开放集（未见过的{len(holdout)}类）top1={acc_open:.4f} 高置信度误判率={hard:.4f}", flush=True)

    # 用全部增强图重训一次部署模型
    all_x = torch.cat([x_train, x_val])
    all_y = torch.cat([y_train, y_val])
    final_head = train_head(all_x, all_y, len(rows), seed=17)

    ckpt = {
        "state_dict": final_head.state_dict(),
        "feature_dim": int(all_x.shape[1]),
        "classes": [{"id": int(r["id"]), "name": r["name"], "category": r["category"],
                     "kind": r["kind"]} for r in rows],
        "threshold": thr,
        "clip_model": str(CLIP_DIR),
        "metrics": {"val_top1": acc1, "open_set_top1": acc_open, "open_set_hard_rate": hard,
                    "threshold": thr, "images": len(rows), "train_variants": len(y_train),
                    "val_variants": len(y_val), "seconds": round(time.time() - t0, 1)},
    }
    torch.save(ckpt, OUT_DIR / "classifier.pt")
    np.savez_compressed(OUT_DIR / "index.npz", feats=ref.numpy().astype("float32"),
                        ids=np.array([int(r["id"]) for r in rows], dtype="int64"),
                        names=np.array(names, dtype=object))
    (OUT_DIR / "metrics.json").write_text(
        json.dumps(ckpt["metrics"], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"模型已保存到 {OUT_DIR}，总用时 {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()

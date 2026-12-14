# -*- coding: utf-8 -*-
"""
build_det_aug.py
================
给「手部检测器」补数据：把课程 GestureAll 的手势图（尤其捏拳 0）贴到你上传的真实照片背景上，
生成带 YOLO 框标注的合成图像，和原有真实数据一起重训检测器。

为什么这么做：现有检测器（用户上传 2278 张真实图训练）在「捏拳 / OK 手势」这类收拢的手型上
几乎检不出来（实测 OK 手势的帧在 conf=0.05 时仍是 0 框），视频里 0 段因此整段无输出。
补入这类手型的合成样本后，检测器才能覆盖 0-9 全部手势。

输出：
    C:\\hand_ds\\hand_det_aug\\images\\{train,val}
    C:\\hand_ds\\hand_det_aug\\labels\\{train,val}
    C:\\hand_ds\\hand_det_aug.yaml
"""

from __future__ import annotations

import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(r"C:\Users\方越\PycharmProjects3\GestureSystem")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "train"))

from build_hand_dataset import feather_mask                            # noqa: E402
from core.image_utils import imread_unicode, imwrite_unicode           # noqa: E402

REAL = Path(r"C:\hand_ds\hand_real")
GEST = Path(r"C:\hand_ds\gesture\train")
OUT = Path(r"C:\hand_ds\hand_det_aug")
W, H = 640, 480
N_TRAIN_SYN, N_VAL_SYN = 1600, 240
N_TRAIN_REAL = 2278            # 全部真实训练图（硬链接，不额外占空间）
N_VAL_REAL = 800

CLASS_WEIGHT = {0: 4, 1: 1, 2: 1, 3: 1, 4: 1, 5: 1, 6: 1, 7: 1, 8: 1, 9: 1}


def link_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return
    try:
        import os
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def empty_label_images() -> list[Path]:
    """挑「没有手」的真实照片当背景。"""
    out = []
    for f in sorted((REAL / "images" / "train").glob("*.jpg")):
        lbl = REAL / "labels" / "train" / (f.stem + ".txt")
        if not lbl.is_file() or not lbl.read_text(encoding="utf-8").strip():
            out.append(f)
    return out


def load_gestures() -> list[tuple[np.ndarray, int]]:
    items = []
    for c in range(10):
        for f in sorted((GEST / str(c)).glob("*")):
            if f.suffix.lower() not in {".jpg", ".png", ".jpeg", ".bmp"}:
                continue
            img = imread_unicode(f)
            if img is not None and img.shape[0] >= 40:
                items.append((img, c))
    return items


def paste(frame: np.ndarray, hand: np.ndarray, th: int, cx: int, cy: int,
          rng: random.Random) -> tuple[int, int, int, int]:
    tw = max(16, int(th * hand.shape[1] / hand.shape[0]))
    patch = cv2.resize(hand, (tw, th), interpolation=cv2.INTER_CUBIC)
    if rng.random() < 0.3:
        patch = cv2.GaussianBlur(patch, (3, 3), 0.6)
    x1, y1 = cx - tw // 2, cy - th // 2
    x2, y2 = x1 + tw, y1 + th
    vx1, vy1 = max(0, x1), max(0, y1)
    vx2, vy2 = min(W, x2), min(H, y2)
    if vx2 - vx1 < 20 or vy2 - vy1 < 20:
        return (0, 0, 0, 0)
    sub = patch[vy1 - y1:vy2 - y1, vx1 - x1:vx2 - x1]
    a = feather_mask(sub.shape[0], sub.shape[1], feather=6)
    roi = frame[vy1:vy2, vx1:vx2].astype(np.float32)
    frame[vy1:vy2, vx1:vx2] = (sub.astype(np.float32) * a + roi * (1 - a)).astype(np.uint8)
    return (vx1, vy1, vx2, vy2)


def degrade(img: np.ndarray, rng: random.Random) -> np.ndarray:
    if rng.random() < 0.5:
        q = rng.randint(45, 92)
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), q])
        if ok:
            img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    img = cv2.convertScaleAbs(img, alpha=rng.uniform(0.85, 1.15), beta=rng.uniform(-18, 18))
    return img


def synth(split: str, count: int, bgs: list[Path], hands: list[tuple[np.ndarray, int]],
          rng: random.Random) -> int:
    img_dir = OUT / "images" / split
    lbl_dir = OUT / "labels" / split
    img_dir.mkdir(parents=True, exist_ok=True)
    lbl_dir.mkdir(parents=True, exist_ok=True)
    done = 0
    while done < count:
        bg = imread_unicode(bgs[rng.randrange(len(bgs))])
        if bg is None:
            continue
        frame = cv2.resize(bg, (W, H))
        boxes = []
        n_hands = 1 if rng.random() < 0.75 else 2
        for _ in range(n_hands):
            # 按权重挑手势（0/捏拳 采得更多，因为检测器对收拢手型最弱）
            palette = [i for i, wgt in CLASS_WEIGHT.items() for _ in range(wgt)]
            cls = palette[rng.randrange(len(palette))]
            cand = [h for h, c in hands if c == cls]
            hand = cand[rng.randrange(len(cand))]
            th = int(H * rng.uniform(0.30, 0.62))
            cx = rng.randint(int(0.25 * W), int(0.75 * W))
            cy = rng.randint(int(0.30 * H), int(0.75 * H))
            box = paste(frame, hand, th, cx, cy, rng)
            if box[2] > box[0]:
                boxes.append((cls, box))
        frame = degrade(frame, rng)
        name = f"syn_{split}_{done:05d}"
        if not imwrite_unicode(img_dir / (name + ".jpg"), frame):
            continue
        lines = []
        for _cls, (x1, y1, x2, y2) in boxes:
            cx, cy = (x1 + x2) / 2 / W, (y1 + y2) / 2 / H
            bw, bh = (x2 - x1) / W, (y2 - y1) / H
            # 检测器只有 hand 一类，数字标签只用于控制采样比例，不进标注
            lines.append(f"0 {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
        (lbl_dir / (name + ".txt")).write_text("\n".join(lines) + "\n", encoding="utf-8")
        done += 1
    return done


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    rng = random.Random(2026)
    bgs = empty_label_images()
    hands = load_gestures()
    print(f"背景（无手真实照片）{len(bgs)} 张；手势前景 {len(hands)} 张")
    if not bgs or not hands:
        raise SystemExit("背景或手势素材不足，检查路径")

    # 真实数据：训练集全量 + 验证集抽样，图片用硬链接
    for split in ("train", "val"):
        (OUT / "images" / split).mkdir(parents=True, exist_ok=True)
        (OUT / "labels" / split).mkdir(parents=True, exist_ok=True)
    reals = sorted((REAL / "images" / "train").glob("*.jpg"))
    for f in reals[:N_TRAIN_REAL]:
        link_or_copy(f, OUT / "images" / "train" / f.name)
        lab = REAL / "labels" / "train" / (f.stem + ".txt")
        if lab.is_file():
            shutil.copy2(lab, OUT / "labels" / "train" / lab.name)
        else:
            (OUT / "labels" / "train" / (f.stem + ".txt")).write_text("", encoding="utf-8")
    vals = sorted((REAL / "images" / "val").glob("*.jpg"))[:N_VAL_REAL]
    for f in vals:
        link_or_copy(f, OUT / "images" / "val" / f.name)
        lab = REAL / "labels" / "val" / (f.stem + ".txt")
        if lab.is_file():
            shutil.copy2(lab, OUT / "labels" / "val" / lab.name)
        else:
            (OUT / "labels" / "val" / (f.stem + ".txt")).write_text("", encoding="utf-8")

    n_tr = synth("train", N_TRAIN_SYN, bgs, hands, rng)
    n_va = synth("val", N_VAL_SYN, bgs, hands, rng)
    print(f"合成：train {n_tr} / val {n_va}")

    (OUT.parent / "hand_det_aug.yaml").write_text(
        f"path: {OUT.as_posix()}\ntrain: images/train\nval: images/val\n"
        "names:\n  0: hand\n", encoding="utf-8")
    print("数据集就绪：", OUT, "| yaml:", OUT.parent / "hand_det_aug.yaml")
    print("train 图数", len(list((OUT / 'images' / 'train').glob('*.jpg'))),
          "val 图数", len(list((OUT / 'images' / 'val').glob('*.jpg'))))


if __name__ == "__main__":
    main()

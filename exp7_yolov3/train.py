# -*- coding: utf-8 -*-
"""模型训练入口（实验七：YOLOv3 验证码识别）。

用法示例:
    # 完整训练（建议 GPU）
    python train.py --epochs 50 --batch-size 8 --img-size 320

    # CPU 快速冒烟测试（少量图片、少量轮次）
    python train.py --epochs 2 --batch-size 4 --img-size 256 --subset 60 --name smoke

对应教材 12.2.3 模型训练：关注 epochs、batch-size、data、img-size、weights、
device 等参数；loss 由框回归、置信度、类别三部分组成。
"""

import argparse
import os
import time
from pathlib import Path

import yaml
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

from models.yolo import Model
from utils.datasets import LoadImagesAndLabels
from utils.loss import ComputeLoss
from utils.general import increment_path, make_divisible
from utils.torch_utils import select_device, initialize_weights


def parse_opt():
    p = argparse.ArgumentParser(description='YOLOv3 验证码识别训练')
    p.add_argument('--cfg', type=str, default='models/yolov3-captcha.yaml', help='模型配置 yaml')
    p.add_argument('--data', type=str, default='dataset/captcha.yaml', help='数据集配置 yaml')
    p.add_argument('--weights', type=str, default='', help='预训练权重路径（留空则从零训练）')
    p.add_argument('--epochs', type=int, default=50)
    p.add_argument('--batch-size', type=int, default=8)
    p.add_argument('--img-size', type=int, default=320)
    p.add_argument('--device', default='', help='cuda 设备号，如 0；或 cpu')
    p.add_argument('--workers', type=int, default=2)
    p.add_argument('--name', type=str, default='exp7')
    p.add_argument('--subset', type=int, default=0, help='调试用：仅取前 N 张训练，0 表示全部')
    p.add_argument('--lr', type=float, default=0.01)
    return p.parse_args()


def load_data_yaml(data_yaml):
    with open(data_yaml, encoding='utf-8') as f:
        data = yaml.safe_load(f)
    base = Path(data_yaml).parent
    data['train'] = str(base / data['train'])
    data['val'] = str(base / data['val'])
    return data


def main():
    opt = parse_opt()
    opt.img_size = make_divisible(opt.img_size, 32)      # YOLO 要求输入为 32 的整数倍
    device = select_device(opt.device, batch_size=opt.batch_size)
    data = load_data_yaml(opt.data)
    nc = data['nc']
    names = data['names']

    # ---- 数据 ----
    train_set = LoadImagesAndLabels(data['train'], img_size=opt.img_size, augment=True)
    val_set = LoadImagesAndLabels(data['val'], img_size=opt.img_size, augment=False)
    if opt.subset > 0:
        train_set.img_files = train_set.img_files[:opt.subset]
        train_set.label_files = train_set.label_files[:opt.subset]
        train_set.labels = train_set.labels[:opt.subset]
        val_set.img_files = val_set.img_files[:opt.subset]
        val_set.label_files = val_set.label_files[:opt.subset]
        val_set.labels = val_set.labels[:opt.subset]
    print(f'训练集: {len(train_set)} 张, 验证集: {len(val_set)} 张, 类别数: {nc}')

    bs = opt.batch_size
    if len(train_set) == 0:
        raise ValueError('训练集为空，请检查 dataset/captcha.yaml 与 train.txt 中的图片路径')
    if bs > len(train_set):                      # 样本比批大小还少时手动缩小批大小，否则一个 batch 都取不到
        bs = len(train_set)
        print(f'警告: 批大小大于训练样本数，自动调整为 {bs}')
    train_loader = DataLoader(train_set, batch_size=bs, shuffle=True,
                              num_workers=opt.workers, collate_fn=LoadImagesAndLabels.collate_fn,
                              drop_last=False)
    val_loader = DataLoader(val_set, batch_size=bs, shuffle=False,
                            num_workers=opt.workers, collate_fn=LoadImagesAndLabels.collate_fn)

    # ---- 模型 ----
    model = Model(opt.cfg, nc=nc).to(device)
    if opt.weights and os.path.isfile(opt.weights):
        ckpt = torch.load(opt.weights, map_location=device, weights_only=False)
        model.load_state_dict(ckpt['model'] if 'model' in ckpt else ckpt)
        print(f'已加载权重: {opt.weights}')
    else:
        initialize_weights(model)

    compute_loss = ComputeLoss(model)
    optimizer = torch.optim.SGD(model.parameters(), lr=opt.lr, momentum=0.937, weight_decay=5e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=opt.epochs)

    # ---- 输出目录 ----
    save_dir = increment_path(Path('runs') / 'train' / opt.name, exist_ok=False)
    weights_dir = save_dir / 'weights'
    weights_dir.mkdir(parents=True, exist_ok=True)
    best_fitness = -1.0

    print(f'\n开始训练: {opt.epochs} 轮, 批大小 {opt.batch_size}, 输入尺寸 {opt.img_size}\n')
    for epoch in range(opt.epochs):
        model.train()
        t0 = time.time()
        mean_loss = 0.0
        for imgs, targets, _, _ in train_loader:
            imgs = imgs.to(device)
            targets = targets.to(device)
            preds = model(imgs)
            loss, loss_items = compute_loss(preds, targets)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            mean_loss += loss.item()
        scheduler.step()
        mean_loss /= max(len(train_loader), 1)

        # ---- 验证 ----
        precision, recall, map50 = validate(model, val_loader, device, nc)
        fitness = map50
        dt = time.time() - t0
        print(f'Epoch {epoch + 1}/{opt.epochs}  loss={mean_loss:.4f}  '
              f'P={precision:.3f}  R={recall:.3f}  mAP@0.5={map50:.3f}  耗时={dt:.1f}s')

        # ---- 保存权重 ----
        ckpt = {'model': model.state_dict(), 'nc': nc, 'names': names,
                'cfg': opt.cfg, 'epoch': epoch, 'img_size': opt.img_size}
        torch.save(ckpt, weights_dir / 'last.pt')
        if fitness > best_fitness:
            best_fitness = fitness
            torch.save(ckpt, weights_dir / 'best.pt')

    print(f'\n训练完成，权重保存于: {weights_dir}')


def validate(model, loader, device, nc, conf_thres=0.001, iou_thres=0.5, max_det=300):
    """在验证集上计算 Precision / Recall / mAP@0.5（单类或多类通用）。

    - 逐类别做贪心 IoU 匹配，每个真值框只允许被一个预测框匹配；
    - P / R 取 F1 最大处的取值（YOLO 常用口径）；
    - mAP@0.5 用 101 点插值对各类 AP 取平均。
    """
    from utils.general import non_max_suppression, xywh2xyxy, bbox_iou
    model.eval()
    confs = [[] for _ in range(nc)]
    tps = [[] for _ in range(nc)]
    n_gt_cls = [0] * nc
    with torch.no_grad():
        for imgs, targets, _, _ in loader:
            imgs = imgs.to(device)
            targets = targets.to(device)          # GPU 训练时标注也要搬到同一设备，否则算 IoU 会报错
            _, _, H, W = imgs.shape
            out = model(imgs)[0]
            dets = non_max_suppression(out, conf_thres=conf_thres, iou_thres=iou_thres, max_det=max_det)
            for si, det in enumerate(dets):
                gt = targets[targets[:, 0] == si] if targets.numel() else targets.reshape(0, 6)
                gt_cls = gt[:, 1].long() if gt.shape[0] else torch.zeros(0, dtype=torch.long)
                if gt.shape[0]:
                    for c in gt_cls.tolist():
                        if 0 <= c < nc:
                            n_gt_cls[c] += 1
                    gt_box = xywh2xyxy(gt[:, 2:6] * torch.tensor([W, H, W, H], device=device))
                else:
                    gt_box = torch.zeros((0, 4), device=device)

                det_cls = det[:, 5].long()
                tp = np.zeros(det.shape[0], dtype=bool)
                if gt.shape[0] and det.shape[0]:
                    # 一次性算完整 IoU 矩阵，再在 numpy 里做贪心匹配，避免逐个框触发 GPU 同步
                    iou = bbox_iou(det[:, :4], gt_box, ciou=False).cpu().numpy()
                    det_cls_np = det_cls.cpu().numpy()
                    gt_cls_np = gt_cls.cpu().numpy()
                    matched = np.zeros(gt.shape[0], dtype=bool)
                    for pi in np.argsort(-det[:, 4].cpu().numpy()):
                        cand = (gt_cls_np == det_cls_np[pi]) & (~matched)
                        if not cand.any():
                            continue
                        idxs = np.nonzero(cand)[0]
                        vals = iou[pi, idxs]
                        k = int(vals.argmax())
                        if vals[k] > iou_thres:
                            matched[idxs[k]] = True
                            tp[pi] = True

                for pi in range(det.shape[0]):
                    c = int(det_cls[pi])
                    if 0 <= c < nc:
                        confs[c].append(det[pi, 4].reshape(1).cpu())
                        tps[c].append(torch.tensor([1.0 if tp[pi] else 0.0]).reshape(1))

    ps, rs, aps = [], [], []
    for c in range(nc):
        p, r, ap = _pr_from_conf_tp(confs[c], tps[c], n_gt_cls[c])
        ps.append(p)
        rs.append(r)
        aps.append(ap)
    model.train()
    return float(np.mean(ps)), float(np.mean(rs)), float(np.mean(aps))


def _pr_from_conf_tp(confs, tps, n_gt):
    """由 (置信度, 是否 TP) 序列计算 P、R（F1 最大处）与 AP。"""
    if n_gt == 0 or not confs:
        return 0.0, 0.0, 0.0
    conf = torch.cat(confs)
    tp = torch.cat(tps).float()
    order = torch.argsort(conf, descending=True)
    tp = tp[order]
    tp_cum = torch.cumsum(tp, 0)
    fp_cum = torch.cumsum(1.0 - tp, 0)
    recall = tp_cum / n_gt
    precision = tp_cum / (tp_cum + fp_cum + 1e-9)
    f1 = 2 * precision * recall / (precision + recall + 1e-9)
    i = int(torch.argmax(f1)) if f1.numel() else 0
    p = float(precision[i]) if precision.numel() else 0.0
    r = float(recall[i]) if recall.numel() else 0.0
    ap = _ap_from_pr(recall.cpu().numpy(), precision.cpu().numpy())
    return p, r, ap


def _ap_from_pr(recall, precision):
    """101 点插值计算 AP（单类整体口径，适用于本实验单类场景）。"""
    mrec = np.concatenate([[0], recall])
    mpre = np.concatenate([[1], precision])
    for i in range(mpre.size - 1, 0, -1):
        mpre[i - 1] = max(mpre[i - 1], mpre[i])
    idx = np.where(mrec[1:] != mrec[:-1])[0]
    ap = np.sum((mrec[idx + 1] - mrec[idx]) * mpre[idx + 1])
    return float(ap)


if __name__ == '__main__':
    main()

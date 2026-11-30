# -*- coding: utf-8 -*-
"""YOLOv3 损失函数：CIoU 框回归损失 + 置信度 BCE + 类别 BCE。

目标分配采用“宽高比匹配先验框”的经典 YOLOv3 策略。
"""

import torch
import torch.nn as nn

from utils.general import bbox_iou, xywh2xyxy


class ComputeLoss(nn.Module):
    def __init__(self, model):
        super().__init__()
        detect = model.detect
        self.nc = detect.nc
        self.na = detect.na
        self.nl = detect.nl
        self.anchors = detect.anchors          # (nl, na, 2)，特征图尺度单位
        self.BCEobj = nn.BCEWithLogitsLoss()
        self.BCEcls = nn.BCEWithLogitsLoss()
        # 损失平衡系数（沿用 YOLOv3 常用取值）
        self.box_gain = 0.05
        self.obj_gain = 1.0
        self.noobj_gain = 0.5      # 背景负样本的权重，防止“全是背景”塌陷
        self.cls_gain = 0.5
        self.anchor_thresh = 4.0   # 宽高比匹配阈值

    def build_targets(self, targets, anchors, nx, ny):
        """把归一化标注分配到 尺度 × 先验框 × 网格单元。

        targets: (n, 6) = [图片序号, 类别, cx, cy, w, h]（归一化）
        返回 tcls, tbox, indices(b,a,gj,gi), anch
        """
        device = targets.device
        tcls, tbox, indices, anch = [], [], [], []
        if targets.shape[0] == 0:
            return (torch.zeros(0, dtype=torch.long, device=device),
                    torch.zeros(0, 4, device=device),
                    [torch.zeros(0, dtype=torch.long, device=device)] * 4,
                    torch.zeros(0, 2, device=device))

        for t in targets:
            img, cls, cx, cy, w, h = t
            gx, gy = cx * nx, cy * ny
            gw, gh = w * nx, h * ny
            for ai, (aw, ah) in enumerate(anchors):
                ratio = torch.stack([gw / aw, gh / ah, aw / gw, ah / gh]).max()
                if ratio > self.anchor_thresh:
                    continue
                gi, gj = int(gx), int(gy)
                gi = min(max(gi, 0), nx - 1)
                gj = min(max(gj, 0), ny - 1)
                indices.append((img.long(), ai, gj, gi))
                tbox.append((gx - gi, gy - gj, gw, gh))
                tcls.append(cls.long())
                anch.append(anchors[ai])

        if not indices:
            return (torch.zeros(0, dtype=torch.long, device=device),
                    torch.zeros(0, 4, device=device),
                    [torch.zeros(0, dtype=torch.long, device=device)] * 4,
                    torch.zeros(0, 2, device=device))

        indices = [torch.tensor(x, dtype=torch.long, device=device) for x in zip(*indices)]
        tbox = torch.tensor(tbox, dtype=torch.float32, device=device)
        tcls = torch.tensor(tcls, dtype=torch.long, device=device)
        anch = torch.stack(anch).to(device)
        return tcls, tbox, indices, anch

    def forward(self, preds, targets):
        """preds: 训练模式下三个尺度的原始输出 list[(bs, na, ny, nx, no)]。"""
        device = preds[0].device
        bs = preds[0].shape[0]
        loss_box = torch.zeros(1, device=device)
        loss_obj = torch.zeros(1, device=device)
        loss_cls = torch.zeros(1, device=device)

        for si, pred in enumerate(preds):
            na, ny, nx = pred.shape[1], pred.shape[2], pred.shape[3]
            anchors = self.anchors[si]
            tcls, tbox, indices, anch = self.build_targets(targets, anchors, nx, ny)

            obj_pred = pred[..., 4]                                   # 置信度原始 logits
            obj_tgt = torch.zeros_like(obj_pred)
            pos_mask = torch.zeros((bs, na, ny, nx), dtype=torch.bool, device=device)

            b, a, gj, gi = indices
            if b.numel() > 0:
                ps = pred[b, a, gj, gi]  # (n, no)
                pos_mask[b, a, gj, gi] = True
                # 框回归：预测框与目标框 CIoU（bbox_iou 要求 xyxy 格式，先转换）
                pxy = ps[:, :2].sigmoid()
                pwh = (ps[:, 2:4].sigmoid() * 2) ** 2 * anch
                pbox = xywh2xyxy(torch.cat((pxy, pwh), 1))
                iou = bbox_iou(pbox, xywh2xyxy(tbox), ciou=True).diagonal()  # 逐对匹配的 CIoU
                loss_box += (1.0 - iou).mean()
                # 正样本的置信度目标取预测框与真值的 IoU（YOLOv5 常用策略）
                obj_tgt[b, a, gj, gi] = iou.detach().clamp(0, 1).to(obj_tgt.dtype)

                # 类别损失：单类也用 one-hot 目标（目标值恒为 1）
                t = torch.zeros_like(ps[:, 5:], device=device)
                t[range(b.numel()), tcls] = 1.0
                loss_cls += self.BCEcls(ps[:, 5:], t)

            # 置信度损失：正/负样本分别取平均，避免每张图仅几个正样本被数千个背景格子淹没
            if pos_mask.any():
                loss_obj += self.obj_gain * self.BCEobj(obj_pred[pos_mask], obj_tgt[pos_mask])
            neg_mask = ~pos_mask
            if neg_mask.any():
                loss_obj += self.noobj_gain * self.BCEobj(obj_pred[neg_mask], obj_tgt[neg_mask])

        loss_box *= self.box_gain
        loss_cls *= self.cls_gain
        loss = loss_box + loss_obj + loss_cls
        return loss * bs, torch.cat((loss_box, loss_obj, loss_cls)).detach()

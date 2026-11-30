# -*- coding: utf-8 -*-
"""通用几何、 IoU、NMS、letterbox 等工具函数（兼容新版 Python 3.12 / PyTorch 2.x）。"""

import math
import os
from pathlib import Path

import cv2
import numpy as np
import torch
import torchvision


def check_file(file):
    """检查文件是否存在，存在则返回绝对路径。"""
    file = str(file)
    if not os.path.isfile(file):
        raise FileNotFoundError(f'文件不存在: {file}')
    return str(Path(file).resolve())


def increment_path(path, exist_ok=False, sep='_', mkdir=True):
    """自增输出目录，避免覆盖之前的实验结果。

    exist_ok=False（默认）：目录不存在就用原名（如 runs/train/exp7），
    已存在则依次尝试 exp7_2、exp7_3……保证首次运行目录名与 README 一致。
    """
    path = Path(path)
    if path.exists() and not exist_ok:
        p = path.parent
        suffix = path.suffix
        stem = path.stem if suffix else path.name
        for n in range(2, 9999):
            new = p / f'{stem}{sep}{n}{suffix}'
            if not new.exists():
                path = new
                break
    if mkdir:
        path.mkdir(parents=True, exist_ok=True)
    return path


def make_divisible(x, divisor=32):
    """向上取整到 divisor 的整数倍。"""
    return int(math.ceil(x / divisor) * divisor)


def imwrite_unicode(path, img, ext=None):
    """保存图片（支持中文等非 ASCII 路径）。

    Windows 下 cv2.imwrite 遇到含中文的路径会静默返回 False（不报错、也不出图），
    这里改用 cv2.imencode 编码后以二进制写入，任何路径都能保存。
    """
    path = Path(path)
    ext = ext or path.suffix or '.jpg'
    ok, buf = cv2.imencode(ext, img)
    if not ok:
        raise IOError(f'图像编码失败: {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'wb') as f:
        f.write(buf.tobytes())
    return str(path)


def xywh2xyxy(x):
    """中心点宽高 (cx, cy, w, h) 转左上右下 (x1, y1, x2, y2)。支持 numpy / torch。"""
    y = x.clone() if isinstance(x, torch.Tensor) else np.copy(x)
    y[..., 0] = x[..., 0] - x[..., 2] / 2
    y[..., 1] = x[..., 1] - x[..., 3] / 2
    y[..., 2] = x[..., 0] + x[..., 2] / 2
    y[..., 3] = x[..., 1] + x[..., 3] / 2
    return y


def xyxy2xywh(x):
    """左上右下转中心点宽高。"""
    y = x.clone() if isinstance(x, torch.Tensor) else np.copy(x)
    y[..., 0] = (x[..., 0] + x[..., 2]) / 2
    y[..., 1] = (x[..., 1] + x[..., 3]) / 2
    y[..., 2] = x[..., 2] - x[..., 0]
    y[..., 3] = x[..., 3] - x[..., 1]
    return y


def bbox_iou(box1, box2, ciou=True, eps=1e-7):
    """计算两组框的 IoU；ciou=True 时返回 CIoU（含长宽比与中心点距离惩罚）。

    参数:
        box1: (N, 4) xyxy
        box2: (M, 4) xyxy
    返回:
        iou: (N, M)
    """
    b1 = box1.unsqueeze(1)  # N,1,4
    b2 = box2.unsqueeze(0)  # 1,M,4
    # 交集
    inter_min = torch.max(b1[..., :2], b2[..., :2])
    inter_max = torch.min(b1[..., 2:], b2[..., 2:])
    inter_wh = (inter_max - inter_min).clamp(0)
    inter = inter_wh[..., 0] * inter_wh[..., 1]
    # 并集
    w1, h1 = b1[..., 2] - b1[..., 0], b1[..., 3] - b1[..., 1]
    w2, h2 = b2[..., 2] - b2[..., 0], b2[..., 3] - b2[..., 1]
    union = w1 * h1 + w2 * h2 - inter + eps
    iou = inter / union
    if not ciou:
        return iou

    cw = torch.max(b1[..., 2], b2[..., 2]) - torch.min(b1[..., 0], b2[..., 0])
    ch = torch.max(b1[..., 3], b2[..., 3]) - torch.min(b1[..., 1], b2[..., 1])
    c2 = cw ** 2 + ch ** 2 + eps  # 最小外接矩形对角线平方
    rho2 = (((b1[..., 0] + b1[..., 2]) / 2 - (b2[..., 0] + b2[..., 2]) / 2) ** 2 +
            ((b1[..., 1] + b1[..., 3]) / 2 - (b2[..., 1] + b2[..., 3]) / 2) ** 2)
    v = (4 / math.pi ** 2) * torch.pow(torch.atan(w2 / (h2 + eps)) - torch.atan(w1 / (h1 + eps)), 2)
    with torch.no_grad():
        alpha = v / (1 - iou + v + eps)
    return iou - (rho2 / c2 + v * alpha)


def letterbox(img, new_shape=(320, 320), color=(114, 114, 114), auto=False, scale_up=True, stride=32):
    """等比缩放并填充到 new_shape，返回 (填充后图像, 缩放比, (dw, dh))。

    缩放后的图像宽高会对齐到 stride 的整数倍，但不会超过 new_shape，
    避免出现负填充（copyMakeBorder 报错）。
    """
    if isinstance(new_shape, int):
        new_shape = (new_shape, new_shape)
    h0, w0 = img.shape[:2]
    r = min(new_shape[0] / h0, new_shape[1] / w0)
    if not scale_up:
        r = min(r, 1.0)
    new_w = min(make_divisible(round(w0 * r), stride), new_shape[1])
    new_h = min(make_divisible(round(h0 * r), stride), new_shape[0])
    new_w, new_h = max(new_w, stride), max(new_h, stride)
    dw, dh = new_shape[1] - new_w, new_shape[0] - new_h
    if auto:  # 最小填充
        dw, dh = dw % stride, dh % stride
    dw /= 2
    dh /= 2
    if (w0, h0) != (new_w, new_h):
        img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    img = cv2.copyMakeBorder(img, max(top, 0), max(bottom, 0), max(left, 0), max(right, 0),
                             cv2.BORDER_CONSTANT, value=color)
    return img, r, (dw, dh)


def scale_coords(img1_shape, coords, img0_shape, ratio_pad=None):
    """把检测框从 letterbox 后的尺寸映射回原图尺寸。

    ratio_pad = (gain, pad)，gain 可以是标量或 (sx, sy) 两个方向的实际缩放比，
    pad 为 (pad_w, pad_h) 左/上填充量。
    """
    if ratio_pad is None:
        gain = min(img1_shape[0] / img0_shape[0], img1_shape[1] / img0_shape[1])
        pad = (img1_shape[1] - img0_shape[1] * gain) / 2, (img1_shape[0] - img0_shape[0] * gain) / 2
    else:
        gain = ratio_pad[0]
        pad = ratio_pad[1]
    coords[:, [0, 2]] -= pad[0]
    coords[:, [1, 3]] -= pad[1]
    if isinstance(gain, (tuple, list)):
        coords[:, [0, 2]] /= gain[0]
        coords[:, [1, 3]] /= gain[1]
    else:
        coords[:, :4] /= gain
    coords[:, 0].clamp_(0, img0_shape[1])
    coords[:, 2].clamp_(0, img0_shape[1])
    coords[:, 1].clamp_(0, img0_shape[0])
    coords[:, 3].clamp_(0, img0_shape[0])
    return coords


def non_max_suppression(prediction, conf_thres=0.25, iou_thres=0.45, classes=None, max_det=300):
    """非极大值抑制。

    prediction: (bs, N, nc+5)，最后一维为 cx,cy,w,h,obj,cls...（已解码、已 sigmoid），
                即检测头输出的是“中心点+宽高”，这里统一转成 x1,y1,x2,y2 再处理。
    返回: list[Tensor(N_det, 6)]，每行 xyxy, conf, cls
    """
    bs = prediction.shape[0]
    nc = prediction.shape[2] - 5
    output = [torch.zeros(0, 6, device=prediction.device)] * bs
    for xi, det in enumerate(prediction):
        det = det.clone()
        det[:, :4] = xywh2xyxy(det[:, :4])       # cx,cy,w,h -> x1,y1,x2,y2
        # 目标置信度 = obj * 类别概率
        if nc > 1:
            obj, cls = det[:, 4:5], det[:, 5:]
            conf = obj * cls
            class_conf, cls_idx = conf.max(1, keepdim=True)
            det = torch.cat((det[:, :4], class_conf, cls_idx.float()), 1)
        else:
            det = torch.cat((det[:, :4], det[:, 4:5], torch.zeros_like(det[:, 4:5])), 1)
        keep = det[:, 4] > conf_thres
        det = det[keep]
        if det.shape[0] == 0:
            continue
        if classes is not None:
            det = det[(det[:, 5:6] == torch.tensor(classes, device=det.device)).any(1)]
        # 按类别分别做 NMS
        boxes, scores, labels = det[:, :4], det[:, 4], det[:, 5]
        idx = torchvision.ops.nms(boxes, scores, iou_thres)
        idx = idx[:max_det]
        output[xi] = det[idx]
    return output

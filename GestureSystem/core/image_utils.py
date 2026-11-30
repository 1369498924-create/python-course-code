# -*- coding: utf-8 -*-
"""
基础图像工具：中文路径读写、letterbox、坐标变换、NMS、softmax。

说明：OpenCV 的 cv2.imread / cv2.imwrite 在 Windows 下不支持含中文的路径
（本项目位于 C:\\Users\\方越\\... 中文用户名目录），因此统一改用
np.fromfile + cv2.imdecode / cv2.imencode + tofile 的方式读写。
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


# ----------------------------------------------------------------------------
# 中文路径读写
# ----------------------------------------------------------------------------
def imread_unicode(path: str | Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray | None:
    """读取图像，兼容中文/非 ASCII 路径。失败返回 None。"""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
        return cv2.imdecode(data, flags) if data.size else None
    except Exception:
        return None


def imwrite_unicode(path: str | Path, img: np.ndarray,
                    params: list[int] | None = None) -> bool:
    """保存图像，兼容中文/非 ASCII 路径。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ext = p.suffix or ".jpg"
    ok, buf = cv2.imencode(ext, img, params or [])
    if ok:
        buf.tofile(str(p))
    return bool(ok)


# ----------------------------------------------------------------------------
# letterbox：保持长宽比缩放到 32 倍数，再居中填充（与 YOLOv5 训练一致）
# ----------------------------------------------------------------------------
def letterbox(img: np.ndarray, new_shape: int | tuple[int, int] = 416,
              color: tuple[int, int, int] = (114, 114, 114), stride: int = 32
              ) -> tuple[np.ndarray, float, tuple[float, float]]:
    """
    返回 (resize+pad 后的图像, 缩放比例 r, (左填充 w, 上填充 h))。
    坐标还原公式：原图坐标 = (letterbox 坐标 - pad) / r
    """
    shape = img.shape[:2]                       # (h, w)
    if isinstance(new_shape, int):
        new_shape = (new_shape, new_shape)
    nh, nw = new_shape

    r = min(nh / shape[0], nw / shape[1])
    new_unpad = (int(round(shape[1] * r)), int(round(shape[0] * r)))
    dw_raw = (nw - new_unpad[0]) / 2
    dh_raw = (nh - new_unpad[1]) / 2
    # 填充量对齐到 stride 的整数倍
    dw = int(dw_raw // stride * stride) if nw != new_unpad[0] else 0
    dh = int(dh_raw // stride * stride) if nh != new_unpad[1] else 0

    if (shape[1], shape[0]) != new_unpad:
        img = cv2.resize(img, new_unpad, interpolation=cv2.INTER_AREA)
    right = nw - new_unpad[0] - dw
    bottom = nh - new_unpad[1] - dh
    img = cv2.copyMakeBorder(img, dh, max(bottom, 0), dw, max(right, 0),
                             cv2.BORDER_CONSTANT, value=color)
    return img, r, (dw, dh)


def scale_boxes(boxes: np.ndarray, r: float, pad: tuple[float, float],
                src_shape: tuple[int, int]) -> np.ndarray:
    """把 letterbox 空间下的 xyxy 框还原到原图坐标，并裁剪进图像范围。"""
    boxes = boxes.copy()
    boxes[:, [0, 2]] -= pad[0]
    boxes[:, [1, 3]] -= pad[1]
    boxes[:, :4] /= r
    boxes[:, 0::2] = boxes[:, 0::2].clip(0, src_shape[1])
    boxes[:, 1::2] = boxes[:, 1::2].clip(0, src_shape[0])
    return boxes


# ----------------------------------------------------------------------------
# 坐标与概率工具
# ----------------------------------------------------------------------------
def xywh2xyxy(x: np.ndarray) -> np.ndarray:
    """(cx, cy, w, h) → (x1, y1, x2, y2)。"""
    y = x.copy()
    y[..., 0] = x[..., 0] - x[..., 2] / 2
    y[..., 1] = x[..., 1] - x[..., 3] / 2
    y[..., 2] = x[..., 0] + x[..., 2] / 2
    y[..., 3] = x[..., 1] + x[..., 3] / 2
    return y


def softmax(x: np.ndarray) -> np.ndarray:
    """数值稳定的 softmax。"""
    x = x - x.max(axis=-1, keepdims=True)
    e = np.exp(x)
    return e / e.sum(axis=-1, keepdims=True)


def nms(boxes: np.ndarray, scores: np.ndarray, iou_thres: float) -> np.ndarray:
    """非极大值抑制（纯 numpy 实现），返回保留框的下标。"""
    if len(boxes) == 0:
        return np.empty((0,), dtype=np.int64)
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = (x2 - x1) * (y2 - y1)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        w = np.maximum(0.0, xx2 - xx1)
        h = np.maximum(0.0, yy2 - yy1)
        inter = w * h
        iou = inter / (areas[i] + areas[order[1:]] - inter + 1e-9)
        order = order[1:][iou <= iou_thres]     # 抑制 IoU 超阈值的冗余框
    return np.array(keep, dtype=np.int64)


def crop_with_pad(img: np.ndarray, box: tuple[float, float, float, float],
                  pad_ratio: float = 0.1) -> np.ndarray:
    """按检测框裁剪手部区域，四周各外扩 pad_ratio，防止指尖被切掉。"""
    h, w = img.shape[:2]
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    px, py = bw * pad_ratio, bh * pad_ratio
    x1 = int(max(0, x1 - px))
    y1 = int(max(0, y1 - py))
    x2 = int(min(w, x2 + px))
    y2 = int(min(h, y2 + py))
    if x2 - x1 < 2 or y2 - y1 < 2:
        return np.zeros((0, 0, 3), np.uint8)
    return img[y1:y2, x1:x2].copy()

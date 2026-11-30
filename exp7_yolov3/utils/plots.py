# -*- coding: utf-8 -*-
"""检测结果可视化：画框、写类别与置信度标签。"""

import cv2
import numpy as np

# BGR 配色（教学演示用，单类时取第一行主色）
COLORS = [(33, 135, 198), (89, 161, 60), (247, 193, 93), (192, 0, 0),
          (40, 106, 141), (91, 155, 213)]


def colors(i):
    return COLORS[i % len(COLORS)]


def plot_one_box(box, img, label=None, color=None, line_thickness=2):
    """在图像上画一个矩形框，可选标签文字。"""
    tl = line_thickness or max(round(min(img.shape[:2]) * 0.003), 1)
    x1, y1, x2, y2 = [int(v) for v in box]
    cv2.rectangle(img, (x1, y1), (x2, y2), color or COLORS[0], thickness=tl, lineType=cv2.LINE_AA)
    if label:
        tf = max(tl - 1, 1)  # 文字粗细
        w, h = cv2.getTextSize(label, 0, fontScale=tl / 3, thickness=tf)[0]
        y2 = y1 + h + 3
        cv2.rectangle(img, (x1, y1), (x1 + w, y2), color or COLORS[0], -1, cv2.LINE_AA)
        cv2.putText(img, label, (x1, y2 - 3), 0, tl / 3, (255, 255, 255), thickness=tf, lineType=cv2.LINE_AA)


def draw_detections(img0, det, names, conf_thres=0.25):
    """把一张图的检测结果画到原图上。det: Tensor(N, 6) xyxy, conf, cls。"""
    img = img0.copy()
    if det is not None and len(det):
        for *box, conf, cls in det.tolist():
            if conf < conf_thres:
                continue
            label = f'{names[int(cls)]} {conf:.2f}'
            plot_one_box(box, img, label=label, color=colors(int(cls)))
    return img

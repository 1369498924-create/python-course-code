# -*- coding: utf-8 -*-
"""
绘制模块：把检测框、手势数字、置信度、帧率、视频源名称叠加到画面上。

注意：OpenCV 的 putText 只支持 ASCII 字符，因此界面上叠加的文字统一用数字/英文，
中文信息（如日志、按钮）交给 Qt 界面渲染，避免出现“口口口”乱码。
"""

from __future__ import annotations

import cv2
import numpy as np

from core.pipeline import FrameResult

# 每只手用不同颜色，便于区分“左手/右手”
COLORS = [(0, 220, 0), (0, 160, 255), (255, 120, 0), (200, 0, 200), (0, 255, 255)]


def draw_result(frame: np.ndarray, result: FrameResult, fps: float,
                source_name: str, multi_hand: bool = True) -> np.ndarray:
    """在帧上绘制所有识别结果并返回新帧（不修改原帧）。"""
    img = frame.copy()
    h, w = img.shape[:2]
    # 按画面大小自适应字号：以 480p 为基准，小图（如手势裁剪图）字号同步缩小，
    # 避免在预览区放大显示时文字糊成一整块；大图也不至于文字太小。
    scale = max(0.30, min(1.5, min(w, h) / 480.0))
    thick = max(1, int(1.6 * scale))

    # ---- 逐个手部：框 + 标签（整图兜底模式下不画框，只保留数字，避免整屏一个绿边）----
    if not result.fallback:
        for hand in result.hands:
            color = COLORS[hand.hand_id % len(COLORS)]
            x1, y1, x2, y2 = (int(v) for v in hand.det.xyxy)
            cv2.rectangle(img, (x1, y1), (x2, y2), color, thick)

            text = f"{hand.label} {hand.prob:.2f}"
            fs = 0.8 * scale
            (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, fs, thick)
            ty = max(y1 - 8, th + 6)
            cv2.rectangle(img, (x1, ty - th - 6), (x1 + tw + 10, ty + 4), color, -1)
            cv2.putText(img, text, (x1 + 5, ty - 4), cv2.FONT_HERSHEY_SIMPLEX, fs,
                        (255, 255, 255), max(1, thick // 2), cv2.LINE_AA)

    # ---- 左上角：帧率 + 视频源 ----
    info = f"FPS {fps:5.1f} | det {result.detect_ms:4.1f}ms | cls {result.classify_ms:4.1f}ms"
    cv2.putText(img, info, (10, int(28 * scale)), cv2.FONT_HERSHEY_SIMPLEX,
                0.65 * scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, info, (10, int(28 * scale)), cv2.FONT_HERSHEY_SIMPLEX,
                0.65 * scale, (255, 255, 255), max(1, thick // 2), cv2.LINE_AA)
    if source_name:
        cv2.putText(img, source_name[:70], (10, int(52 * scale)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55 * scale, (0, 0, 0), thick + 1, cv2.LINE_AA)
        cv2.putText(img, source_name[:70], (10, int(52 * scale)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55 * scale, (220, 220, 220),
                    max(1, thick // 2), cv2.LINE_AA)

    # ---- 底部横幅：单手势结果 / 多手势加法结果 ----
    if multi_hand and result.sum_text:
        banner = result.sum_text
    elif result.hands:
        banner = f"Gesture: {result.primary}"
    else:
        banner = "No hand detected"

    fs = 1.0 * scale
    (tw, th), _ = cv2.getTextSize(banner, cv2.FONT_HERSHEY_SIMPLEX, fs, thick)
    x0 = (w - tw) // 2
    y0 = h - int(18 * scale)
    overlay = img.copy()
    cv2.rectangle(overlay, (x0 - 14, y0 - th - 10), (x0 + tw + 14, y0 + 10),
                  (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.55, img, 0.45, 0, img)
    cv2.putText(img, banner, (x0, y0), cv2.FONT_HERSHEY_SIMPLEX, fs,
                (0, 255, 255), thick, cv2.LINE_AA)
    return img


def draw_simple_box(frame: np.ndarray, boxes: list[tuple[int, int, int, int]],
                    label: str = "hand") -> np.ndarray:
    """只画框的简易版本（训练脚本预测可视化用）。"""
    img = frame.copy()
    for (x1, y1, x2, y2) in boxes:
        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 255, 0), 2)
        cv2.putText(img, label, (x1, max(y1 - 6, 12)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (0, 255, 0), 2, cv2.LINE_AA)
    return img


def make_grid(images: list[np.ndarray], cols: int = 4, tile: tuple[int, int] = (320, 240)
              ) -> np.ndarray:
    """把多张图拼成网格（报告插图用）。"""
    if not images:
        return np.zeros((10, 10, 3), np.uint8)
    rows = []
    for i in range(0, len(images), cols):
        row = [cv2.resize(im, tile, interpolation=cv2.INTER_AREA) for im in images[i:i + cols]]
        while len(row) < cols:                         # 不足一行用黑图补齐
            row.append(np.zeros((tile[1], tile[0], 3), np.uint8))
        rows.append(np.hstack(row))
    return np.vstack(rows)

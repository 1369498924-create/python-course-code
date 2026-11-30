# -*- coding: utf-8 -*-
"""
视频预览控件：把 numpy 图像（BGR）显示到 Qt 界面上，按比例自适应缩放。
"""

from __future__ import annotations

import cv2
import numpy as np
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPainter, QPixmap
from PyQt5.QtWidgets import QLabel, QSizePolicy


def ndarray_to_qimage(frame: np.ndarray) -> QImage:
    """BGR numpy → QImage（RGB888）。"""
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    h, w, c = rgb.shape
    return QImage(rgb.data, w, h, c * w, QImage.Format_RGB888).copy()


class VideoPanel(QLabel):
    """视频预览区：保持宽高比显示，画面居中。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(720, 540)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background-color:#111; color:#888; font-size:16px;")
        self.setText("点击「开始」按钮启动手势识别")
        self._frame: np.ndarray | None = None

    # ------------------------------------------------------------------
    def set_frame(self, frame: np.ndarray) -> None:
        """接收一帧 BGR 图像并刷新显示。"""
        self._frame = frame
        self._refresh()

    def current_frame(self) -> np.ndarray | None:
        return self._frame

    def clear_frame(self, text: str = "已停止") -> None:
        self._frame = None
        self.clear()
        self.setText(text)

    # ------------------------------------------------------------------
    def _refresh(self) -> None:
        if self._frame is None:
            return
        img = ndarray_to_qimage(self._frame)
        pix = QPixmap.fromImage(img).scaled(self.size(), Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation)
        self.setPixmap(pix)

    def resizeEvent(self, event):                     # noqa: N802
        super().resizeEvent(event)
        self._refresh()

    def paintEvent(self, event):                      # noqa: N802
        # 背景绘制交给父类，pixmap 已按比例缩放居中
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.black)
        painter.end()
        super().paintEvent(event)

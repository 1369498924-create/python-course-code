# -*- coding: utf-8 -*-
"""
推理工作线程：把「读帧 → 检测 → 识别 → 绘制」放到 QThread 中执行，
通过 Qt 信号把结果送回主线程刷新界面，保证界面不卡顿。

界面线程只负责显示，所有耗时操作（模型推理、视频解码）都在本线程完成。
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from PyQt5.QtCore import QThread, pyqtSignal

from config.settings import AppConfig
from core.pipeline import FrameResult, GesturePipeline
from utils.drawing import draw_result
from utils.logger import get_logger
from video.source import create_source


class InferenceWorker(QThread):
    """手势识别工作线程。"""

    # (标注后的画面, 结果信息字典)
    frame_ready = pyqtSignal(object, object)
    # 运行出错（模型缺失、摄像头占用等）
    error = pyqtSignal(str)
    # 视频源正常播放结束
    source_finished = pyqtSignal()

    def __init__(self, cfg: AppConfig, project_root: Path, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.project_root = Path(project_root)
        self.log = get_logger("worker")
        self._running = True
        self._paused = False
        self.fps = 0.0
        self.last_annotated: np.ndarray | None = None

        # 模型只加载一次，多次启停复用同一份 ONNX 会话
        self.pipeline = GesturePipeline(cfg)

    # ------------------------------------------------------------------
    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def stop(self) -> None:
        """请求线程退出（run() 会在下一轮循环检测到）。"""
        self._running = False
        self.requestInterruption()
        self.wait(3000)

    # ------------------------------------------------------------------
    def run(self) -> None:                     # noqa: D401
        src = None
        try:
            src = create_source(self.cfg.video, self.project_root)
            self.log.info("视频源已启动：%s（抽帧频率 1/%d）",
                          self.cfg.video.source_type, self.cfg.video.frame_skip)

            # 视频/图片序列按标称帧率或 25fps 匀速播放，模拟实时观察
            target_interval = 1.0 / (src.fps_hint() or 25.0) if self.cfg.video.source_type != "camera" else 0.0
            ema = self.cfg.ui.fps_ema
            last_t = time.perf_counter()

            while self._running and not self.isInterruptionRequested():
                if self._paused:
                    self.msleep(20)
                    continue

                ok, frame, name = src.read()
                if not ok:
                    self.log.info("视频源播放结束")
                    self.source_finished.emit()
                    break

                result: FrameResult = self.pipeline.run(frame)
                annotated = draw_result(frame, result, self.fps, name,
                                       multi_hand=self.cfg.pipeline.multi_hand)

                # 帧率统计（指数滑动平均，避免数字跳动）
                now = time.perf_counter()
                inst = 1.0 / max(now - last_t, 1e-6)
                self.fps = inst if self.fps == 0 else ema * self.fps + (1 - ema) * inst
                last_t = now

                self.last_annotated = annotated
                self.frame_ready.emit(annotated, {
                    "fps": self.fps,
                    "name": name,
                    "digits": result.digits,
                    "sum_text": result.sum_text,
                    "primary": result.primary,
                    "det_ms": result.detect_ms,
                    "cls_ms": result.classify_ms,
                })

                # 匀速播放（抽帧后按目标帧间隔睡眠）
                if target_interval > 0:
                    sleep = target_interval - (time.perf_counter() - now)
                    if sleep > 0:
                        self.msleep(int(sleep * 1000))
                        last_t = time.perf_counter()

        except Exception as exc:               # 任何异常都上报界面，避免线程静默退出
            self.log.error("识别线程异常：%s", exc, exc_info=True)
            self.error.emit(str(exc))
        finally:
            if src is not None:
                src.release()
            self._running = False

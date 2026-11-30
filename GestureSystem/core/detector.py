# -*- coding: utf-8 -*-
"""
手部检测器：封装 YOLOv5n（ONNX 格式）的预处理、推理与后处理。

对外只暴露一个方法：
    detections = detector.detect(frame_bgr)
    -> [Detection(x1, y1, x2, y2, conf, cls), ...]   坐标单位：原图像素

该模块不依赖 PyTorch，仅依赖 onnxruntime + numpy + opencv，便于轻量部署。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime as ort

from config.settings import DetectorConfig
from core.image_utils import letterbox, nms, scale_boxes, xywh2xyxy


@dataclass
class Detection:
    """一个手部检测结果（xyxy 像素坐标 + 置信度 + 类别）。"""
    x1: float
    y1: float
    x2: float
    y2: float
    conf: float
    cls: int = 0

    @property
    def xyxy(self) -> tuple[float, float, float, float]:
        return self.x1, self.y1, self.x2, self.y2

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    @property
    def center_x(self) -> float:
        return (self.x1 + self.x2) / 2


class HandDetector:
    """YOLOv5 手部检测器（ONNX Runtime 推理）。"""

    def __init__(self, cfg: DetectorConfig, model_path: str | None = None,
                 providers: list[str] | None = None):
        self.cfg = cfg
        self.imgsz = cfg.imgsz
        self.conf_thres = cfg.conf_thres
        self.iou_thres = cfg.iou_thres
        self.max_det = cfg.max_det
        self.class_names = cfg.class_names

        path = model_path or cfg.model_path
        if not Path(path).is_file():
            raise FileNotFoundError(
                f"检测模型不存在：{path}\n请先运行 train/export_onnx.py 导出 ONNX 模型")

        # CPU 推理时限制线程数，避免和界面线程抢占资源；CUDA 环境下自动使用 GPU
        available = ort.get_available_providers()
        if providers is None:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] \
                if "CUDAExecutionProvider" in available else ["CPUExecutionProvider"]
        providers = [p for p in providers if p in available] or ["CPUExecutionProvider"]

        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        so.intra_op_num_threads = 4
        so.log_severity_level = 3
        self.session = ort.InferenceSession(path, sess_options=so, providers=providers)
        self.provider = self.session.get_providers()[0]

        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        self.input_shape = inp.shape            # [1, 3, H, W]（静态导出）
        self.output_name = self.session.get_outputs()[0].name

        self._warmup()

    # ------------------------------------------------------------------
    def _warmup(self) -> None:
        """用一张空图预热，避免首帧推理耗时异常（首次会做内存分配与算子优化）。"""
        dummy = np.zeros((1, 3, self.imgsz, self.imgsz), np.float32)
        try:
            self.session.run([self.output_name], {self.input_name: dummy})
        except Exception:
            pass

    # ------------------------------------------------------------------
    def preprocess(self, frame: np.ndarray) -> tuple[np.ndarray, float, tuple[float, float]]:
        """BGR 帧 → letterbox → RGB → [0,1] → NCHW。"""
        img, r, pad = letterbox(frame, self.imgsz, stride=32)
        img = img[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0
        img = np.ascontiguousarray(img[None])       # (1, 3, H, W)
        return img, r, pad

    # ------------------------------------------------------------------
    def detect(self, frame: np.ndarray) -> list[Detection]:
        """对单帧图像做手部检测。"""
        if frame is None or frame.size == 0:
            return []

        img, r, pad = self.preprocess(frame)
        out = self.session.run([self.output_name], {self.input_name: img})[0]

        # YOLOv5 默认导出输出形如 (1, N, 5+nc)，若被转置则先还原
        pred = np.asarray(out)
        if pred.ndim == 3:
            pred = pred[0]
        if pred.shape[0] < pred.shape[1]:           # (5+nc, N) → (N, 5+nc)
            pred = pred.T

        if pred.size == 0:
            return []

        # 置信度 = 目标置信度 * 类别概率最大值（单类时即 obj_conf）
        obj = pred[:, 4]
        cls_prob = pred[:, 5:]
        if cls_prob.shape[1] == 0:
            scores = obj
            labels = np.zeros_like(obj, dtype=np.int64)
        else:
            labels = cls_prob.argmax(axis=1)
            scores = obj * cls_prob[np.arange(len(pred)), labels]

        keep = scores > self.conf_thres
        if not keep.any():
            return []
        boxes_xywh = pred[keep, :4]
        scores = scores[keep]
        labels = labels[keep]

        boxes = xywh2xyxy(boxes_xywh)
        boxes = scale_boxes(boxes, r, pad, frame.shape[:2])

        # 类别内 NMS
        idx = nms(boxes, scores, self.iou_thres)[: self.max_det]
        dets: list[Detection] = []
        for i in idx:
            x1, y1, x2, y2 = boxes[i]
            if (x2 - x1) < 2 or (y2 - y1) < 2:
                continue
            dets.append(Detection(float(x1), float(y1), float(x2), float(y2),
                                  float(scores[i]), int(labels[i])))
        return dets

    # ------------------------------------------------------------------
    def benchmark(self, frame: np.ndarray, n: int = 20) -> float:
        """统计纯推理耗时（毫秒），用于报告中的性能分析。"""
        img, _, _ = self.preprocess(frame)
        t0 = time.perf_counter()
        for _ in range(n):
            self.session.run([self.output_name], {self.input_name: img})
        return (time.perf_counter() - t0) / n * 1000

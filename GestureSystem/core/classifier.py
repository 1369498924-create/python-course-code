# -*- coding: utf-8 -*-
"""
手势分类器：封装 ResNet18（ONNX 格式）的手势 0-9 识别。

输入约定与训练完全一致：
    裁剪出的手部区域 → BGR 转 RGB → 直接 resize 到 (imgsz, imgsz)
    → /255 → ImageNet 均值方差归一化 → NCHW
"""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from config.settings import ClassifierConfig
from core.image_utils import softmax


class GestureClassifier:
    """手势数字分类器（ONNX Runtime 推理）。"""

    def __init__(self, cfg: ClassifierConfig, model_path: str | None = None,
                 providers: list[str] | None = None):
        self.cfg = cfg
        self.imgsz = cfg.imgsz
        self.classes = cfg.classes
        self.mean = np.array(cfg.mean, np.float32).reshape(1, 3, 1, 1)
        self.std = np.array(cfg.std, np.float32).reshape(1, 3, 1, 1)

        path = model_path or cfg.model_path
        if not Path(path).is_file():
            raise FileNotFoundError(
                f"分类模型不存在：{path}\n请先运行 train/export_onnx.py 导出 ONNX 模型")

        available = ort.get_available_providers()
        if providers is None:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] \
                if "CUDAExecutionProvider" in available else ["CPUExecutionProvider"]
        providers = [p for p in providers if p in available] or ["CPUExecutionProvider"]

        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        so.intra_op_num_threads = 2          # 分类模型很小，2 线程足够
        so.log_severity_level = 3
        self.session = ort.InferenceSession(path, sess_options=so, providers=providers)
        self.provider = self.session.get_providers()[0]
        self.input_name = self.session.get_inputs()[0].name
        self.output_name = self.session.get_outputs()[0].name
        self._warmup()

    # ------------------------------------------------------------------
    def _warmup(self) -> None:
        """预热一次，避免首帧耗时抖动。"""
        try:
            dummy = np.zeros((1, 3, self.imgsz, self.imgsz), np.float32)
            self.session.run([self.output_name], {self.input_name: dummy})
        except Exception:
            pass

    # ------------------------------------------------------------------
    def preprocess_batch(self, patches: list[np.ndarray]) -> np.ndarray:
        """把若干张手部裁剪图组成一个 batch 输入张量。"""
        arrs = []
        for p in patches:
            if p is None or p.size == 0:
                p = np.zeros((self.imgsz, self.imgsz, 3), np.uint8)
            # 与训练一致：直接 resize（不做 letterbox），保证不引入黑边
            p = cv2.resize(p, (self.imgsz, self.imgsz), interpolation=cv2.INTER_AREA)
            p = cv2.cvtColor(p, cv2.COLOR_BGR2RGB)
            arrs.append(p)
        batch = np.stack(arrs).astype(np.float32) / 255.0     # (N, H, W, 3)
        batch = batch.transpose(0, 3, 1, 2)                   # (N, 3, H, W)
        batch = (batch - self.mean) / self.std
        return np.ascontiguousarray(batch)

    # ------------------------------------------------------------------
    def classify(self, patch: np.ndarray) -> tuple[str, float, np.ndarray]:
        """识别单张手部图，返回 (数字标签, 置信度, 全部类别概率)。"""
        res = self.classify_batch([patch])
        return res[0]

    def classify_batch(self, patches: list[np.ndarray]
                       ) -> list[tuple[str, float, np.ndarray]]:
        """批量识别（一帧里有多只手时只做一次 ONNX 推理）。"""
        if not patches:
            return []
        batch = self.preprocess_batch(patches)
        logits = self.session.run([self.output_name], {self.input_name: batch})[0]
        probs = softmax(np.asarray(logits, np.float64))
        out: list[tuple[str, float, np.ndarray]] = []
        for i in range(probs.shape[0]):
            idx = int(probs[i].argmax())
            out.append((self.classes[idx], float(probs[i][idx]), probs[i]))
        return out

    # ------------------------------------------------------------------
    def benchmark(self, patch: np.ndarray, n: int = 50) -> float:
        """统计单张手部图的平均推理耗时（毫秒）。"""
        batch = self.preprocess_batch([patch])
        t0 = time.perf_counter()
        for _ in range(n):
            self.session.run([self.output_name], {self.input_name: batch})
        return (time.perf_counter() - t0) / n * 1000

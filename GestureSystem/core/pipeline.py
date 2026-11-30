# -*- coding: utf-8 -*-
"""
检测 + 识别 串联管线（系统的核心算法层）。

流程：读帧 → YOLOv5 检测手部框 → 按框裁剪（外扩）→ ResNet18 批量识别手势
      → 汇总结果（单手势直接给数字；多手势给出两手数字及加法结果）
界面层（ui/）只调用本模块，不直接接触 ONNX 细节，实现「界面—算法」解耦。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from config.settings import AppConfig
from core.classifier import GestureClassifier
from core.detector import Detection, HandDetector
from core.image_utils import crop_with_pad


@dataclass
class HandResult:
    """一只手的完整识别结果。"""
    det: Detection
    label: str                 # 识别出的数字（字符串，'0'~'9'）
    prob: float                # 该数字的分类置信度
    probs: np.ndarray          # 10 类的完整概率分布（用于调试/展示 top-k）
    patch: np.ndarray | None = None      # 裁剪出的手部图（可选，用于日志/调试图）
    hand_id: int = 0


@dataclass
class FrameResult:
    """一帧画面的全部识别结果。"""
    hands: list[HandResult] = field(default_factory=list)
    sum_text: str = ""                 # 多手势加法文本，如 "3 + 5 = 8"
    detect_ms: float = 0.0             # 检测耗时
    classify_ms: float = 0.0           # 分类耗时
    total_ms: float = 0.0              # 本帧算法总耗时
    fallback: bool = False             # 是否走了「整图分类」兜底（未检测到手部框）

    @property
    def digits(self) -> list[str]:
        return [h.label for h in self.hands]

    @property
    def primary(self) -> str:
        """单手势模式下展示的数字：取置信度最高的一只手。"""
        if not self.hands:
            return "-"
        return max(self.hands, key=lambda h: h.prob).label


class GesturePipeline:
    """手势识别算法管线：检测 → 裁剪 → 识别 → 汇总。"""

    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.detector = HandDetector(cfg.detector, cfg.resolve(cfg.detector.model_path))
        self.classifier = GestureClassifier(cfg.classifier,
                                            cfg.resolve(cfg.classifier.model_path))
        self.pad_ratio = cfg.pipeline.pad_ratio
        self.min_box = cfg.pipeline.min_box_size
        self.multi_hand = cfg.pipeline.multi_hand
        self.max_hands = cfg.pipeline.max_hands
        self.whole_image_fallback = getattr(cfg.pipeline, "whole_image_fallback", True)
        self.fallback_max_side = getattr(cfg.pipeline, "fallback_max_side", 320)
        self._fallback = False

    # ------------------------------------------------------------------
    def run(self, frame: np.ndarray) -> FrameResult:
        """对一帧图像执行完整管线。"""
        t0 = time.perf_counter()

        dets = self.detector.detect(frame)
        t_det = (time.perf_counter() - t0) * 1000

        # 过滤太小的框（多为误检），并按面积从大到小排序，保证两只手顺序稳定
        dets = [d for d in dets if min(d.width, d.height) >= self.min_box]
        dets.sort(key=lambda d: d.width * d.height, reverse=True)

        # 兜底策略：图像本身已经是「一只手填满画面」的裁剪图（课程 GestureAll 数据集就是这个形态），
        # 检测器可能因为缺少上下文检不出框，此时直接把整张图当作手部区域交给分类器。
        # 只对尺寸较小的已裁剪图片生效，摄像头/视频这类大画面检不到手就是真的没有手。
        h, w = frame.shape[:2]
        can_fallback = (self.whole_image_fallback
                        and max(h, w) <= self.fallback_max_side)
        if not dets and can_fallback:
            dets = [Detection(x1=0.0, y1=0.0, x2=float(w), y2=float(h), conf=1.0, cls=0)]
            self._fallback = True
        else:
            self._fallback = False

        patches = [crop_with_pad(frame, d.xyxy, self.pad_ratio) for d in dets]
        valid_idx = [i for i, p in enumerate(patches) if p.size > 0]
        t_cls = 0.0
        hands: list[HandResult] = []

        if valid_idx:
            t1 = time.perf_counter()
            preds = self.classifier.classify_batch([patches[i] for i in valid_idx])
            t_cls = (time.perf_counter() - t1) * 1000

            for order, (i, pred) in enumerate(zip(valid_idx, preds)):
                label, prob, probs = pred
                if prob < self.cfg.classifier.prob_thres:
                    label = "?"                    # 置信度过低，标记为不确定
                hands.append(HandResult(det=dets[i], label=label, prob=prob,
                                        probs=probs, patch=patches[i], hand_id=order))

        # 按“从左到右”的视觉顺序编号，方便多手势时阅读
        hands.sort(key=lambda h: h.det.center_x)
        for k, h in enumerate(hands):
            h.hand_id = k

        res = FrameResult(hands=hands, detect_ms=t_det, classify_ms=t_cls,
                          total_ms=(time.perf_counter() - t0) * 1000,
                          fallback=self._fallback)
        res.sum_text = self._make_sum_text(hands)
        return res

    # ------------------------------------------------------------------
    def _make_sum_text(self, hands: list[HandResult]) -> str:
        """多手势加法：取画面中最靠左、最靠右的两只手做数字相加。"""
        if not self.multi_hand:
            return ""
        numeric = [h for h in hands if h.label.isdigit()]
        if len(numeric) < 2:
            return ""
        pair = numeric[: self.max_hands]
        a, b = int(pair[0].label), int(pair[1].label)
        return f"{a} + {b} = {a + b}"

    # ------------------------------------------------------------------
    def close(self) -> None:
        """释放 ONNX 会话（可选，进程退出时自动回收）。"""
        self.detector.session = None       # type: ignore[assignment]
        self.classifier.session = None     # type: ignore[assignment]

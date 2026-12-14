# -*- coding: utf-8 -*-
"""
检测 + 识别 串联管线（系统的核心算法层）。

流程：读帧 → YOLOv5 检测手部框 → 按框裁剪（外扩）→ ResNet18 批量识别手势
      → 汇总结果（单手势直接给数字；多手势给出两手数字及加法结果）
界面层（ui/）只调用本模块，不直接接触 ONNX 细节，实现「界面—算法」解耦。
"""

from __future__ import annotations

import time
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path

import logging

import numpy as np

from config.settings import AppConfig
from core.classifier import GestureClassifier
from core.detector import Detection, HandDetector
from core.image_utils import crop_with_pad

log = logging.getLogger(__name__)


@dataclass
class HandResult:
    """一只手的完整识别结果。"""
    det: Detection
    label: str                 # 识别出的数字（字符串，'0'~'9'）
    prob: float                # 该数字的分类置信度
    probs: np.ndarray          # 10 类的完整概率分布（用于调试/展示 top-k）
    patch: np.ndarray | None = None      # 裁剪出的手部图（可选，用于日志/调试图）
    hand_id: int = 0
    smoothed: bool = False               # 该帧的标签是否来自时序投票（改写过的）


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
        # 摄像头默认优先使用「本人手势微调」的模型（存在时），图片/视频用通用模型
        cls_path = cfg.classifier.model_path
        cam_path = getattr(cfg.classifier, "model_path_camera", "")
        if cfg.video.source_type == "camera" and cam_path \
                and Path(cfg.resolve(cam_path)).is_file():
            cls_path = cam_path
        self.classifier = GestureClassifier(cfg.classifier, cfg.resolve(cls_path))
        self.classifier_path = str(cfg.resolve(cls_path))
        self.pad_ratio = cfg.pipeline.pad_ratio
        self.min_box = cfg.pipeline.min_box_size
        self.multi_hand = cfg.pipeline.multi_hand
        self.max_hands = cfg.pipeline.max_hands
        self.whole_image_fallback = getattr(cfg.pipeline, "whole_image_fallback", True)
        self.fallback_max_side = getattr(cfg.pipeline, "fallback_max_side", 320)
        # 多裁剪投票只对「真实场景画面」（摄像头 / 本地视频）启用；
        # 图片文件夹里多是已经裁得很紧的手势图，再外扩/方形裁剪反而会切掉手指。
        # 摄像头模式还受 tta_camera 控制：专用模型微调后单裁剪已够准，TTA 只是白花 4 倍算力。
        src = cfg.video.source_type
        if src == "camera":
            self.tta = bool(getattr(cfg.pipeline, "tta_camera", False))
        else:
            self.tta = bool(getattr(cfg.pipeline, "tta", True)) and src in ("camera", "video")
        self.square_crop = self.tta and bool(getattr(cfg.pipeline, "square_crop", True))
        self.smooth_window = int(getattr(cfg.pipeline, "smooth_window", 0) or 0)
        self.max_box_frac = float(getattr(cfg.pipeline, "max_box_frac", 0.55))
        self.min_aspect = float(getattr(cfg.pipeline, "min_aspect", 0.22))
        self.max_aspect = float(getattr(cfg.pipeline, "max_aspect", 4.5))
        # 面积/宽高比过滤只用于真实场景（摄像头/视频）；图片文件夹里是紧致手势图，
        # 框本来就几乎等于整幅图，过滤会把手势图误杀。
        self.apply_box_filter = cfg.video.source_type in ("camera", "video")
        self._hist: deque[str] = deque(maxlen=max(1, self.smooth_window))
        self._fallback = False
        log.info("手势分类模型：%s（TTA=%s，框过滤=%s，时序平滑=%d）",
                 Path(self.classifier_path).name, self.tta, self.apply_box_filter,
                 self.smooth_window)

    # ------------------------------------------------------------------
    def run(self, frame: np.ndarray) -> FrameResult:
        """对一帧图像执行完整管线。"""
        t0 = time.perf_counter()

        dets = self.detector.detect(frame)
        t_det = (time.perf_counter() - t0) * 1000

        # 过滤太小的框（多为误检），并按面积从大到小排序，保证两只手顺序稳定
        dets = [d for d in dets if min(d.width, d.height) >= self.min_box]
        # 再按「面积占比 + 宽高比」过滤：误检常出现在脸/手臂/物体上，
        # 这类框要么几乎占满画面，要么又扁又长，直接把它们剔除，避免把背景当手做分类。
        frame_h, frame_w = frame.shape[:2]
        frame_area = float(frame_h * frame_w) + 1e-9
        kept = []
        for d in dets:
            if self.apply_box_filter:
                frac = (d.width * d.height) / frame_area
                aspect = d.width / max(1e-6, d.height)
                if frac > self.max_box_frac or not (self.min_aspect <= aspect <= self.max_aspect):
                    continue
            kept.append(d)
        dets = kept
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
            # 每只手生成若干「裁剪版本」：松紧不同的外扩框 + 方形居中框，
            # 分类后按概率平均（TTA）。摄像头里检测框往往比训练集的紧致裁剪松得多，
            # 只按单一外扩比例裁剪会让手的占比偏离训练分布，这里用多版本平均来稳。
            crops_per_hand: list[list[np.ndarray]] = []
            flat: list[np.ndarray] = []
            for i in valid_idx:
                if self._fallback:
                    variants = [patches[i]]
                else:
                    variants = self._crop_variants(frame, dets[i])
                sel = [v for v in variants if v.size > 0 and min(v.shape[:2]) >= 8] \
                    or [patches[i]]
                crops_per_hand.append(sel)
                flat.extend(sel)

            t1 = time.perf_counter()
            preds = self.classifier.classify_batch(flat)
            t_cls = (time.perf_counter() - t1) * 1000

            ptr = 0
            for order, (i, group) in enumerate(zip(valid_idx, crops_per_hand)):
                group_preds = preds[ptr:ptr + len(group)]
                ptr += len(group)
                # 多版本概率取平均后再决策；单版本时就是原来的结果
                if len(group_preds) == 1:
                    label, prob, probs = group_preds[0]
                else:
                    mean_probs = np.mean([p[2] for p in group_preds], axis=0)
                    mean_probs = mean_probs / max(1e-9, mean_probs.sum())
                    idx = int(mean_probs.argmax())
                    label, prob, probs = (self.classifier.classes[idx],
                                          float(mean_probs[idx]), mean_probs)
                if prob < self.cfg.classifier.prob_thres:
                    label = "?"                    # 置信度过低，标记为不确定
                hands.append(HandResult(det=dets[i], label=label, prob=prob,
                                        probs=probs, patch=patches[i], hand_id=order))

        # 按“从左到右”的视觉顺序编号，方便多手势时阅读
        hands.sort(key=lambda h: h.det.center_x)
        for k, h in enumerate(hands):
            h.hand_id = k

        self._smooth(hands)                 # 摄像头单手势时序投票（窗口为 0 时不生效）

        res = FrameResult(hands=hands, detect_ms=t_det, classify_ms=t_cls,
                          total_ms=(time.perf_counter() - t0) * 1000,
                          fallback=self._fallback)
        res.sum_text = self._make_sum_text(hands)
        return res

    # ------------------------------------------------------------------
    def _crop_variants(self, frame: np.ndarray, det: Detection) -> list[np.ndarray]:
        """为一只手的检测框生成多个裁剪版本（松紧外扩 + 方形居中）。"""
        out: list[np.ndarray] = []
        ratios = [0.06, self.pad_ratio, 0.24] if self.tta else [self.pad_ratio]
        for r in ratios:
            out.append(crop_with_pad(frame, det.xyxy, r))
        if self.square_crop:
            out.append(self._square_crop(frame, det.xyxy))
        return out

    # ------------------------------------------------------------------
    def _square_crop(self, frame: np.ndarray, box: tuple[float, float, float, float],
                     scale: float = 1.30) -> np.ndarray:
        """以检测框中心裁出一个正方形区域（边长 = 1.3×框长边）。

        训练集里的手几乎填满画面，而摄像头里框住了手 + 手腕 + 背景；
        方形居中裁剪能把手的占比拉回接近训练时的样子。
        """
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = box
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        side = max(x2 - x1, y2 - y1) * scale
        side = max(side, 8.0)
        sx1, sy1 = int(max(0, cx - side / 2)), int(max(0, cy - side / 2))
        sx2, sy2 = int(min(w, cx + side / 2)), int(min(h, cy + side / 2))
        if sx2 - sx1 < 2 or sy2 - sy1 < 2:
            return np.zeros((0, 0, 3), np.uint8)
        return frame[sy1:sy2, sx1:sx2].copy()

    # ------------------------------------------------------------------
    def _smooth(self, hands: list[HandResult]) -> None:
        """单手势场景下的时序投票，抑制逐帧抖动（摄像头推荐窗口 5）。"""
        if self.smooth_window <= 1 or len(hands) != 1:
            self._hist.clear()
            return
        h = hands[0]
        if not h.label.isdigit():
            self._hist.clear()
            return
        self._hist.append(h.label)
        if len(self._hist) < 2:
            return
        label, cnt = Counter(self._hist).most_common(1)[0]
        if label != h.label:
            h.label = label
            h.prob = cnt / len(self._hist)
            h.smoothed = True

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

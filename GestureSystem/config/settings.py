# -*- coding: utf-8 -*-
"""
config/config.yaml 的加载与校验模块。

设计思路
--------
所有可变参数（模型地址、置信度阈值、NMS 阈值、抽帧频率、视频源、日志级别等）
统一放在 config/config.yaml 中，程序通过本模块读入并转成 dataclass 对象，
业务代码只依赖 dataclass 字段，不再硬编码任何魔法数字，做到「改配置不改代码」。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# 工程根目录（config 的上一级）
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"


# ----------------------------------------------------------------------------
# 各功能模块的配置数据结构
# ----------------------------------------------------------------------------
@dataclass
class DetectorConfig:
    """手部检测器（YOLOv5 ONNX）配置。"""
    model_path: str = "models/hand_det.onnx"
    conf_thres: float = 0.35
    iou_thres: float = 0.45
    imgsz: int = 416
    max_det: int = 6
    class_names: list[str] = field(default_factory=lambda: ["hand"])


@dataclass
class ClassifierConfig:
    """手势分类器（ResNet18 ONNX）配置。"""
    model_path: str = "models/gesture_cls.onnx"
    # 摄像头专用模型（用本人手势微调后导出，fp32，44.7MB）；文件不存在时自动回退到 model_path
    # 注：int8 动态量化版在 x86 CPU 上实测比 fp32 慢 12 倍（33ms vs 2.7ms），故不采用
    model_path_camera: str = "models/gesture_cls_camera.onnx"
    imgsz: int = 112
    classes: list[str] = field(default_factory=lambda: [str(i) for i in range(10)])
    # 训练时使用的 ImageNet 归一化参数，推理必须与训练严格一致
    mean: list[float] = field(default_factory=lambda: [0.485, 0.456, 0.406])
    std: list[float] = field(default_factory=lambda: [0.229, 0.224, 0.225])
    prob_thres: float = 0.0          # 低于该置信度视为「不确定」，0 表示不过滤


@dataclass
class PipelineConfig:
    """检测→识别串联管线配置。"""
    pad_ratio: float = 0.10          # 检测框外扩比例，避免指尖/手腕被裁掉
    min_box_size: int = 20           # 过小的检测框直接丢弃
    multi_hand: bool = True          # 是否启用多手势（两手相加）
    max_hands: int = 2               # 参与加法的手势数量上限
    whole_image_fallback: bool = True  # 未检测到手时，把整张图当手部区域做分类（适配已裁剪好的手势图）
    fallback_max_side: int = 320     # 整图兜底只对「已裁剪的小图」生效，摄像头/视频大画面不做兜底
    tta: bool = True                 # 多尺度裁剪 + 概率平均（抗检测框松紧不一）
    # 摄像头专用模型已用本人数据微调，单一裁剪就够准，再叠 TTA 只会多花 4 倍时间、拖到 16FPS
    tta_camera: bool = False
    square_crop: bool = True         # 方形居中裁剪，让手在输入图中的占比与训练集一致
    smooth_window: int = 0           # 时序平滑窗口（摄像头推荐 5，0 表示不平滑）
    max_box_frac: float = 0.55       # 检测框面积超过整幅画面的比例则丢弃（多为误检到的躯干/背景）
    min_aspect: float = 0.22         # 框宽高比下限（过扁的框基本不是手）
    max_aspect: float = 4.5          # 框宽高比上限


@dataclass
class VideoConfig:
    """视频源配置。"""
    source_type: str = "camera"      # camera / video / folder
    camera_index: int = 0
    video_path: str = "demo_videos/demo_gesture.mp4"
    folder_path: str = ""            # 为空则使用课程数据 test 目录
    frame_skip: int = 1              # 抽帧频率：每隔 N 帧处理一次
    loop: bool = True                # 视频/文件夹播完后是否循环
    width: int = 960                 # 摄像头采集宽度
    height: int = 720                # 摄像头采集高度


@dataclass
class UIConfig:
    window_title: str = "手势识别系统 - YOLOv5 + ResNet18 + ONNX"
    window_size: str = "1280x800"
    fps_ema: float = 0.85            # FPS 显示的指数滑动平均系数


@dataclass
class LogConfig:
    level: str = "INFO"
    log_dir: str = "logs"
    max_bytes: int = 1_000_000
    backup_count: int = 5


@dataclass
class AppConfig:
    """整个系统的配置聚合对象。"""
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    classifier: ClassifierConfig = field(default_factory=ClassifierConfig)
    pipeline: PipelineConfig = field(default_factory=PipelineConfig)
    video: VideoConfig = field(default_factory=VideoConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    logging: LogConfig = field(default_factory=LogConfig)

    def resolve(self, path: str) -> str:
        """把配置中的相对路径解析为绝对路径（相对工程根目录）。"""
        p = Path(path)
        return str(p if p.is_absolute() else PROJECT_ROOT / p)


# ----------------------------------------------------------------------------
# 读取 / 校验
# ----------------------------------------------------------------------------
def _build(cls: Any, data: dict[str, Any] | None) -> Any:
    """用 dict 构造 dataclass，忽略未知键（便于配置向前兼容）。"""
    if not data:
        return cls()
    allowed = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    return cls(**{k: v for k, v in data.items() if k in allowed})


def load_config(path: str | Path | None = None) -> AppConfig:
    """读取 YAML 配置并校验关键字段。"""
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.is_file():
        raise FileNotFoundError(f"配置文件不存在：{cfg_path}")

    with open(cfg_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    cfg = AppConfig(
        detector=_build(DetectorConfig, raw.get("detector")),
        classifier=_build(ClassifierConfig, raw.get("classifier")),
        pipeline=_build(PipelineConfig, raw.get("pipeline")),
        video=_build(VideoConfig, raw.get("video")),
        ui=_build(UIConfig, raw.get("ui")),
        logging=_build(LogConfig, raw.get("logging")),
    )
    validate_config(cfg)
    return cfg


def validate_config(cfg: AppConfig) -> None:
    """配置合法性校验：阈值范围、来源类型、必要的模型文件。"""
    if not 0.0 < cfg.detector.conf_thres < 1.0:
        raise ValueError("detector.conf_thres 必须在 (0, 1) 之间")
    if not 0.0 < cfg.detector.iou_thres < 1.0:
        raise ValueError("detector.iou_thres 必须在 (0, 1) 之间")
    if cfg.detector.imgsz % 32 != 0:
        raise ValueError("detector.imgsz 必须是 32 的倍数（YOLOv5 下采样要求）")
    if cfg.video.source_type not in {"camera", "video", "folder"}:
        raise ValueError("video.source_type 只能是 camera / video / folder")
    if cfg.video.frame_skip < 1:
        raise ValueError("video.frame_skip 必须 >= 1")

    # 模型文件缺失时只给出警告，便于首次运行前先导出模型
    for name, rel in (("检测模型", cfg.detector.model_path),
                      ("分类模型", cfg.classifier.model_path)):
        p = Path(cfg.resolve(rel))
        if not p.is_file():
            print(f"[warn] {name}不存在：{p}，请先运行 train/export_onnx.py 导出")


def save_config(cfg: AppConfig, path: str | Path | None = None) -> None:
    """把当前配置写回 YAML（供界面修改参数后持久化）。"""
    target = Path(path) if path else DEFAULT_CONFIG_PATH
    data = {
        "detector": cfg.detector.__dict__,
        "classifier": cfg.classifier.__dict__,
        "pipeline": cfg.pipeline.__dict__,
        "video": cfg.video.__dict__,
        "ui": cfg.ui.__dict__,
        "logging": cfg.logging.__dict__,
    }
    with open(target, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


if __name__ == "__main__":     # 简单自检：打印解析后的配置
    c = load_config()
    print(c)
    print("模型目录：", c.resolve("models"))
    print("说明：可用环境变量 GESTURE_CONFIG 指定其他配置文件")
    os.environ.get("GESTURE_CONFIG")

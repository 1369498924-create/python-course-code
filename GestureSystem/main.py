# -*- coding: utf-8 -*-
"""
程序入口：启动 PyQt5 手势识别系统界面。

用法：
    python main.py                       # 使用 config/config.yaml 的默认配置
    python main.py --source camera       # 指定视频源启动
    python main.py --config other.yaml    # 指定其他配置文件
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 保证从任意目录运行都能找到工程内的包
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from config.settings import load_config
from ui.main_window import MainWindow
from utils.logger import setup_logging


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="手势识别系统（YOLOv5 + ResNet18 + ONNX）")
    ap.add_argument("--config", default=None, help="配置文件路径")
    ap.add_argument("--source", choices=["camera", "video", "folder"],
                    default=None, help="启动时的视频源类型")
    ap.add_argument("--video", default=None, help="视频文件路径（--source video 时使用）")
    ap.add_argument("--folder", default=None, help="图片文件夹路径（--source folder 时使用）")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parent

    cfg = load_config(args.config)
    if args.source:
        cfg.video.source_type = args.source
    if args.video:
        cfg.video.video_path = args.video
    if args.folder:
        cfg.video.folder_path = args.folder

    # 摄像头是连续视频流，打开单手势时序投票抑制抖动；图片文件夹/视频逐帧不投票
    if cfg.video.source_type == "camera" and cfg.pipeline.smooth_window <= 1:
        cfg.pipeline.smooth_window = 5

    setup_logging(cfg.logging, root, console=True)

    # 高分屏适配（须在创建 QApplication 之前设置）
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName("GestureSystem")
    window = MainWindow(cfg)
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())

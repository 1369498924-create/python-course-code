# -*- coding: utf-8 -*-
"""
自动截图脚本：启动界面 → 自动开始识别 → 等待若干秒 → 抓取窗口图像保存 PNG → 退出。

用于《智能系统设计与开发》期末报告里「系统运行截图」一节的素材采集，
三种输入源（folder / video / camera）都走同一套流程，只是参数不同。

用法：
    python train/capture_ui.py --source folder --out runs/screenshots/folder.png
    python train/capture_ui.py --source video  --video demo_videos/demo_gesture.mp4 --out runs/screenshots/video.png
    python train/capture_ui.py --source camera --out runs/screenshots/camera.png --delay 10
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import Qt, QTimer          # noqa: E402
from PyQt5.QtWidgets import QApplication    # noqa: E402

from config.settings import load_config     # noqa: E402
from ui.main_window import MainWindow       # noqa: E402
from utils.logger import setup_logging      # noqa: E402


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="自动截取手势识别系统界面截图")
    ap.add_argument("--source", choices=["camera", "video", "folder"], default="folder")
    ap.add_argument("--folder", default=None, help="图片文件夹（--source folder）")
    ap.add_argument("--video", default=None, help="视频文件（--source video）")
    ap.add_argument("--out", required=True, help="输出 PNG 路径")
    ap.add_argument("--delay", type=float, default=6.0, help="开始识别后等待多少秒再截图")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    cfg = load_config()
    cfg.video.source_type = args.source
    if args.folder:
        cfg.video.folder_path = args.folder
    if args.video:
        cfg.video.video_path = args.video

    setup_logging(cfg.logging, ROOT, console=True)

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)

    win = MainWindow(cfg)
    win.show()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    def grab_and_quit() -> None:
        pix = win.grab()                       # 直接把窗口渲染成图像，不依赖外部截屏
        pix.save(str(out), "PNG")
        print(f"[capture] 截图已保存：{out}（{pix.width()}x{pix.height()}）")
        QTimer.singleShot(300, app.quit)

    QTimer.singleShot(200, win.start_recognition)       # 界面出来就自动点「开始识别」
    QTimer.singleShot(int(args.delay * 1000), grab_and_quit)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""
火灾报警演示系统 - 程序入口

该文件是火灾报警系统的启动入口，负责创建PyQt5应用程序实例并显示主窗口。

系统功能概述：
1. 视频源管理：支持RTSP网络摄像头、本地摄像头、本地视频文件
2. 检测参数配置：置信度阈值、IoU阈值、跳帧数
3. 实时检测显示：视频画面实时显示，检测框叠加，类别标签与置信度显示
4. 报警管理：火灾/烟雾报警触发、报警时间记录、报警事件列表
5. 日志与统计：FPS显示、报警统计、运行时间

使用方法：
    python main.py

依赖环境：
    - Python 3.x
    - PyQt5
    - OpenCV (cv2)
    - onnxruntime
    - NumPy
"""

import sys
import os

# 确保工作目录为脚本所在目录，使相对路径（如models/）正确生效
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import Qt

# 高DPI支持，使界面在高分辨率屏幕上清晰显示
QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)


def main():
    """
    程序主函数。

    创建QApplication实例，初始化并显示主窗口，进入Qt事件循环。

    Returns:
        int: 应用程序退出码。
    """
    # 创建Qt应用程序实例
    app = QApplication(sys.argv)

    # 设置应用程序信息
    app.setApplicationName("火灾报警演示系统")
    app.setOrganizationName("FireAlarmSys")

    # 设置全局字体（确保中文显示正常）
    from PyQt5.QtGui import QFont
    font = QFont("Microsoft YaHei", 9)
    app.setFont(font)

    # 创建并显示主窗口
    from main_window import MainWindow
    window = MainWindow()
    window.show()
    # 置顶并抢焦点，避免窗口被 PyCharm 等编辑器挡在后面
    window.raise_()
    window.activateWindow()

    # 进入Qt事件循环
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())

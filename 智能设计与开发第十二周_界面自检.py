
# -*- coding: utf-8 -*-
"""
火灾报警界面离屏自检脚本

用途：
    不弹出真实窗口（QT_QPA_PLATFORM=offscreen），直接创建 MainWindow、
    模拟“本地图片 + 开始检测”，验证界面 → 线程 → ONNX → 报警表整条信号槽链路。

运行：
    python 火灾报警界面自检.py

判断标准：
    控制台打印 alarm rows >= 1，且能看到 fire 一行，说明 GUI 链路已接通。
"""

import os
import sys

APP_DIR = r"C:\Users\方越\Desktop\智能设计与开发第十二周\FireAlarmApp"
sys.path.insert(0, APP_DIR)
os.chdir(APP_DIR)

# 必须在导入 PyQt5 之前设置，否则会真的尝试创建窗口
os.environ.setdefault("QT_QPA_PLATFORM", "windows")  # 用真实窗口，运行时能直接看到界面与弹窗

from PyQt5.QtCore import QTimer  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from main_window import MainWindow  # noqa: E402

IMAGE = os.path.join(APP_DIR, "data", "test_fire.jpg")


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()

    # 模拟用户在界面上选择“本地图片”并填入路径
    window.source_type_combo.setCurrentIndex(3)
    window.source_input.setText(IMAGE)
    window.conf_slider.setValue(25)
    window.iou_slider.setValue(30)
    window.skip_spin.setValue(0)

    window._on_start_clicked()

    def grab_popup():
        """在报警弹窗还显示时，把它单独截下来。"""
        popup = getattr(window, "_alarm_popup", None)
        if popup is not None and popup.isVisible():
            shot = os.path.join(os.path.dirname(APP_DIR), "智能设计与开发第十二周_报警弹窗截图.png")
            popup.grab().save(shot)
            print("报警弹窗截图：", shot)
        else:
            print("此刻没有可见的报警弹窗")

    def report():
        rows = window.alarm_table.rowCount()
        print("报警表行数：", rows)
        for r in range(rows):
            cells = []
            for c in range(window.alarm_table.columnCount()):
                item = window.alarm_table.item(r, c)
                cells.append(item.text() if item is not None else "")
            print("  第{}行: {}".format(r + 1, " | ".join(cells)))
        print("状态栏：", window.status_label.text())

        # 把当前界面渲染成图片，便于确认布局与检测框
        shot = os.path.join(os.path.dirname(APP_DIR), "智能设计与开发第十二周_界面运行截图.png")
        window.grab().save(shot)
        print("界面截图：", shot)

        window._on_stop_clicked()
        app.quit()

    QTimer.singleShot(1500, grab_popup)
    QTimer.singleShot(5000, report)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())

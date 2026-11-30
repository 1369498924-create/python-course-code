# -*- coding: utf-8 -*-
"""视频模式离屏自检：验证 FPS、检测框、报警表在本地视频输入下是否正常。"""

import os
import sys

APP_DIR = r"D:\IntelligentDesignWeek12\FireAlarmApp"
sys.path.insert(0, APP_DIR)
os.chdir(APP_DIR)
os.environ.setdefault("QT_QPA_PLATFORM", "windows")  # offscreen 插件渲染视频帧会崩，用真实窗口

from PyQt5.QtCore import QTimer  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from main_window import MainWindow  # noqa: E402

VIDEO = os.path.join(APP_DIR, "data", "test_fire.mp4")


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()

    window.source_type_combo.setCurrentIndex(2)  # 本地视频文件
    window.source_input.setText(VIDEO)
    window.conf_slider.setValue(25)
    window.iou_slider.setValue(30)
    window.skip_spin.setValue(0)
    state = {"fps": None}
    window._on_start_clicked()
    if window.worker is not None:
        window.worker.fps_updated.connect(lambda v: state.__setitem__("fps", v))

    def snap():
        """播放过程中截图，保留检测框与 FPS。"""
        shot = r"D:\IntelligentDesignWeek12\智能设计与开发第十二周_视频模式运行截图.png"
        window.grab().save(shot)
        print("播放中截图：", shot)

    def report():
        print("视频：", VIDEO)
        print("报警表行数：", window.alarm_table.rowCount())
        for r in range(window.alarm_table.rowCount()):
            cells = [window.alarm_table.item(r, c).text() if window.alarm_table.item(r, c) else ""
                     for c in range(window.alarm_table.columnCount())]
            print("  第{}行: {}".format(r + 1, " | ".join(cells)))
        print("最近FPS：%.1f" % float(state["fps"]))
        print("状态栏：", window.status_label.text())
        window._on_stop_clicked()
        app.quit()

    QTimer.singleShot(1200, snap)
    QTimer.singleShot(6000, report)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())


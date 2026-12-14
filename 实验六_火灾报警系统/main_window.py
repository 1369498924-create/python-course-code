# -*- coding: utf-8 -*-
"""
主窗口模块

该模块实现火灾报警系统的主界面，包含以下功能区域：
- 控制面板：视频源配置、检测参数调节、开始/停止检测按钮
- 视频预览区域：实时显示视频流，叠加检测框和标签
- 报警信息区域：以表格形式展示报警时间、类型、置信度
- 系统状态栏：显示FPS、检测状态、运行时间

界面与检测线程通过信号槽机制通信，实现界面响应与检测计算的分离。
"""

import os
import csv
import time
import datetime

import cv2
import numpy as np

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QSplitter,
    QLabel, QPushButton, QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox,
    QSlider, QTableWidget, QTableWidgetItem, QHeaderView,
    QFileDialog, QMessageBox, QGroupBox, QGridLayout, QStatusBar,
    QSizePolicy
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QPixmap, QImage, QColor, QFont

from config_manager import ConfigManager
from detection_worker import DetectionWorker


# 检测框颜色配置（BGR格式），按类别名称分配
DETECTION_COLORS = {
    "fire": (0, 0, 255),       # 红色
    "fireFighter": (0, 69, 255),  # 橙红色
    "smoke": (0, 255, 255),    # 黄色
}
# 默认颜色（绿色）
DEFAULT_COLOR = (0, 255, 0)


class VideoDisplayLabel(QLabel):
    """
    视频显示标签控件

    自定义QLabel，用于显示视频帧。自动保持宽高比缩放图像。
    """

    def __init__(self, parent=None):
        """
        初始化视频显示标签。

        Args:
            parent (QWidget, optional): 父控件。
        """
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background-color: #1a1a1a; border: 1px solid #333;")
        self.setText("视频未开始\n请配置视频源后点击\"开始检测\"")
        self.setFont(QFont("Microsoft YaHei", 14))
        self.setStyleSheet(
            "background-color: #1a1a1a; border: 1px solid #333; "
            "color: #888;"
        )
        self._current_pixmap = None

    def update_frame(self, frame):
        """
        更新显示的视频帧。

        将OpenCV BGR图像转换为QPixmap并显示，自动保持宽高比缩放。

        Args:
            frame (np.ndarray): OpenCV格式的视频帧（BGR）。
        """
        # BGR -> RGB
        rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        h, w, c = rgb.shape
        # 先把像素拷成独立字节串，再交给 QImage 拷贝一份，
        # 避免 numpy 缓冲区被回收后 Qt 仍在读取导致崩溃
        data = rgb.tobytes()
        qimg = QImage(data, w, h, w * c, QImage.Format_RGB888).copy()
        self._current_pixmap = QPixmap.fromImage(qimg).scaled(
            self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.setPixmap(self._current_pixmap)

    def clear_display(self):
        """清除显示内容，恢复初始状态。"""
        self._current_pixmap = None
        self.setText("视频未开始\n请配置视频源后点击\"开始检测\"")
        self.setPixmap(QPixmap())


class MainWindow(QMainWindow):
    """
    火灾报警系统主窗口类

    整合控制面板、视频预览、报警列表和状态栏，
    通过信号槽与检测工作线程通信。

    Attributes:
        config_manager (ConfigManager): 配置管理器实例。
        worker (DetectionWorker): 检测工作线程实例。
        start_time (float): 检测开始时间戳（用于计算运行时间）。
        alarm_count (int): 报警总数。
        alarm_flash_timer (QTimer): 报警闪烁定时器。
        is_alarm_flashing (bool): 是否正在闪烁报警。
    """

    def __init__(self):
        """
        初始化主窗口。

        创建配置管理器，构建UI界面，连接信号槽。
        """
        super().__init__()
        self.config_manager = ConfigManager()
        self.worker = None
        self.start_time = None
        self.alarm_count = 0

        # 报警闪烁效果
        self.alarm_flash_timer = QTimer()
        self.alarm_flash_timer.timeout.connect(self._toggle_flash)
        self.is_alarm_flashing = False
        self._flash_count = 0

        # 报警弹窗引用（同一时间只保留一个弹窗）
        self._alarm_popup = None

        # 运行时间定时器
        self.runtime_timer = QTimer()
        self.runtime_timer.timeout.connect(self._update_runtime)

        self._init_ui()
        self._load_config_to_ui()

    def _init_ui(self):
        """
        构建主窗口UI界面。

        布局结构：
        +----------------------------------------------------------+
        |  控制面板  |        视频预览区域        |   报警信息      |
        +----------------------------------------------------------+
        |                    系统状态栏                             |
        +----------------------------------------------------------+
        """
        self.setWindowTitle("火灾报警演示系统")
        self.resize(1400, 800)
        self.setMinimumSize(1000, 600)

        # 中央控件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(5, 5, 5, 5)

        # 使用QSplitter实现可调整大小的三栏布局
        splitter = QSplitter(Qt.Horizontal)

        # === 左栏：控制面板 ===
        control_panel = self._create_control_panel()
        splitter.addWidget(control_panel)

        # === 中栏：视频预览 ===
        video_panel = self._create_video_panel()
        splitter.addWidget(video_panel)

        # === 右栏：报警信息 ===
        alarm_panel = self._create_alarm_panel()
        splitter.addWidget(alarm_panel)

        # 设置各栏的初始比例（控制面板:视频:报警 = 2:5:3）
        splitter.setSizes([280, 700, 420])
        splitter.setStretchFactor(0, 0)  # 控制面板不自动拉伸
        splitter.setStretchFactor(1, 1)  # 视频区域自动拉伸
        splitter.setStretchFactor(2, 0)  # 报警面板不自动拉伸

        main_layout.addWidget(splitter)

        # 状态栏
        self._create_status_bar()

    def _create_control_panel(self):
        """
        创建控制面板区域。

        包含：视频源选择、检测参数配置、开始/停止按钮。

        Returns:
            QWidget: 控制面板控件。
        """
        panel = QWidget()
        panel.setMaximumWidth(320)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)

        # ====== 输入源配置 ======
        source_group = QGroupBox("输入源配置")
        source_layout = QGridLayout(source_group)

        # 输入源类型选择
        source_layout.addWidget(QLabel("输入源类型:"), 0, 0)
        self.source_type_combo = QComboBox()
        self.source_type_combo.addItems(["RTSP网络摄像头", "本地摄像头", "本地视频文件", "本地图片"])
        self.source_type_combo.currentIndexChanged.connect(self._on_source_type_changed)
        source_layout.addWidget(self.source_type_combo, 0, 1)

        # 输入源地址输入
        source_layout.addWidget(QLabel("输入源地址:"), 1, 0)
        self.source_input = QLineEdit()
        self.source_input.setPlaceholderText("rtsp://...")
        source_layout.addWidget(self.source_input, 1, 1)

        # 本地视频/图片文件浏览按钮
        self.browse_btn = QPushButton("浏览...")
        self.browse_btn.clicked.connect(self._browse_video_file)
        self.browse_btn.setVisible(False)
        source_layout.addWidget(self.browse_btn, 2, 1)

        layout.addWidget(source_group)

        # ====== 检测参数配置 ======
        param_group = QGroupBox("检测参数配置")
        param_layout = QGridLayout(param_group)

        # 置信度阈值
        param_layout.addWidget(QLabel("置信度阈值:"), 0, 0)
        self.conf_slider = QSlider(Qt.Horizontal)
        self.conf_slider.setRange(1, 100)
        self.conf_slider.setValue(50)
        self.conf_slider.valueChanged.connect(self._on_conf_changed)
        param_layout.addWidget(self.conf_slider, 0, 1)
        self.conf_label = QLabel("0.50")
        self.conf_label.setMinimumWidth(40)
        param_layout.addWidget(self.conf_label, 0, 2)

        # IoU阈值
        param_layout.addWidget(QLabel("IoU阈值:"), 1, 0)
        self.iou_slider = QSlider(Qt.Horizontal)
        self.iou_slider.setRange(1, 100)
        self.iou_slider.setValue(30)
        self.iou_slider.valueChanged.connect(self._on_iou_changed)
        param_layout.addWidget(self.iou_slider, 1, 1)
        self.iou_label = QLabel("0.30")
        self.iou_label.setMinimumWidth(40)
        param_layout.addWidget(self.iou_label, 1, 2)

        # 跳帧数
        param_layout.addWidget(QLabel("跳帧数:"), 2, 0)
        self.skip_spin = QSpinBox()
        self.skip_spin.setRange(0, 30)
        self.skip_spin.setValue(2)
        param_layout.addWidget(self.skip_spin, 2, 1)

        layout.addWidget(param_group)

        # ====== 控制按钮 ======
        btn_group = QGroupBox("检测控制")
        btn_layout = QVBoxLayout(btn_group)

        self.start_btn = QPushButton("▶ 开始检测")
        self.start_btn.setMinimumHeight(40)
        self.start_btn.setStyleSheet(
            "QPushButton { background-color: #4CAF50; color: white; "
            "font-size: 14px; font-weight: bold; border-radius: 5px; }"
            "QPushButton:hover { background-color: #45a049; }"
            "QPushButton:disabled { background-color: #cccccc; }"
        )
        self.start_btn.clicked.connect(self._on_start_clicked)
        btn_layout.addWidget(self.start_btn)

        self.stop_btn = QPushButton("■ 停止检测")
        self.stop_btn.setMinimumHeight(40)
        self.stop_btn.setEnabled(False)
        self.stop_btn.setStyleSheet(
            "QPushButton { background-color: #f44336; color: white; "
            "font-size: 14px; font-weight: bold; border-radius: 5px; }"
            "QPushButton:hover { background-color: #d32f2f; }"
            "QPushButton:disabled { background-color: #cccccc; }"
        )
        self.stop_btn.clicked.connect(self._on_stop_clicked)
        btn_layout.addWidget(self.stop_btn)

        self.save_config_btn = QPushButton("💾 保存配置")
        self.save_config_btn.clicked.connect(self._save_config)
        btn_layout.addWidget(self.save_config_btn)

        layout.addWidget(btn_group)

        # 弹性空间，将控件推到顶部
        layout.addStretch()

        return panel

    def _create_video_panel(self):
        """
        创建视频预览面板。

        Returns:
            QWidget: 视频预览控件。
        """
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)

        self.video_label = VideoDisplayLabel()
        layout.addWidget(self.video_label)

        return panel

    def _create_alarm_panel(self):
        """
        创建报警信息面板。

        包含报警事件表格和导出/清空按钮。

        Returns:
            QWidget: 报警信息控件。
        """
        panel = QWidget()
        panel.setMaximumWidth(450)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)

        # 标题
        title_label = QLabel("报警事件记录")
        title_label.setFont(QFont("Microsoft YaHei", 12, QFont.Bold))
        layout.addWidget(title_label)

        # 报警计数
        self.alarm_count_label = QLabel("报警次数: 0")
        layout.addWidget(self.alarm_count_label)

        # 报警表格
        self.alarm_table = QTableWidget(0, 4)
        self.alarm_table.setHorizontalHeaderLabels(["序号", "报警时间", "报警类型", "置信度"])
        self.alarm_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.alarm_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.alarm_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.alarm_table.setAlternatingRowColors(True)
        layout.addWidget(self.alarm_table)

        # 按钮区域
        btn_layout = QHBoxLayout()
        self.export_btn = QPushButton("导出记录")
        self.export_btn.clicked.connect(self._export_alarms)
        btn_layout.addWidget(self.export_btn)

        self.clear_btn = QPushButton("清空记录")
        self.clear_btn.clicked.connect(self._clear_alarms)
        btn_layout.addWidget(self.clear_btn)

        layout.addLayout(btn_layout)

        return panel

    def _create_status_bar(self):
        """
        创建系统状态栏。

        显示FPS、检测状态、运行时间。
        """
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self.fps_label = QLabel("FPS: --")
        self.status_label = QLabel("状态: 待机")
        self.runtime_label = QLabel("运行时间: 00:00:00")

        self.status_bar.addWidget(self.fps_label)
        self.status_bar.addWidget(self.status_label)
        self.status_bar.addPermanentWidget(self.runtime_label)

    def _load_config_to_ui(self):
        """将配置管理器中的配置加载到UI控件。"""
        # 视频源
        source = self.config_manager.get("video_source", "")
        self.source_input.setText(source)
        if isinstance(source, str):
            if source.lower().startswith("rtsp"):
                self.source_type_combo.setCurrentIndex(0)
            elif source.isdigit():
                self.source_type_combo.setCurrentIndex(1)
            elif os.path.splitext(source)[1].lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
                self.source_type_combo.setCurrentIndex(3)
            else:
                self.source_type_combo.setCurrentIndex(2)

        # 检测参数
        conf = self.config_manager.get("conf_thres", 0.5)
        self.conf_slider.setValue(int(conf * 100))
        self.conf_label.setText(f"{conf:.2f}")

        iou = self.config_manager.get("iou_thres", 0.3)
        self.iou_slider.setValue(int(iou * 100))
        self.iou_label.setText(f"{iou:.2f}")

        skip = self.config_manager.get("skip_frames", 2)
        self.skip_spin.setValue(skip)

    def _on_source_type_changed(self, index):
        """
        输入源类型切换事件处理。

        Args:
            index (int): 当前选择的索引（0=RTSP, 1=摄像头, 2=视频文件, 3=图片）。
        """
        if index == 1:
            # 本地摄像头
            self.source_input.setPlaceholderText("摄像头ID（如 0）")
            self.browse_btn.setVisible(False)
        elif index == 2:
            # 本地视频文件
            self.source_input.setPlaceholderText("视频文件路径")
            self.browse_btn.setVisible(True)
        elif index == 3:
            # 本地图片
            self.source_input.setPlaceholderText("图片文件路径（jpg/png/bmp）")
            self.browse_btn.setVisible(True)
        else:
            # RTSP
            self.source_input.setPlaceholderText("rtsp://username:password@ip:554/...")
            self.browse_btn.setVisible(False)

    def _browse_video_file(self):
        """
        打开文件选择对话框：视频模式下选视频，图片模式下选图片。
        """
        if self.source_type_combo.currentIndex() == 3:
            title = "选择图片"
            filters = "图片文件 (*.jpg *.jpeg *.png *.bmp *.webp);;所有文件 (*.*)"
        else:
            title = "选择视频文件"
            filters = "视频文件 (*.mp4 *.avi *.mkv *.mov *.flv);;所有文件 (*.*)"

        file_path, _ = QFileDialog.getOpenFileName(self, title, "", filters)
        if file_path:
            self.source_input.setText(file_path)

    def _on_conf_changed(self, value):
        """
        置信度滑块值变化事件处理。

        Args:
            value (int): 滑块值（1-100，对应0.01-1.00）。
        """
        conf = value / 100.0
        self.conf_label.setText(f"{conf:.2f}")
        self.config_manager.set("conf_thres", conf)
        # 运行时更新检测器参数
        if self.worker is not None and self.worker.isRunning():
            self.worker.update_params(conf_thres=conf)

    def _on_iou_changed(self, value):
        """
        IoU滑块值变化事件处理。

        Args:
            value (int): 滑块值（1-100，对应0.01-1.00）。
        """
        iou = value / 100.0
        self.iou_label.setText(f"{iou:.2f}")
        self.config_manager.set("iou_thres", iou)
        # 运行时更新检测器参数
        if self.worker is not None and self.worker.isRunning():
            self.worker.update_params(iou_thres=iou)

    def _on_start_clicked(self):
        """
        开始检测按钮点击事件处理。

        从UI读取配置，保存到配置管理器，创建并启动检测工作线程。
        """
        # 从UI读取配置
        source = self.source_input.text().strip()
        if not source:
            QMessageBox.warning(self, "警告", "请输入输入源地址")
            return

        # 本地图片：先确认文件存在，扩展名是图片
        if self.source_type_combo.currentIndex() == 3:
            if not os.path.isfile(source):
                QMessageBox.warning(self, "警告", "图片文件不存在：" + source)
                return
            if os.path.splitext(source)[1].lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
                QMessageBox.warning(self, "警告", "请选择 jpg/png/bmp 图片文件")
                return

        # 本地摄像头：转换为整数
        if self.source_type_combo.currentIndex() == 1 and source.isdigit():
            source = source  # 保持字符串形式，DetectionWorker中会转换

        self.config_manager.set("video_source", source)
        self.config_manager.set("conf_thres", self.conf_slider.value() / 100.0)
        self.config_manager.set("iou_thres", self.iou_slider.value() / 100.0)
        self.config_manager.set("skip_frames", self.skip_spin.value())

        # 创建并启动工作线程
        self.worker = DetectionWorker(self.config_manager)

        # 连接信号
        self.worker.frame_ready.connect(self._on_frame_ready)
        self.worker.alarm_triggered.connect(self._on_alarm_triggered)
        self.worker.fps_updated.connect(self._on_fps_updated)
        self.worker.error_occurred.connect(self._on_error)
        self.worker.detection_finished.connect(self._on_detection_finished)

        # 启动线程
        self.worker.start()

        # 更新UI状态
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.source_input.setEnabled(False)
        self.source_type_combo.setEnabled(False)
        self.browse_btn.setEnabled(False)

        if self.source_type_combo.currentIndex() == 3:
            self.status_label.setText("状态: 图片检测")
        else:
            self.status_label.setText("状态: 检测中")
        self.status_label.setStyleSheet("color: green; font-weight: bold;")

        # 记录开始时间
        self.start_time = time.time()
        self.runtime_timer.start(1000)  # 每秒更新运行时间

    def _on_stop_clicked(self):
        """停止检测按钮点击事件处理。"""
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop()

        self._reset_ui_state()
        self.status_label.setText("状态: 已停止")
        self.status_label.setStyleSheet("color: red; font-weight: bold;")
        self.runtime_timer.stop()
        self.fps_label.setText("FPS: --")

        # 停止报警闪烁
        self.alarm_flash_timer.stop()
        self.is_alarm_flashing = False
        self.video_label.setStyleSheet(
            "background-color: #1a1a1a; border: 1px solid #333; color: #888;"
        )

    def _reset_ui_state(self):
        """重置UI控件状态为可用。"""
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.source_input.setEnabled(True)
        self.source_type_combo.setEnabled(True)
        self.browse_btn.setEnabled(True)

    def _on_frame_ready(self, frame, detections):
        """
        接收视频帧并显示（含检测框叠加）。

        信号槽回调，由DetectionWorker.frame_ready信号触发。

        Args:
            frame (np.ndarray): 视频帧（BGR格式）。
            detections (list[dict]): 检测结果列表，每个元素包含box、score、
                                     class_id、class_name字段。
        """
        # 在帧上绘制检测框
        display_frame = self._draw_detections(frame, detections)

        # 显示帧
        self.video_label.update_frame(display_frame)

    def _draw_detections(self, frame, detections):
        """
        在视频帧上绘制检测框和标签。

        Args:
            frame (np.ndarray): 原始视频帧（BGR格式）。
            detections (list[dict]): 检测结果列表。

        Returns:
            np.ndarray: 绘制了检测框的帧。
        """
        result = frame.copy()

        for det in detections:
            x1, y1, x2, y2 = det['box']
            score = det['score']
            class_name = det['class_name']

            # 获取颜色
            color = DETECTION_COLORS.get(class_name, DEFAULT_COLOR)

            # 绘制边界框
            cv2.rectangle(result, (x1, y1), (x2, y2), color, 2)

            # 绘制标签背景
            label = f"{class_name} {score:.2f}"
            (label_w, label_h), baseline = cv2.getTextSize(
                label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2
            )
            cv2.rectangle(
                result,
                (x1, y1 - label_h - baseline - 5),
                (x1 + label_w, y1),
                color, -1
            )

            # 绘制标签文字
            cv2.putText(
                result, label, (x1, y1 - baseline - 2),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2
            )

        return result

    def _on_alarm_triggered(self, time_str, alarm_type, confidence):
        """
        报警事件处理：添加到报警表格并触发报警效果。

        信号槽回调，由DetectionWorker.alarm_triggered信号触发。

        Args:
            time_str (str): 报警时间字符串。
            alarm_type (str): 报警类型（类别名称）。
            confidence (float): 检测置信度。
        """
        self.alarm_count += 1

        # 添加到表格
        row = self.alarm_table.rowCount()
        self.alarm_table.insertRow(row)
        self.alarm_table.setItem(row, 0, QTableWidgetItem(str(self.alarm_count)))
        self.alarm_table.setItem(row, 1, QTableWidgetItem(time_str))
        self.alarm_table.setItem(row, 2, QTableWidgetItem(alarm_type))
        conf_item = QTableWidgetItem(f"{confidence:.4f}")
        self.alarm_table.setItem(row, 3, conf_item)

        # 高亮报警行
        for col in range(4):
            self.alarm_table.item(row, col).setBackground(QColor(255, 200, 200))

        # 更新报警计数
        self.alarm_count_label.setText(f"报警次数: {self.alarm_count}")

        # 自动滚动到最新行
        self.alarm_table.scrollToBottom()

        # 触发报警闪烁效果
        self._start_alarm_flash()

        # 弹出报警提示窗（非模态，不阻塞检测线程）
        self._show_alarm_popup(time_str, alarm_type, confidence)

        # 播放报警声音
        self._play_alarm_sound()

    def _show_alarm_popup(self, time_str, alarm_type, confidence):
        """
        弹出报警提示窗，3 秒后自动关闭。

        使用非模态 QMessageBox，避免阻塞界面线程与检测线程；
        同一时间只保留一个弹窗，重复报警会先关闭旧弹窗。

        Args:
            time_str (str): 报警时间字符串。
            alarm_type (str): 报警类型（fire / smoke）。
            confidence (float): 检测置信度。

        Returns:
            None
        """
        # 关闭上一次仍显示的弹窗，避免叠成一堆
        if self._alarm_popup is not None:
            try:
                self._alarm_popup.close()
            except Exception:
                pass
            self._alarm_popup = None

        cn_name = "火焰" if str(alarm_type).lower() == "fire" else "烟雾"
        box = QMessageBox(self)
        box.setWindowTitle("火灾报警")
        box.setIcon(QMessageBox.Warning)
        box.setText("检测到{}！".format(cn_name))
        box.setInformativeText(
            "时间：{}\n类别：{}\n置信度：{:.2f}".format(time_str, alarm_type, confidence)
        )
        box.setStandardButtons(QMessageBox.Ok)
        box.setWindowModality(Qt.NonModal)
        box.show()
        self._alarm_popup = box

        # 3 秒后自动关闭，避免演示时挡住画面
        QTimer.singleShot(3000, box.close)

    def _start_alarm_flash(self):
        """启动报警闪烁效果（视频边框红色闪烁3次）。"""
        self._flash_count = 0
        self.is_alarm_flashing = True
        self.alarm_flash_timer.start(300)  # 每300ms切换一次

    def _toggle_flash(self):
        """切换报警闪烁状态。"""
        if self.is_alarm_flashing:
            if self._flash_count % 2 == 0:
                self.video_label.setStyleSheet(
                    "background-color: #330000; border: 3px solid #ff0000; color: #ff0000;"
                )
            else:
                self.video_label.setStyleSheet(
                    "background-color: #1a1a1a; border: 1px solid #333; color: #888;"
                )
            self._flash_count += 1
            if self._flash_count >= 6:  # 闪烁3次（6次切换）
                self.alarm_flash_timer.stop()
                self.is_alarm_flashing = False
                self.video_label.setStyleSheet(
                    "background-color: #1a1a1a; border: 1px solid #333; color: #888;"
                )

    def _play_alarm_sound(self):
        """
        播放报警声音。

        使用Windows系统的Beep函数播放报警音。非Windows系统静默跳过。
        """
        try:
            import winsound
            # 播放两声短促的报警音
            winsound.Beep(1000, 300)
            winsound.Beep(1500, 200)
        except ImportError:
            # 非Windows系统，跳过声音播放
            pass
        except Exception:
            # 声音播放失败不影响系统运行
            pass

    def _on_fps_updated(self, fps):
        """
        更新FPS显示。

        信号槽回调，由DetectionWorker.fps_updated信号触发。

        Args:
            fps (float): 当前帧率。
        """
        self.fps_label.setText(f"FPS: {fps:.1f}")

    def _update_runtime(self):
        """更新运行时间显示。"""
        if self.start_time is not None:
            elapsed = int(time.time() - self.start_time)
            hours = elapsed // 3600
            minutes = (elapsed % 3600) // 60
            seconds = elapsed % 60
            self.runtime_label.setText(
                f"运行时间: {hours:02d}:{minutes:02d}:{seconds:02d}"
            )

    def _on_error(self, error_msg):
        """
        错误处理。

        信号槽回调，由DetectionWorker.error_occurred信号触发。

        Args:
            error_msg (str): 错误信息。
        """
        QMessageBox.critical(self, "错误", error_msg)
        self._on_stop_clicked()

    def _on_detection_finished(self):
        """检测线程结束事件处理。"""
        if self.start_btn.isEnabled():
            return  # 已经处理过停止
        self._reset_ui_state()
        self.status_label.setText("状态: 已结束")
        self.status_label.setStyleSheet("color: gray; font-weight: bold;")
        self.runtime_timer.stop()
        self.video_label.clear_display()

    def _save_config(self):
        """保存当前UI配置到配置文件。"""
        source = self.source_input.text().strip()
        if source:
            self.config_manager.set("video_source", source)
        self.config_manager.set("conf_thres", self.conf_slider.value() / 100.0)
        self.config_manager.set("iou_thres", self.iou_slider.value() / 100.0)
        self.config_manager.set("skip_frames", self.skip_spin.value())
        self.config_manager.save()
        QMessageBox.information(self, "提示", "配置已保存")

    def _export_alarms(self):
        """
        导出报警记录到CSV文件。

        打开文件保存对话框，将报警表格中的数据导出为CSV格式。
        """
        if self.alarm_table.rowCount() == 0:
            QMessageBox.information(self, "提示", "暂无报警记录可导出")
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出报警记录",
            f"报警记录_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            "CSV文件 (*.csv)"
        )

        if file_path:
            try:
                with open(file_path, 'w', newline='', encoding='utf-8-sig') as f:
                    writer = csv.writer(f)
                    # 写入表头
                    writer.writerow(["序号", "报警时间", "报警类型", "置信度"])
                    # 写入数据
                    for row in range(self.alarm_table.rowCount()):
                        row_data = []
                        for col in range(4):
                            item = self.alarm_table.item(row, col)
                            row_data.append(item.text() if item else "")
                        writer.writerow(row_data)

                QMessageBox.information(self, "提示", f"报警记录已导出至:\n{file_path}")
            except IOError as e:
                QMessageBox.critical(self, "错误", f"导出失败: {e}")

    def _clear_alarms(self):
        """清空报警记录表格。"""
        reply = QMessageBox.question(
            self, "确认", "确定要清空所有报警记录吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.alarm_table.setRowCount(0)
            self.alarm_count = 0
            self.alarm_count_label.setText("报警次数: 0")

    def closeEvent(self, event):
        """
        窗口关闭事件处理。

        在窗口关闭前停止检测线程，确保资源正确释放。

        Args:
            event (QCloseEvent): 关闭事件对象。
        """
        if self.worker is not None and self.worker.isRunning():
            reply = QMessageBox.question(
                self, "确认", "检测正在进行中，确定要退出吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            if reply == QMessageBox.No:
                event.ignore()
                return
            self.worker.stop()

        # 保存配置
        self._save_config_silent()
        event.accept()

    def _save_config_silent(self):
        """静默保存配置（不弹窗）。"""
        source = self.source_input.text().strip()
        if source:
            self.config_manager.set("video_source", source)
        self.config_manager.set("conf_thres", self.conf_slider.value() / 100.0)
        self.config_manager.set("iou_thres", self.iou_slider.value() / 100.0)
        self.config_manager.set("skip_frames", self.skip_spin.value())
        self.config_manager.save()

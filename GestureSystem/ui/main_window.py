# -*- coding: utf-8 -*-
"""
主界面：左右布局的手势识别演示系统。

左侧：视频预览区（叠加检测框、识别结果、帧率）
右侧：上方为识别结果（多手势模式下显示两手数字的加法结果），
      中部为参数配置区（视频源、模型阈值、抽帧频率、日志级别等），
      下方为运行日志区（滚动查看，来源为日志模块的回调）。

交互：开始 / 暂停 / 停止 / 截图保存，所有耗时处理都在 InferenceWorker 子线程中执行。
"""

from __future__ import annotations

import copy
import logging
import time
from pathlib import Path

import numpy as np
from PyQt5.QtCore import Qt, pyqtSlot
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                             QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                             QMainWindow, QMessageBox, QPushButton, QSpinBox,
                             QSplitter, QTextEdit, QVBoxLayout, QWidget)

from config.settings import AppConfig, PROJECT_ROOT, save_config
from core.image_utils import imwrite_unicode
from ui.video_panel import VideoPanel
from ui.worker import InferenceWorker
from utils.logger import CallbackHandler, get_logger, set_level


class MainWindow(QMainWindow):
    """手势识别系统主窗口。"""

    def __init__(self, cfg: AppConfig):
        super().__init__()
        self.cfg = cfg
        self.log = get_logger("ui")
        self.worker: InferenceWorker | None = None
        self._paused = False

        self.setWindowTitle(cfg.ui.window_title)
        w, h = (int(v) for v in cfg.ui.window_size.lower().split("x"))
        self.resize(w, h)

        self._build_ui()
        self._attach_log_handler()
        self.log.info("系统启动，配置文件已加载；设备：%s",
                      "GPU" if self._has_cuda() else "CPU")

    # ------------------------------------------------------------------
    # 界面搭建
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(8)

        # ---------------- 左侧：视频预览 ----------------
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)

        toolbar = QHBoxLayout()
        self.btn_start = QPushButton("开始")
        self.btn_pause = QPushButton("暂停")
        self.btn_stop = QPushButton("停止")
        self.btn_snap = QPushButton("截图保存")
        for b in (self.btn_start, self.btn_pause, self.btn_stop, self.btn_snap):
            b.setMinimumHeight(34)
            b.setFont(QFont("Microsoft YaHei", 10))
            toolbar.addWidget(b)
        toolbar.addStretch(1)
        left_layout.addLayout(toolbar)

        self.video_panel = VideoPanel()
        left_layout.addWidget(self.video_panel, 1)

        self.status_label = QLabel("就绪")
        self.status_label.setFont(QFont("Microsoft YaHei", 9))
        self.status_label.setStyleSheet("color:#555;")
        left_layout.addWidget(self.status_label)

        self.btn_pause.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.btn_snap.setEnabled(False)

        # ---------------- 右侧：结果 + 配置 + 日志 ----------------
        right = QWidget()
        right.setMinimumWidth(380)
        right.setMaximumWidth(460)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        # 识别结果卡片
        result_box = QGroupBox("识别结果")
        rb = QVBoxLayout(result_box)
        self.result_big = QLabel("等待开始")
        self.result_big.setAlignment(Qt.AlignCenter)
        self.result_big.setFont(QFont("Microsoft YaHei", 22, QFont.Bold))
        self.result_big.setStyleSheet(
            "background:#f2f6ff; border:1px solid #cfd8ea; border-radius:6px;"
            "color:#1b3a8f; padding:14px;")
        self.result_detail = QLabel("—")
        self.result_detail.setAlignment(Qt.AlignCenter)
        self.result_detail.setStyleSheet("color:#666; font-size:12px;")
        rb.addWidget(self.result_big)
        rb.addWidget(self.result_detail)
        right_layout.addWidget(result_box)

        # 参数配置
        cfg_box = QGroupBox("参数配置")
        form = QFormLayout(cfg_box)
        form.setLabelAlignment(Qt.AlignRight)

        self.cmb_source = QComboBox()
        self.cmb_source.addItems(["摄像头", "本地视频", "图片文件夹"])
        self.cmb_source.setCurrentIndex(
            {"camera": 0, "video": 1, "folder": 2}[self.cfg.video.source_type])

        self.edt_video = QLineEdit(self.cfg.video.video_path)
        btn_video = QPushButton("…")
        btn_video.setMaximumWidth(32)
        btn_video.clicked.connect(self._pick_video)
        row_video = QHBoxLayout()
        row_video.addWidget(self.edt_video, 1)
        row_video.addWidget(btn_video)
        wrap_video = QWidget()
        wrap_video.setLayout(row_video)
        row_video.setContentsMargins(0, 0, 0, 0)

        self.edt_folder = QLineEdit(self.cfg.video.folder_path)
        btn_folder = QPushButton("…")
        btn_folder.setMaximumWidth(32)
        btn_folder.clicked.connect(self._pick_folder)
        row_folder = QHBoxLayout()
        row_folder.addWidget(self.edt_folder, 1)
        row_folder.addWidget(btn_folder)
        wrap_folder = QWidget()
        wrap_folder.setLayout(row_folder)
        row_folder.setContentsMargins(0, 0, 0, 0)

        self.spn_cam = QSpinBox()
        self.spn_cam.setRange(0, 10)
        self.spn_cam.setValue(self.cfg.video.camera_index)

        self.spn_skip = QSpinBox()
        self.spn_skip.setRange(1, 10)
        self.spn_skip.setValue(self.cfg.video.frame_skip)

        self.spn_conf = QDoubleSpinBox()
        self.spn_conf.setRange(0.05, 0.95)
        self.spn_conf.setSingleStep(0.05)
        self.spn_conf.setDecimals(2)
        self.spn_conf.setValue(self.cfg.detector.conf_thres)

        self.spn_iou = QDoubleSpinBox()
        self.spn_iou.setRange(0.10, 0.95)
        self.spn_iou.setSingleStep(0.05)
        self.spn_iou.setDecimals(2)
        self.spn_iou.setValue(self.cfg.detector.iou_thres)

        self.chk_multi = QCheckBox("两只手数字相加")
        self.chk_multi.setChecked(self.cfg.pipeline.multi_hand)

        self.cmb_level = QComboBox()
        self.cmb_level.addItems(["DEBUG", "INFO", "WARNING", "ERROR"])
        self.cmb_level.setCurrentText(self.cfg.logging.level)

        form.addRow("视频源", self.cmb_source)
        form.addRow("视频文件", wrap_video)
        form.addRow("图片文件夹", wrap_folder)
        form.addRow("摄像头序号", self.spn_cam)
        form.addRow("抽帧间隔", self.spn_skip)
        form.addRow("置信度阈值", self.spn_conf)
        form.addRow("NMS 阈值", self.spn_iou)
        form.addRow("多手势", self.chk_multi)
        form.addRow("日志级别", self.cmb_level)

        btn_apply = QPushButton("应用配置并重启识别")
        btn_apply.setMinimumHeight(32)
        form.addRow(btn_apply)
        right_layout.addWidget(cfg_box)

        # 日志区
        log_box = QGroupBox("运行日志")
        lb = QVBoxLayout(log_box)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("Consolas", 9))
        self.log_view.setStyleSheet("background:#fbfbfb;")
        lb.addWidget(self.log_view)
        right_layout.addWidget(log_box, 1)

        # 左右可拖动分割
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([880, 400])
        outer.addWidget(splitter)

        # 信号连接
        self.btn_start.clicked.connect(self.start_recognition)
        self.btn_pause.clicked.connect(self.toggle_pause)
        self.btn_stop.clicked.connect(self.stop_recognition)
        self.btn_snap.clicked.connect(self.save_snapshot)
        btn_apply.clicked.connect(self.apply_config)

    # ------------------------------------------------------------------
    def _attach_log_handler(self) -> None:
        """把日志模块的输出接到右侧日志区。"""
        handler = CallbackHandler(self._append_log)
        logging.getLogger("gesture").addHandler(handler)
        self._log_handler = handler

    def _append_log(self, text: str) -> None:
        self.log_view.append(text)
        # 限制日志行数，避免长时间运行后界面变卡
        if self.log_view.document().blockCount() > 600:
            cursor = self.log_view.textCursor()
            cursor.movePosition(cursor.Start)
            cursor.select(cursor.LineUnderCursor)
            cursor.removeSelectedText()
            cursor.deleteChar()

    @staticmethod
    def _has_cuda() -> bool:
        try:
            import onnxruntime as ort
            return "CUDAExecutionProvider" in ort.get_available_providers()
        except Exception:
            return False

    # ------------------------------------------------------------------
    # 交互：文件/文件夹选择
    # ------------------------------------------------------------------
    def _pick_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择视频文件", "", "视频文件 (*.mp4 *.avi *.mov *.mkv *.flv)")
        if path:
            self.edt_video.setText(path)

    def _pick_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择图片文件夹")
        if path:
            self.edt_folder.setText(path)

    # ------------------------------------------------------------------
    # 配置收集
    # ------------------------------------------------------------------
    def _collect_config(self) -> AppConfig:
        """把界面上的参数写回一份配置副本（不改动原始配置对象）。"""
        cfg = copy.deepcopy(self.cfg)
        cfg.video.source_type = ["camera", "video", "folder"][self.cmb_source.currentIndex()]
        cfg.video.video_path = self.edt_video.text().strip()
        cfg.video.folder_path = self.edt_folder.text().strip()
        cfg.video.camera_index = self.spn_cam.value()
        cfg.video.frame_skip = self.spn_skip.value()
        cfg.detector.conf_thres = float(self.spn_conf.value())
        cfg.detector.iou_thres = float(self.spn_iou.value())
        cfg.pipeline.multi_hand = self.chk_multi.isChecked()
        # 摄像头连续流启用单手势时序投票（5 帧窗口）；图片/视频逐帧不投票
        cfg.pipeline.smooth_window = 5 if cfg.video.source_type == "camera" else 0
        cfg.logging.level = self.cmb_level.currentText()
        return cfg

    def apply_config(self) -> None:
        """应用界面参数：更新配置、切换日志级别，必要时重启识别。"""
        was_running = self.worker is not None and self.worker.isRunning()
        if was_running:
            self.stop_recognition()
        self.cfg = self._collect_config()
        set_level(self.cfg.logging, self.cfg.logging.level)
        try:
            save_config(self.cfg, PROJECT_ROOT / "config" / "config.yaml")
            self.log.info("配置已更新并保存到 config/config.yaml")
        except Exception as exc:
            self.log.warning("配置保存失败（不影响本次运行）：%s", exc)
        self._apply_config_to_widgets()
        if was_running:
            self.start_recognition()

    def _apply_config_to_widgets(self) -> None:
        """配置变化后同步界面控件状态（如视频源类型）。"""
        kind = self.cfg.video.source_type
        self.cmb_source.setCurrentIndex({"camera": 0, "video": 1, "folder": 2}[kind])
        self.status_label.setText(f"配置已应用：{kind}")

    # ------------------------------------------------------------------
    # 启停控制
    # ------------------------------------------------------------------
    def start_recognition(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        self.cfg = self._collect_config()
        set_level(self.cfg.logging, self.cfg.logging.level)

        self.status_label.setText("正在加载模型并启动视频源…")
        try:
            self.worker = InferenceWorker(self.cfg, PROJECT_ROOT, self)
        except Exception as exc:
            QMessageBox.critical(self, "模型加载失败", str(exc))
            self.log.error("模型加载失败：%s", exc)
            self.worker = None
            self.status_label.setText("启动失败")
            return

        self.worker.frame_ready.connect(self.on_frame)
        self.worker.error.connect(self.on_error)
        self.worker.source_finished.connect(self.on_source_finished)
        self.worker.start()

        self._paused = False
        self.btn_start.setEnabled(False)
        self.btn_pause.setEnabled(True)
        self.btn_stop.setEnabled(True)
        self.btn_snap.setEnabled(True)
        self.btn_pause.setText("暂停")
        self.status_label.setText(f"识别中（{self.cfg.video.source_type}）")

    def toggle_pause(self) -> None:
        if self.worker is None:
            return
        self._paused = not self._paused
        if self._paused:
            self.worker.pause()
            self.btn_pause.setText("继续")
            self.status_label.setText("已暂停")
        else:
            self.worker.resume()
            self.btn_pause.setText("暂停")
            self.status_label.setText("识别中")

    def stop_recognition(self) -> None:
        if self.worker is not None:
            self.worker.stop()
            self.worker = None
        self.btn_start.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.btn_snap.setEnabled(False)
        self.btn_pause.setText("暂停")
        self._paused = False
        self.video_panel.clear_frame("已停止，点击「开始」重新识别")
        self.status_label.setText("已停止")
        self.log.info("识别已停止")

    def closeEvent(self, event):              # noqa: N802
        """关闭窗口时确保子线程已退出，避免进程残留。"""
        if self.worker is not None:
            self.worker.stop()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # 槽函数：接收子线程结果
    # ------------------------------------------------------------------
    @pyqtSlot(object, object)
    def on_frame(self, frame: np.ndarray, info: dict) -> None:
        self.video_panel.set_frame(frame)

        if info.get("sum_text"):
            self.result_big.setText(info["sum_text"])
            self.result_big.setStyleSheet(
                "background:#fff4e5; border:1px solid #ffcf8a; border-radius:6px;"
                "color:#a85b00; padding:14px;")
        elif info.get("digits"):
            self.result_big.setText(f"手势：{info['primary']}")
            self.result_big.setStyleSheet(
                "background:#f2f6ff; border:1px solid #cfd8ea; border-radius:6px;"
                "color:#1b3a8f; padding:14px;")
        else:
            self.result_big.setText("未检测到手部")
            self.result_big.setStyleSheet(
                "background:#f7f7f7; border:1px solid #ddd; border-radius:6px;"
                "color:#888; padding:14px;")

        digits = "、".join(info.get("digits") or []) or "—"
        self.result_detail.setText(
            f"检测到 {len(info.get('digits') or [])} 只手｜数字：{digits}\n"
            f"FPS {info['fps']:.1f}｜检测 {info['det_ms']:.1f} ms｜识别 {info['cls_ms']:.1f} ms")
        self.status_label.setText(f"识别中 · {info.get('name', '')}")

    @pyqtSlot(str)
    def on_error(self, msg: str) -> None:
        QMessageBox.warning(self, "识别中断", msg)
        self.stop_recognition()
        self.status_label.setText("出错已停止，详见右侧日志")

    @pyqtSlot()
    def on_source_finished(self) -> None:
        self.log.info("视频源播放结束，识别停止")
        self.stop_recognition()

    # ------------------------------------------------------------------
    def save_snapshot(self) -> None:
        """保存当前标注画面，作为实验报告/演示效果的截图素材。"""
        if self.worker is None or self.worker.last_annotated is None:
            self.status_label.setText("暂无可保存的画面")
            return
        out_dir = PROJECT_ROOT / "assets" / "snapshots"
        name = time.strftime("snapshot_%Y%m%d_%H%M%S.jpg")
        path = out_dir / name
        imwrite_unicode(path, self.worker.last_annotated,
                        [int(__import__("cv2").IMWRITE_JPEG_QUALITY), 95])
        self.log.info("截图已保存：%s", path)
        self.status_label.setText(f"截图已保存：{name}")

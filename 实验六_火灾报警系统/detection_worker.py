# -*- coding: utf-8 -*-
"""
检测工作线程模块

该模块实现火灾报警系统的多线程核心：将视频采集与目标检测放在独立的工作线程中执行，
通过PyQt信号槽机制将检测结果、报警事件、系统状态等信息传递给主界面线程。

系统架构（多线程）：
    ┌─────────────┐    信号槽     ┌──────────────┐
    │  主界面线程  │ <---------- | 检测工作线程   │
    │  (MainWindow)│ ----------> │ (DetectionWorker)│
    └─────────────┘   配置更新    └──────────────┘
                                      │
                          ┌───────────┴───────────┐
                          │                       │
                    ┌─────┴──────┐         ┌──────┴──────┐
                    │ 视频采集    │         │ YOLOv5检测  │
                    │ (OpenCV)   │         │ (ONNX)      │
                    └────────────┘         └─────────────┘
"""

import os
import time
import datetime
import numpy as np
import cv2

from PyQt5.QtCore import QThread, pyqtSignal
from yolov5_detector import YOLOv5Detector

# 支持作为静态图片读取的扩展名
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


class DetectionWorker(QThread):
    """
    检测工作线程类

    在独立线程中执行视频采集和目标检测，通过信号将结果传递给主界面。
    支持运行时动态更新检测参数（置信度阈值、IoU阈值、跳帧数）。

    Signals:
        frame_ready (pyqtSignal): 当新帧（含检测结果）就绪时发射。
            参数: (frame: np.ndarray, detections: list[dict])
        alarm_triggered (pyqtSignal): 当触发报警时发射。
            参数: (time_str: str, alarm_type: str, confidence: float)
        fps_updated (pyqtSignal): 当FPS更新时发射。
            参数: (fps: float)
        error_occurred (pyqtSignal): 当发生错误时发射。
            参数: (error_msg: str)
        detection_finished (pyqtSignal): 当检测线程正常结束时发射。
    """

    # 定义信号
    frame_ready = pyqtSignal(np.ndarray, list)
    alarm_triggered = pyqtSignal(str, str, float)
    fps_updated = pyqtSignal(float)
    error_occurred = pyqtSignal(str)
    detection_finished = pyqtSignal()

    def __init__(self, config_manager):
        """
        初始化检测工作线程。

        Args:
            config_manager (ConfigManager): 配置管理器实例，用于读取视频源、
                                            检测参数等配置信息。
        """
        super().__init__()
        self.config_manager = config_manager
        self.running = False          # 线程运行标志
        self.detector = None          # YOLOv5检测器实例
        self.cap = None               # OpenCV视频捕获对象
        self.image_mode = False       # 是否以单张图片模式运行
        self._image_frame = None      # 图片模式下的原始图像
        self._last_alarm_time = {}    # 各类别上次报警时间（用于报警冷却）

    def _init_detector(self):
        """
        初始化YOLOv5检测器。

        从配置管理器读取模型路径、类别名称和阈值参数，创建检测器实例。

        Raises:
            Exception: 如果模型加载失败，通过error_occurred信号通知主界面。
        """
        try:
            model_path = self.config_manager.get_model_path()
            class_names = self.config_manager.get_class_names()
            conf_thres = self.config_manager.get("conf_thres", 0.5)
            iou_thres = self.config_manager.get("iou_thres", 0.3)

            self.detector = YOLOv5Detector(
                model_path=model_path,
                conf_thres=conf_thres,
                iou_thres=iou_thres,
                class_names=class_names
            )
        except Exception as e:
            self.error_occurred.emit(f"检测器初始化失败: {e}")
            raise

    @staticmethod
    def _read_image(path):
        """
        读取图片，兼容中文路径。

        Args:
            path (str): 图片路径。

        Returns:
            np.ndarray | None: BGR 图片；读取失败返回 None。
        """
        try:
            data = np.fromfile(path, dtype=np.uint8)
            return cv2.imdecode(data, cv2.IMREAD_COLOR)
        except Exception:
            return None

    def _open_video_source(self):
        """
        打开输入源（本地图片/RTSP流/本地摄像头/视频文件）。

        根据配置中的video_source字段选择输入源类型：
        - 图片扩展名（jpg/png/bmp/webp）：单张图片模式
        - 纯数字字符串（如"0"）：本地摄像头
        - rtsp://开头：RTSP网络流（使用TCP传输减少丢包）
        - 其他：本地视频文件路径

        Returns:
            bool: 输入源是否成功打开。

        Raises:
            无（错误通过error_occurred信号通知主界面）。
        """
        source = self.config_manager.get("video_source", "0")

        # 单张图片：读一次图，后面只做一次推理
        if isinstance(source, str) and os.path.splitext(source)[1].lower() in IMAGE_SUFFIXES:
            self.image_mode = True
            self._image_frame = self._read_image(source)
            if self._image_frame is None:
                self.error_occurred.emit(f"无法读取图片: {source}")
                return False
            return True

        # 设置RTSP传输协议为TCP，减少网络丢包导致的画面花屏
        if isinstance(source, str) and source.lower().startswith("rtsp"):
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"

        # 判断视频源类型并打开
        if isinstance(source, str) and source.isdigit():
            # 本地摄像头
            self.cap = cv2.VideoCapture(int(source))
        else:
            # RTSP流或本地视频文件
            self.cap = cv2.VideoCapture(source)

        # 设置缓冲区大小为1，降低延迟
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        if not self.cap.isOpened():
            self.error_occurred.emit(f"无法打开视频源: {source}")
            return False

        return True

    def update_params(self, conf_thres=None, iou_thres=None):
        """
        运行时更新检测参数（线程安全，由主界面调用）。

        Args:
            conf_thres (float, optional): 新的置信度阈值。
            iou_thres (float, optional): 新的IoU阈值。
        """
        if self.detector is not None:
            self.detector.update_thresholds(conf_thres, iou_thres)

    def _check_alarm(self, detections):
        """
        检查是否需要触发报警。

        对每个检测结果，检查该类别是否在冷却时间内已报警。
        如果超出冷却时间，则触发报警。

        Args:
            detections (list[dict]): 当前帧的检测结果列表。

        Returns:
            list[tuple]: 需要触发的报警列表，每个元素为
                         (time_str, alarm_type, confidence)。
        """
        alarms = []
        current_time = time.time()
        cooldown = self.config_manager.get("alarm_cooldown", 5.0)

        for det in detections:
            class_name = det['class_name']

            # DFS 数据集里的 other 类用于抑制误报，不参与报警
            if class_name.lower() == "other":
                continue

            last_time = self._last_alarm_time.get(class_name, 0)

            # 检查是否超过冷却时间
            if current_time - last_time >= cooldown:
                time_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                alarms.append((time_str, class_name, det['score']))
                self._last_alarm_time[class_name] = current_time

        return alarms

    def run(self):
        """
        线程主循环：视频采集 + 检测 + 信号发射。

        流程：
        1. 初始化检测器和视频源
        2. 循环读取视频帧
        3. 根据跳帧数决定是否执行检测
        4. 检查报警条件并发射报警信号
        5. 发射帧数据信号（含检测结果）供界面显示
        6. 计算并发射FPS
        7. 循环结束（停止或视频结束）后释放资源

        线程在self.running为False时退出循环。
        """
        # 初始化检测器
        try:
            self._init_detector()
        except Exception:
            return

        # 打开视频源
        if not self._open_video_source():
            return

        self.running = True

        # 单张图片模式：检测一次，保持画面显示，等待用户点“停止检测”
        if self.image_mode:
            try:
                detections = self.detector.detect(self._image_frame)
                self.frame_ready.emit(self._image_frame, detections)
                for time_str, alarm_type, confidence in self._check_alarm(detections):
                    self.alarm_triggered.emit(time_str, alarm_type, confidence)
                self.fps_updated.emit(0.0)
                while self.running:
                    time.sleep(0.1)
            except Exception as e:
                self.error_occurred.emit(f"图片检测失败: {e}")
            finally:
                self.detection_finished.emit()
            return

        frame_count = 0                # 总帧计数
        fps_frame_count = 0            # FPS计算帧计数
        fps_prev_time = time.time()    # FPS计算起始时间
        last_detections = []           # 保存上一次检测结果（非检测帧使用）

        while self.running:
            # 读取视频帧
            ret, frame = self.cap.read()
            if not ret:
                # 视频流结束或读取失败
                self.error_occurred.emit("视频流已结束或读取失败")
                break

            # 跳帧检测逻辑：每隔skip_frames帧执行一次检测
            skip_frames = self.config_manager.get("skip_frames", 2)
            if frame_count % (skip_frames + 1) == 0:
                # 执行检测
                detections = self.detector.detect(frame)
                last_detections = detections

                # 检查报警
                alarms = self._check_alarm(detections)
                for time_str, alarm_type, confidence in alarms:
                    self.alarm_triggered.emit(time_str, alarm_type, confidence)
            else:
                # 非检测帧，使用上一次的检测结果（仅用于显示）
                detections = last_detections

            # 发射帧数据信号（主界面接收后显示视频和检测框）
            self.frame_ready.emit(frame, detections)

            # FPS计算（每10帧更新一次）
            fps_frame_count += 1
            if fps_frame_count >= 10:
                curr_time = time.time()
                fps = fps_frame_count / (curr_time - fps_prev_time)
                self.fps_updated.emit(fps)
                fps_frame_count = 0
                fps_prev_time = curr_time

            frame_count += 1

        # 释放视频资源
        if self.cap is not None:
            self.cap.release()
            self.cap = None

        self.detection_finished.emit()

    def stop(self):
        """
        停止检测线程。

        设置运行标志为False，线程将在下一次循环检查时退出。
        等待线程安全结束。
        """
        self.running = False
        self.wait(5000)  # 最多等待5秒

# -*- coding: utf-8 -*-
"""
视频输入模块：把「摄像头 / 本地视频文件 / 图片文件夹」抽象成统一的视频源接口。

设计要点
--------
1. 三种来源都实现同一个 read() 接口，返回 (是否成功, BGR 帧, 当前帧名称)，
   上层界面与算法完全不需要关心数据来自哪里，后续要加网络视频流只需再写一个子类。
2. 抽帧频率 frame_skip 在视频源内部完成：read() 每次自动跳过 N-1 帧，
   这样「读帧—推理—显示」的频率与配置项一致，界面层无需再算账。
3. cv2.VideoCapture 在 Windows 下同样不支持中文路径，视频打开失败时会自动复制
   到临时英文路径再打开，保证工程放在中文目录里也能正常演示。
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np

from config.settings import VideoConfig
from core.image_utils import imread_unicode

IMG_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


class BaseVideoSource:
    """视频源基类：定义统一的读取接口。"""

    def __init__(self, frame_skip: int = 1, loop: bool = True):
        self.frame_skip = max(1, int(frame_skip))
        self.loop = loop
        self.frame_index = 0
        self._finished = False

    # 子类实现 ------------------------------------------------------------
    def _read_one(self) -> tuple[bool, np.ndarray | None, str]:
        raise NotImplementedError

    def read(self) -> tuple[bool, np.ndarray | None, str]:
        """读取下一帧（内部按 frame_skip 跳帧）。"""
        frame: np.ndarray | None = None
        name = ""
        for _ in range(self.frame_skip):
            ok, f, n = self._read_one()
            if not ok:
                if self.loop:                     # 播完自动回卷
                    self._rewind()
                    ok, f, n = self._read_one()
                if not ok:
                    self._finished = True
                    return False, None, ""
            frame, name = f, n
        self.frame_index += 1
        return True, frame, name

    def _rewind(self) -> None:
        """循环播放时的回卷（子类按需重写）。"""

    def fps_hint(self) -> float:
        """源本身的标称帧率，用于界面显示参考值。"""
        return 0.0

    def release(self) -> None:
        """释放资源（子类按需重写）。"""


# ----------------------------------------------------------------------------
# 摄像头
# ----------------------------------------------------------------------------
class CameraSource(BaseVideoSource):
    """usb / 内置摄像头视频源。"""

    def __init__(self, camera_index: int = 0, width: int = 960, height: int = 720,
                 frame_skip: int = 1, loop: bool = True):
        super().__init__(frame_skip, loop=True)      # 摄像头永远“循环”
        self.cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
        if not self.cap.isOpened():                  # 部分机器不支持 DSHOW，退回默认后端
            self.cap = cv2.VideoCapture(camera_index)
        if not self.cap.isOpened():
            raise RuntimeError(f"摄像头 {camera_index} 打开失败，请检查设备连接或被其他程序占用")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        # 只留 1 帧缓冲：否则驱动里会堆 3~4 帧旧画面，推理再快看起来也是"手动了半天画面才跟上"
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def _read_one(self):
        ok, frame = self.cap.read()
        if not ok or frame is None:
            return False, None, ""
        return True, frame, "camera"

    def fps_hint(self) -> float:
        return float(self.cap.get(cv2.CAP_PROP_FPS)) or 30.0

    def release(self) -> None:
        if self.cap is not None:
            self.cap.release()


# ----------------------------------------------------------------------------
# 本地视频文件
# ----------------------------------------------------------------------------
class VideoFileSource(BaseVideoSource):
    """本地视频文件（mp4/avi/mov 等）视频源，支持循环播放。"""

    def __init__(self, video_path: str, frame_skip: int = 1, loop: bool = True):
        super().__init__(frame_skip, loop)
        self.video_path = str(video_path)
        self.cap = self._open(self.video_path)
        if self.cap is None:
            raise RuntimeError(f"视频文件打开失败：{self.video_path}")
        self._tmp_copy: Path | None = None
        self._fps = float(self.cap.get(cv2.CAP_PROP_FPS)) or 25.0
        self._total = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0

    def _open(self, path: str):
        """优先直接打开；中文路径失败时复制到临时英文路径再打开。"""
        cap = cv2.VideoCapture(path)
        if cap.isOpened():
            return cap
        if Path(path).is_file():
            tmp = Path(tempfile.gettempdir()) / f"gesture_video_{Path(path).stem}.mp4"
            try:
                shutil.copyfile(path, tmp)
                self._tmp_copy = tmp
                cap = cv2.VideoCapture(str(tmp))
                if cap.isOpened():
                    return cap
            except Exception:
                pass
        return None

    def _read_one(self):
        ok, frame = self.cap.read()
        if not ok or frame is None:
            return False, None, ""
        name = f"{Path(self.video_path).name} [{self.frame_index + 1}/{self._total}]"
        return True, frame, name

    def _rewind(self) -> None:
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    def fps_hint(self) -> float:
        return self._fps

    def release(self) -> None:
        if self.cap is not None:
            self.cap.release()
        if self._tmp_copy and self._tmp_copy.exists():
            try:
                self._tmp_copy.unlink()
            except Exception:
                pass


# ----------------------------------------------------------------------------
# 图片文件夹（把一组图片当成视频逐张播放）
# ----------------------------------------------------------------------------
class ImageFolderSource(BaseVideoSource):
    """本地图片文件夹视频源：把文件夹中的图片按序当作视频帧处理。"""

    def __init__(self, folder: str | Path, frame_skip: int = 1, loop: bool = True):
        super().__init__(frame_skip, loop)
        self.folder = Path(folder)
        if not self.folder.is_dir():
            raise RuntimeError(f"图片文件夹不存在：{self.folder}")
        self.files = sorted(p for p in self.folder.rglob("*")
                            if p.suffix.lower() in IMG_EXTS)
        if not self.files:
            raise RuntimeError(f"文件夹中没有图片：{self.folder}")
        self._idx = 0
        self.last_name = ""

    def _read_one(self):
        if self._idx >= len(self.files):
            return False, None, ""
        f = self.files[self._idx]
        self._idx += 1
        img = imread_unicode(f)
        if img is None:                    # 单张损坏时跳过，不影响整体流程
            return True, np.zeros((480, 640, 3), np.uint8), f.name
        self.last_name = f.name
        name = f"{f.parent.name}/{f.name} [{self._idx}/{len(self.files)}]"
        return True, img, name

    def _rewind(self) -> None:
        self._idx = 0

    def release(self) -> None:
        pass


# ----------------------------------------------------------------------------
# 工厂函数
# ----------------------------------------------------------------------------
def create_source(cfg: VideoConfig, project_root: Path) -> BaseVideoSource:
    """按配置创建对应类型的视频源。"""
    kind = cfg.source_type
    if kind == "camera":
        return CameraSource(cfg.camera_index, cfg.width, cfg.height, cfg.frame_skip)
    if kind == "video":
        p = Path(cfg.video_path)
        p = p if p.is_absolute() else project_root / p
        return VideoFileSource(str(p), cfg.frame_skip, cfg.loop)
    if kind == "folder":
        p = Path(cfg.folder_path) if cfg.folder_path else project_root.parent / "GestureAll" / "test"
        p = p if p.is_absolute() else project_root / p
        return ImageFolderSource(p, cfg.frame_skip, cfg.loop)
    raise ValueError(f"未知的视频源类型：{kind}")

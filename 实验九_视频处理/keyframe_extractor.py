# -*- coding: utf-8 -*-
"""14.2.2 视频关键帧的提取。

优先调用系统 FFmpeg / ffprobe 抽取 I 帧（关键帧）并记录帧时间；
若环境未安装 FFmpeg，则回退到 OpenCV 按固定间隔均匀抽帧，保证代码可运行。
"""
import glob
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np

try:  # OpenCV 仅作为 FFmpeg 缺失时的兜底依赖
    import cv2
    _HAS_CV2 = True
except ImportError:  # pragma: no cover
    _HAS_CV2 = False


class KeyFrameExtractor:
    """抽取视频关键帧图片与关键帧时间戳。"""

    def __init__(self, frame_root, sample_interval=1):
        """
        Parameters
        ----------
        frame_root : str | Path
            关键帧图片与日志的输出根目录。
        sample_interval : int
            OpenCV 兜底模式下每隔多少帧抽取一帧。
        """
        self.frame_root = Path(frame_root)
        self.frame_root.mkdir(parents=True, exist_ok=True)
        self.sample_interval = sample_interval
        self.has_ffmpeg = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None

    # ------------------------- 工具方法 -------------------------
    @staticmethod
    def get_videos(path):
        """返回目录下全部 MP4 视频路径。"""
        return sorted(glob.glob(os.path.join(str(path), "*.mp4")))

    @staticmethod
    def _video_id(video_path):
        return Path(video_path).stem

    # ------------------------- FFmpeg 模式 -------------------------
    def _extract_by_ffmpeg(self, video_path, video_id, frame_dir):
        """用 ffmpeg 抽取 I 帧，用 ffprobe 抽取关键帧时间。"""
        # 1) 抽取关键帧（I 帧）图片
        image_pattern = str(frame_dir / f"{video_id}_%05d.jpg")
        frame_cmd = [
            "ffmpeg", "-y", "-i", video_path,
            "-vf", r"select=eq(pict_type\,I)",
            "-vsync", "vfr", "-qscale:v", "2",
            "-f", "image2", image_pattern,
        ]
        subprocess.run(frame_cmd, check=True, capture_output=True, text=True)

        # 2) 抽取关键帧时间戳（Python 捕获后写日志，避免 shell 重定向兼容问题）
        log_path = frame_dir / f"{video_id}.log"
        probe_cmd = [
            "ffprobe", "-i", video_path,
            "-v", "quiet", "-select_streams", "v",
            "-show_entries", "frame=pkt_pts_time,pict_type",
            "-of", "csv=p=0",
        ]
        proc = subprocess.run(probe_cmd, check=True, capture_output=True, text=True)
        timestamps = []
        for line in proc.stdout.splitlines():
            parts = [x for x in line.split(",") if x]
            if len(parts) >= 2 and parts[1].strip() == "I":
                try:
                    timestamps.append(float(parts[0]))
                except ValueError:
                    continue
        with open(log_path, "w", encoding="utf-8") as f:
            for idx, ts in enumerate(timestamps, start=1):
                f.write(f"{idx:05d} {ts:.3f}\n")
        return timestamps

    # ------------------------- OpenCV 兜底模式 -------------------------
    def _extract_by_opencv(self, video_path, video_id, frame_dir):
        if not _HAS_CV2:
            raise RuntimeError("未安装 FFmpeg，且缺少 OpenCV，无法抽取关键帧。")
        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        timestamps, frame_idx, saved_idx = [], 0, 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if frame_idx % self.sample_interval == 0:
                saved_idx += 1
                out_path = frame_dir / f"{video_id}_{saved_idx:05d}.jpg"
                cv2.imwrite(str(out_path), frame)
                timestamps.append(frame_idx / fps)
            frame_idx += 1
        cap.release()
        log_path = frame_dir / f"{video_id}.log"
        with open(log_path, "w", encoding="utf-8") as f:
            for idx, ts in enumerate(timestamps, start=1):
                f.write(f"{idx:05d} {ts:.3f}\n")
        return timestamps

    # ------------------------- 对外主接口 -------------------------
    def extract(self, video_path):
        """抽取单个视频的关键帧。

        Returns
        -------
        frame_paths : list[Path]
            关键帧图片路径（按帧序号排序）。
        timestamps : list[float]
            与关键帧一一对应的时间戳（秒）。
        """
        video_id = self._video_id(video_path)
        frame_dir = self.frame_root / video_id
        frame_dir.mkdir(parents=True, exist_ok=True)

        if self.has_ffmpeg:
            timestamps = self._extract_by_ffmpeg(video_path, video_id, frame_dir)
        else:
            timestamps = self._extract_by_opencv(video_path, video_id, frame_dir)

        frame_paths = sorted(frame_dir.glob(f"{video_id}_*.jpg"))
        # 帧数与时间戳对齐：若二者长度不一致，按较短者截断
        n = min(len(frame_paths), len(timestamps))
        return frame_paths[:n], timestamps[:n]

    def extract_all(self, video_dir):
        """批量抽取目录下全部视频。

        Returns
        -------
        video_frames : dict[str, list[Path]]
            视频 id -> 关键帧路径列表。
        video_times : dict[str, list[float]]
            视频 id -> 关键帧时间戳列表。
        """
        video_frames, video_times = {}, {}
        for video_path in self.get_videos(video_dir):
            frames, times = self.extract(video_path)
            video_frames[self._video_id(video_path)] = frames
            video_times[self._video_id(video_path)] = times
        return video_frames, video_times

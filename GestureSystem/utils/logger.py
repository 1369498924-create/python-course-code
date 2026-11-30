# -*- coding: utf-8 -*-
"""
日志模块：统一的日志初始化与滚动备份。

* 文件日志：RotatingFileHandler，超过 max_bytes 自动滚动，最多保留 backup_count 份，
  便于长时间运行后回溯分析（logs/gesture_system.log、gesture_system.log.1 ...）。
* 控制台日志：同时输出到终端，方便命令行调试。
* 界面日志：通过 CallbackHandler 把日志记录回调给界面，右侧日志区实时滚动显示。
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from config.settings import LogConfig

LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)-14s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class CallbackHandler(logging.Handler):
    """把日志记录转发给回调函数（界面用它把日志显示到 QTextEdit）。"""

    def __init__(self, callback: Callable[[str], None], level: int = logging.INFO):
        super().__init__(level)
        self.callback = callback
        self.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s",
                                            DATE_FORMAT))

    def emit(self, record: logging.LogRecord) -> None:      # noqa: D401
        try:
            self.callback(self.format(record))
        except Exception:                                   # 界面已关闭时忽略
            pass


def setup_logging(cfg: LogConfig, project_root: Path,
                  console: bool = True) -> logging.Logger:
    """初始化根日志器并返回系统主日志对象。"""
    log_dir = Path(cfg.log_dir)
    log_dir = log_dir if log_dir.is_absolute() else project_root / log_dir
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "gesture_system.log"

    root = logging.getLogger("gesture")
    root.setLevel(getattr(logging, cfg.level.upper(), logging.INFO))
    root.handlers.clear()
    root.propagate = False

    file_handler = RotatingFileHandler(log_file, maxBytes=cfg.max_bytes,
                                       backupCount=cfg.backup_count, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT, DATE_FORMAT))
    root.addHandler(file_handler)

    if console:
        stream = logging.StreamHandler(sys.stdout)
        stream.setFormatter(logging.Formatter(LOG_FORMAT, DATE_FORMAT))
        root.addHandler(stream)

    return root


def get_logger(name: str = "gesture") -> logging.Logger:
    """获取子日志器（自动挂在 gesture 命名空间下，继承同一套 handler）。"""
    return logging.getLogger(name if name.startswith("gesture") else f"gesture.{name}")


def set_level(cfg: LogConfig, level: str) -> None:
    """运行时切换日志级别（界面配置区用）。"""
    lv = getattr(logging, level.upper(), None)
    if isinstance(lv, int):
        cfg.level = level.upper()
        logging.getLogger("gesture").setLevel(lv)

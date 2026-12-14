# -*- coding: utf-8 -*-
"""
配置管理模块

该模块负责火灾报警系统的配置信息管理，包括：
- 应用程序运行时配置（视频源、检测参数等）的加载与保存
- 模型配置文件（config.json）的读取，获取类别名称、默认阈值等信息

所有配置文件均采用UTF-8编码。
"""

import json
import os


class ConfigManager:
    """
    配置管理器类

    负责管理系统运行时配置和模型配置的加载、保存、读取。

    Attributes:
        config_path (str): 应用配置文件路径。
        config (dict): 当前应用配置字典。
        model_config (dict): 模型配置字典（从config.json加载）。
    """

    # 默认应用配置
    DEFAULT_CONFIG = {
        "video_source": "rtsp://admin:admin2023@192.168.0.15:554/fireVideo",
        "conf_thres": 0.5,
        "iou_thres": 0.3,
        "skip_frames": 2,
        "model_path": "models/fire-ext_BGR.onnx",
        "model_config_path": "models/config.json",
        "input_size": 640,
        "alarm_cooldown": 5.0,
    }

    def __init__(self, config_path="app_config.json"):
        """
        初始化配置管理器。

        Args:
            config_path (str): 应用配置文件的路径。如果文件不存在，
                               将使用默认配置并创建该文件。
        """
        self.config_path = config_path
        self.config = {}
        self.model_config = {}
        self.load()
        self._load_model_config()

    def load(self):
        """
        从JSON文件加载应用配置。

        如果配置文件不存在，则使用默认配置并保存到文件。
        如果配置文件存在但格式错误，将捕获异常并回退到默认配置。

        Raises:
            无（异常被捕获并打印警告，回退到默认配置）。
        """
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                    # 合并默认配置与加载的配置，确保新增字段有默认值
                    self.config = dict(self.DEFAULT_CONFIG)
                    self.config.update(loaded)
            except (json.JSONDecodeError, IOError) as e:
                print(f"[警告] 配置文件加载失败，使用默认配置: {e}")
                self.config = dict(self.DEFAULT_CONFIG)
        else:
            self.config = dict(self.DEFAULT_CONFIG)
            self.save()

    def save(self):
        """
        将当前应用配置保存到JSON文件。

        Raises:
            IOError: 如果文件写入失败。
        """
        with open(self.config_path, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, ensure_ascii=False, indent=4)

    def _load_model_config(self):
        """
        加载模型配置文件（config.json）。

        从配置中读取model_config_path字段，加载对应的JSON文件，
        提取类别名称等信息。

        Raises:
            FileNotFoundError: 如果模型配置文件不存在。
            json.JSONDecodeError: 如果模型配置文件格式错误。
        """
        model_config_path = self.get("model_config_path", "models/config.json")
        if not os.path.isabs(model_config_path):
            base_dir = os.path.dirname(os.path.abspath(__file__))
            model_config_path = os.path.join(base_dir, model_config_path)

        try:
            with open(model_config_path, 'r', encoding='utf-8') as f:
                self.model_config = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"[警告] 模型配置文件加载失败: {e}")
            self.model_config = {}

    def get(self, key, default=None):
        """
        获取配置项的值。

        Args:
            key (str): 配置项的键名。
            default: 如果键不存在时返回的默认值。

        Returns:
            配置项的值，如果键不存在则返回default。
        """
        return self.config.get(key, default)

    def set(self, key, value):
        """
        设置配置项的值。

        Args:
            key (str): 配置项的键名。
            value: 要设置的值。
        """
        self.config[key] = value

    def get_class_names(self):
        """
        从模型配置中获取类别名称列表。

        Returns:
            list[str]: 类别名称列表。如果模型配置未加载，返回 ["fire"]。
        """
        if not self.model_config:
            return ["fire"]
        class_index = self.model_config.get("custom", {}).get("class_index", [])
        return [item["class_name"] for item in class_index]

    def get_model_path(self):
        """
        获取ONNX模型文件的绝对路径。

        Returns:
            str: 模型文件的绝对路径。
        """
        model_path = self.get("model_path", "models/fire-ext_BGR.onnx")
        if not os.path.isabs(model_path):
            base_dir = os.path.dirname(os.path.abspath(__file__))
            model_path = os.path.join(base_dir, model_path)
        return model_path

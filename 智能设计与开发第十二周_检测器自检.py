# -*- coding: utf-8 -*-
"""
火灾报警系统检测器自检脚本

用途：
    不启动 PyQt5 界面，直接调用 FireAlarmApp 里的 YOLOv5Detector，
    对一张图片做推理，验证「ONNX 模型 + config.json 类别 + app_config.json」是否接通。

运行方式（在 PyCharm 里直接 Run，或命令行）：
    python 火灾报警检测器自检.py

输出：
    - 控制台打印每个检测框的类别、置信度、坐标
    - 在 FireAlarmApp/data/ 下保存带框的结果图 test_fire_detected.jpg
"""

import os
import sys

import cv2
import numpy as np

# FireAlarmApp 目录（相对本脚本的上一级目录可直接改这里）
APP_DIR = r"C:\Users\方越\Desktop\智能设计与开发第十二周\FireAlarmApp"
sys.path.insert(0, APP_DIR)

from yolov5_detector import YOLOv5Detector  # noqa: E402  （需在 sys.path 之后导入）

MODEL_PATH = os.path.join(APP_DIR, "models", "fire_quick.onnx")
IMAGE_PATH = os.path.join(APP_DIR, "data", "test_fire.jpg")
OUTPUT_PATH = os.path.join(APP_DIR, "data", "test_fire_detected.jpg")
CLASS_NAMES = ["fire", "smoke", "other"]


def imread_with_unicode(path):
    """读取图片，兼容中文路径（cv2.imread 在 Windows 上读不了中文路径）。"""
    data = np.fromfile(path, dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def main():
    print("模型：", MODEL_PATH)
    print("模型存在：", os.path.isfile(MODEL_PATH))
    print("图片：", IMAGE_PATH)
    print("图片存在：", os.path.isfile(IMAGE_PATH))

    detector = YOLOv5Detector(
        model_path=MODEL_PATH,
        conf_thres=0.25,
        iou_thres=0.3,
        class_names=CLASS_NAMES,
    )
    print("模型输入尺寸：", detector.input_size)
    print("输入名：", detector.input_name, "输出名：", detector.output_name)

    img = imread_with_unicode(IMAGE_PATH)
    if img is None:
        raise SystemExit("读不到图片：" + IMAGE_PATH)
    print("图片尺寸：", img.shape)

    results = detector.detect(img)
    print("检测到目标数：", len(results))
    for r in results:
        x1, y1, x2, y2 = r["box"]
        print("  {:<6} score={:.3f} box=({}, {}, {}, {})".format(
            r["class_name"], r["score"], x1, y1, x2, y2))

    for r in results:
        x1, y1, x2, y2 = r["box"]
        color = (0, 0, 255) if r["class_name"] == "fire" else (0, 165, 255)
        if r["class_name"] == "smoke":
            color = (128, 128, 128)
        cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
        cv2.putText(img, "{} {:.2f}".format(r["class_name"], r["score"]),
                    (x1, max(y1 - 6, 14)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, color, 2)

    cv2.imencode(".jpg", img)[1].tofile(OUTPUT_PATH)
    print("结果图已保存：", OUTPUT_PATH)


if __name__ == "__main__":
    main()

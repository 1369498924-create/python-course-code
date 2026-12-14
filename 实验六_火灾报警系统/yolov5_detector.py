# -*- coding: utf-8 -*-
"""
YOLOv5 ONNX 检测器模块

该模块封装了基于ONNX格式的YOLOv5目标检测模型的完整推理流程，包括：
- 模型加载（onnxruntime）
- 图像预处理（letterbox缩放、BGR格式、归一化、NCHW转换）
- 模型推理
- 后处理（置信度过滤、NMS非极大值抑制、坐标还原）

预处理规则参考 models/readme.txt：
  - 输入颜色格式：BGR（OpenCV默认）
  - 数据布局：NCHW
  - 归一化方式：除以255.0
后处理规则参考 models/readme.txt：
  - 使用YOLOv5标准后处理（NMS）
"""

import cv2
import numpy as np
import onnxruntime as ort


class YOLOv5Detector:
    """
    YOLOv5 ONNX检测器类

    使用onnxruntime加载ONNX模型并进行目标检测推理。

    Attributes:
        session (ort.InferenceSession): ONNX运行时推理会话。
        input_name (str): 模型输入节点的名称。
        output_name (str): 模型输出节点的名称。
        input_size (int): 模型输入图像的尺寸（正方形边长，如640）。
        conf_thres (float): 置信度阈值，低于此值的检测结果将被过滤。
        iou_thres (float): NMS的IoU阈值，用于去除重叠的检测框。
        class_names (list[str]): 类别名称列表。
    """

    def __init__(self, model_path, conf_thres=0.5, iou_thres=0.3, class_names=None):
        """
        初始化YOLOv5检测器，加载ONNX模型。

        Args:
            model_path (str): ONNX模型文件的路径。
            conf_thres (float): 置信度阈值，取值范围0-1，默认0.5。
            iou_thres (float): NMS的IoU阈值，取值范围0-1，默认0.3。
            class_names (list[str], optional): 类别名称列表。
                                               如果为None，默认为["fire"]。

        Raises:
            RuntimeError: 如果ONNX模型加载失败。
            FileNotFoundError: 如果模型文件不存在。
        """
        # 配置onnxruntime会话选项，使用CPU推理（兼容性最佳）
        # 如需GPU加速，可安装onnxruntime-gpu并将provider改为CUDAExecutionProvider
        providers = ['CPUExecutionProvider']
        try:
            self.session = ort.InferenceSession(model_path, providers=providers)
        except Exception as e:
            raise RuntimeError(f"ONNX模型加载失败: {model_path}，错误: {e}")

        # 获取模型输入输出节点信息
        self.input_name = self.session.get_inputs()[0].name
        self.output_name = self.session.get_outputs()[0].name

        # 尝试从模型输入形状中读取输入尺寸
        input_shape = self.session.get_inputs()[0].shape
        if len(input_shape) == 4 and isinstance(input_shape[2], int):
            self.input_size = input_shape[2]
        else:
            # 动态输入尺寸，使用默认值640
            self.input_size = 640

        self.conf_thres = conf_thres
        self.iou_thres = iou_thres
        self.class_names = class_names if class_names else ["fire"]

    def _letterbox(self, img, new_shape):
        """
        Letterbox缩放：保持宽高比缩放图像，并用灰色(114,114,114)填充至目标尺寸。

        Args:
            img (np.ndarray): 输入图像，BGR格式，形状为(H, W, 3)。
            new_shape (int): 目标尺寸（正方形边长）。

        Returns:
            tuple: (缩放后的图像, 缩放比例ratio, 填充量(pad_w, pad_h))
                   - img (np.ndarray): 缩放填充后的图像，形状为(new_shape, new_shape, 3)。
                   - ratio (float): 缩放比例（原始尺寸 -> 缩放后尺寸）。
                   - pad (tuple[float, float]): 水平和垂直方向的填充量 (pad_w, pad_h)。
        """
        h, w = img.shape[:2]
        # 计算缩放比例，取宽高中较大者确定缩放比
        ratio = new_shape / max(h, w)
        new_h, new_w = int(round(h * ratio)), int(round(w * ratio))

        # 使用双线性插值缩放
        img_resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

        # 计算填充量，使图像居中
        pad_h = (new_shape - new_h) / 2.0
        pad_w = (new_shape - new_w) / 2.0
        top = int(round(pad_h - 0.1))
        bottom = int(round(pad_h + 0.1))
        left = int(round(pad_w - 0.1))
        right = int(round(pad_w + 0.1))

        # 使用灰色填充边界
        img_padded = cv2.copyMakeBorder(
            img_resized, top, bottom, left, right,
            cv2.BORDER_CONSTANT, value=(114, 114, 114)
        )

        return img_padded, ratio, (pad_w, pad_h)

    def preprocess(self, img):
        """
        图像预处理：letterbox缩放 -> 归一化(除255) -> NCHW格式转换。

        预处理流程：
        1. Letterbox缩放至 input_size x input_size（保持宽高比，灰色填充）
        2. BGR 转 RGB（标准 YOLOv5 导出模型要求 RGB）
        3. 归一化：像素值除以255.0，映射到[0, 1]区间
        4. 维度转换：HWC -> CHW
        5. 添加批次维度：CHW -> NCHW

        Args:
            img (np.ndarray): 输入图像，BGR格式，形状为(H, W, 3)，dtype为uint8。

        Returns:
            tuple: (预处理后的输入张量, 缩放比例ratio, 填充量pad)
                   - input_tensor (np.ndarray): NCHW格式的float32张量，
                     形状为(1, 3, input_size, input_size)。
                   - ratio (float): 缩放比例。
                   - pad (tuple[float, float]): 填充量 (pad_w, pad_h)。
        """
        # Letterbox缩放
        img_lb, ratio, pad = self._letterbox(img, self.input_size)

        # 标准 YOLOv5 ONNX 期望 RGB；OpenCV 读入的是 BGR
        img_rgb = cv2.cvtColor(img_lb, cv2.COLOR_BGR2RGB)

        # 归一化：RGB, 除以255
        img_norm = img_rgb.astype(np.float32) / 255.0

        # HWC -> CHW
        img_transposed = img_norm.transpose(2, 0, 1)

        # 添加批次维度 -> NCHW
        input_tensor = np.expand_dims(img_transposed, axis=0)

        return input_tensor, ratio, pad

    def detect(self, img):
        """
        对输入图像进行目标检测。

        完整流程：预处理 -> 模型推理 -> 后处理(NMS)。

        Args:
            img (np.ndarray): 输入图像，BGR格式，形状为(H, W, 3)。

        Returns:
            list[dict]: 检测结果列表，每个元素为一个字典，包含：
                - 'box' (list[int]): 边界框坐标 [x1, y1, x2, y2]（原始图像坐标系）。
                - 'score' (float): 检测置信度。
                - 'class_id' (int): 类别索引。
                - 'class_name' (str): 类别名称。

        Raises:
            RuntimeError: 如果模型推理失败。
        """
        # 预处理
        input_tensor, ratio, pad = self.preprocess(img)

        # 模型推理
        try:
            outputs = self.session.run(
                [self.output_name],
                {self.input_name: input_tensor}
            )
        except Exception as e:
            raise RuntimeError(f"模型推理失败: {e}")

        # 后处理
        detections = self.postprocess(outputs[0], ratio, pad)

        return detections

    def postprocess(self, output, ratio, pad):
        """
        后处理：置信度过滤 + NMS非极大值抑制 + 坐标还原。

        YOLOv5 ONNX模型输出格式：[1, N, 5+C]
        其中N为候选框数量，C为类别数量，每个候选框包含：
        [cx, cy, w, h, obj_conf, class_conf_0, class_conf_1, ...]

        处理步骤：
        1. 计算最终置信度 = obj_conf * max(class_conf)
        2. 过滤低于置信度阈值的候选框
        3. 将坐标从letterbox空间还原到原始图像空间
        4. 转换为(x1, y1, w, h)格式供NMS使用
        5. 执行NMS去除重叠框
        6. 转换为(x1, y1, x2, y2)格式输出

        Args:
            output (np.ndarray): 模型原始输出，形状为(1, N, 5+C)。
            ratio (float): letterbox缩放比例。
            pad (tuple[float, float]): letterbox填充量 (pad_w, pad_h)。

        Returns:
            list[dict]: 过滤后的检测结果列表。详见 detect() 方法的返回值说明。
        """
        # 去除批次维度: [1, N, 5+C] -> [N, 5+C]
        predictions = output[0]

        # 获取类别置信度部分: [N, C]
        class_scores = predictions[:, 5:]

        # 计算最终置信度: obj_conf * max(class_conf)
        scores = predictions[:, 4] * class_scores.max(axis=1)

        # 置信度阈值过滤
        mask = scores > self.conf_thres
        predictions = predictions[mask]
        scores = scores[mask]

        if len(predictions) == 0:
            return []

        # 获取类别ID
        class_ids = class_scores[mask].argmax(axis=1)

        # 提取边界框 [cx, cy, w, h] 并还原到原始图像坐标系
        boxes = predictions[:, :4].copy()
        # 减去letterbox填充量
        boxes[:, 0] -= pad[0]  # cx
        boxes[:, 1] -= pad[1]  # cy
        # 除以缩放比例
        boxes[:, 0] /= ratio
        boxes[:, 1] /= ratio
        boxes[:, 2] /= ratio
        boxes[:, 3] /= ratio
        # 转换为 [x1, y1, w, h]（左上角坐标 + 宽高）
        boxes[:, 0] = boxes[:, 0] - boxes[:, 2] / 2.0  # x1 = cx - w/2
        boxes[:, 1] = boxes[:, 1] - boxes[:, 3] / 2.0  # y1 = cy - h/2

        # 裁剪坐标到图像范围内
        boxes[:, 0] = np.clip(boxes[:, 0], 0, None)
        boxes[:, 1] = np.clip(boxes[:, 1], 0, None)

        # 执行NMS（非极大值抑制）
        indices = cv2.dnn.NMSBoxes(
            boxes.tolist(),
            scores.tolist(),
            self.conf_thres,
            self.iou_thres
        )

        # 兼容不同OpenCV版本的返回格式
        if len(indices) == 0:
            return []
        indices = indices.flatten()

        # 组装结果
        results = []
        for i in indices:
            x1, y1, w, h = boxes[i]
            results.append({
                'box': [int(x1), int(y1), int(x1 + w), int(y1 + h)],
                'score': float(scores[i]),
                'class_id': int(class_ids[i]),
                'class_name': self.class_names[class_ids[i]] if class_ids[i] < len(self.class_names) else f"class_{class_ids[i]}"
            })

        return results

    def update_thresholds(self, conf_thres=None, iou_thres=None):
        """
        更新检测阈值参数（运行时动态调整）。

        Args:
            conf_thres (float, optional): 新的置信度阈值。如果为None则不更新。
            iou_thres (float, optional): 新的IoU阈值。如果为None则不更新。
        """
        if conf_thres is not None:
            self.conf_thres = conf_thres
        if iou_thres is not None:
            self.iou_thres = iou_thres

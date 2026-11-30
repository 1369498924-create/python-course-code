# -*- coding: utf-8 -*-
"""数据集加载：训练/验证集与推理图像迭代器。

对应原仓库 utils/datasets.py 的 LoadImagesAndLabels / LoadImages，
"""

import os
import glob
import math
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset

from utils.general import letterbox


def img2label_paths(img_paths):
    """图像路径 -> YOLO 标签路径：images/ 替换为 labels/，后缀换 .txt。"""
    sa, sb = os.sep + 'images' + os.sep, os.sep + 'labels' + os.sep
    return [x.replace(sa, sb, 1).rsplit('.', 1)[0] + '.txt' for x in img_paths]


class LoadImagesAndLabels(Dataset):
    """加载标注好的验证码图片及其 YOLO 格式标签。"""

    def __init__(self, path, img_size=320, augment=False, hsv_h=0.015, hsv_s=0.7, hsv_v=0.4):
        base = Path(path).parent
        with open(path, encoding='utf-8') as f:
            lines = [x.strip() for x in f.readlines() if x.strip()]
        # 清单中的相对路径解析到数据集根目录
        self.img_files = [str(base / x) if not os.path.isabs(x) else x for x in lines]
        self.label_files = img2label_paths(self.img_files)
        self.img_size = img_size
        self.augment = augment
        self.hsv_h, self.hsv_s, self.hsv_v = hsv_h, hsv_s, hsv_v
        self.labels = []
        self._check_labels()

    def _check_labels(self):
        # 注意：self.labels 必须与 self.img_files 一一对应（索引对齐），
        # 缺失/空标签也要占位，否则后续 __getitem__ 会错位取到别的图的标注。
        missing = 0
        for lf in self.label_files:
            if not os.path.isfile(lf):
                missing += 1
                self.labels.append(np.zeros((0, 5), dtype=np.float32))
                continue
            try:
                lab = np.loadtxt(lf, ndmin=2)
            except ValueError:          # 空文件（无目标）会抛 ValueError
                lab = np.zeros((0, 5), dtype=np.float32)
            if lab.size == 0:
                lab = np.zeros((0, 5), dtype=np.float32)
            elif lab.ndim == 1:         # 单行时 loadtxt 仍可能给 1 维
                lab = lab.reshape(1, -1)
            self.labels.append(lab.astype(np.float32))
        if missing:
            print(f'警告: {missing} 个标签文件缺失，对应图片将以空标注参与训练')

    def __len__(self):
        return len(self.img_files)

    def __getitem__(self, index):
        img_path = self.img_files[index]
        img = cv2.imread(img_path)  # BGR
        if img is None:
            raise FileNotFoundError(f'无法读取图像: {img_path}')
        h0, w0 = img.shape[:2]

        # letterbox 等比缩放 + 填充
        img, ratio, pad = letterbox(img, self.img_size, auto=False, stride=32)
        h1, w1 = img.shape[:2]

        # 读取标签并映射到填充后图像的归一化坐标
        labels = self.labels[index]
        labels = labels.reshape(-1, 5).copy()
        if labels.shape[0]:
            # 用“实际缩放比”而不是理论 ratio（缩放尺寸会对齐到 32 的倍数，两者略有差异）
            sx = (w1 - 2 * pad[0]) / w0
            sy = (h1 - 2 * pad[1]) / h0
            # 原图 -> 填充图：宽高按 sx/sy 缩放，再平移 pad
            labels[:, 1] = (labels[:, 1] * w0 * sx + pad[0]) / w1
            labels[:, 2] = (labels[:, 2] * h0 * sy + pad[1]) / h1
            labels[:, 3] = labels[:, 3] * w0 * sx / w1
            labels[:, 4] = labels[:, 4] * h0 * sy / h1
            # 裁剪到合法范围
            labels[:, 1] = np.clip(labels[:, 1], 0, 1)
            labels[:, 2] = np.clip(labels[:, 2], 0, 1)
            labels[:, 3:] = np.clip(labels[:, 3:], 0, 1)

        if self.augment:
            img = self._hsv_augment(img)

        img = img[:, :, ::-1].transpose(2, 0, 1)  # BGR -> RGB, HWC -> CHW
        img = np.ascontiguousarray(img)
        img = torch.from_numpy(img).float() / 255.0

        # targets: cls, cx, cy, w, h
        targets = torch.from_numpy(labels).float() if labels.shape[0] else torch.zeros((0, 5))
        return img, targets, img_path, (h0, w0)

    def _hsv_augment(self, img):
        r = np.random.uniform(-1, 1, 3) * [self.hsv_h, self.hsv_s, self.hsv_v] + 1
        hue, sat, val = cv2.split(cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32))
        dtype = img.dtype
        hue = (hue * r[0]) % 180
        sat = np.clip(sat * r[1], 0, 255)
        val = np.clip(val * r[2], 0, 255)
        img_hsv = cv2.merge([hue, sat, val]).astype(dtype)
        return cv2.cvtColor(img_hsv, cv2.COLOR_HSV2BGR)

    @staticmethod
    def collate_fn(batch):
        imgs, targets, paths, shapes = zip(*batch)
        imgs = torch.stack(imgs, 0)
        targets_list = []
        for i, t in enumerate(targets):
            if t.shape[0]:
                # 增加 batch 序号列：(img_idx, cls, cx, cy, w, h)
                t = torch.cat((torch.full((t.shape[0], 1), i), t), 1)
            targets_list.append(t)
        targets = torch.cat(targets_list, 0) if any(t.shape[0] for t in targets_list) else torch.zeros((0, 6))
        return imgs, targets, paths, shapes


class LoadImages:
    """推理图像迭代器：读取目录下全部图片，逐张 letterbox 后转为张量。"""

    def __init__(self, path, img_size=320):
        if os.path.isdir(path):
            files = []
            for ext in ('*.jpg', '*.jpeg', '*.png', '*.bmp'):
                files += glob.glob(os.path.join(path, ext))
            self.files = sorted(files)
        else:
            self.files = [path]
        self.img_size = img_size
        self.count = 0

    def __len__(self):
        return len(self.files)

    def __iter__(self):
        self.count = 0
        return self

    def __next__(self):
        if self.count >= len(self.files):
            raise StopIteration
        path = self.files[self.count]
        img0 = cv2.imread(path)
        if img0 is None:
            self.count += 1
            return self.__next__()
        img, ratio, pad = letterbox(img0, self.img_size, auto=False, stride=32)
        img = img[:, :, ::-1].transpose(2, 0, 1)
        img = np.ascontiguousarray(img)
        img = torch.from_numpy(img).float() / 255.0
        self.count += 1
        return path, img, img0, ratio, pad

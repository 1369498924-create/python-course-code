# -*- coding: utf-8 -*-
"""14.2.1 数据集的读取：继承 torch.utils.data.Dataset 实现 MyDataset。"""
import numpy as np
from PIL import Image
from torch.utils.data import Dataset


class MyDataset(Dataset):
    """帧图片数据集。

    Parameters
    ----------
    img_paths : list[str | Path]
        帧图片路径列表。
    labels : list[int] | None
        标签列表；为 None 时全部填 0（版权检测场景帧本身不带分类标签）。
    transform : callable | None
        torchvision.transforms 图像预处理流水线。
    """

    def __init__(self, img_paths, labels=None, transform=None):
        self.img_paths = list(img_paths)
        if labels is None:
            self.labels = np.zeros(len(self.img_paths), dtype=np.int64)
        else:
            self.labels = np.asarray(labels, dtype=np.int64)
        self.transform = transform

    def __len__(self):
        return len(self.img_paths)

    def __getitem__(self, index):
        # 统一转 RGB，避免灰度图 / 带透明通道图片造成通道数不一致
        img = Image.open(self.img_paths[index]).convert("RGB")
        if self.transform is not None:
            img = self.transform(img)
        return img, int(self.labels[index])

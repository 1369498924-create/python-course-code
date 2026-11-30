import os
import argparse
import json
import pickle
import sys
import time

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
import torch.optim as optim
import torchvision.transforms as transforms
from torch.utils.data import DataLoader, Dataset
from transformers import (ViTConfig, ViTForImageClassification,
                          get_cosine_schedule_with_warmup)
HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "logs")
MODEL_DIR = os.path.join(HERE, "models")

# ★ 用哪个ViT：写成本地路径，完全离线可用
# 这就是原 notebook 想要的那个模型(google/vit-base-patch16-224-in21k),
# 只是从 HuggingFace 官网下载了一份放在本地，不用联网了。
# 想换成联网下载，把这行改成: MODEL_NAME = "google/vit-base-patch16-224-in21k"
MODEL_NAME = "AI-ModelScope/vit-base-patch16-224-in21k"


# ★ 只用这么多张(CPU 上跑 224×224 太慢)
TRAIN_N = 150
TEST_N = 60
EPOCHS = 3
BATCH = 16

CLASSES = ["plane", "car", "bird", "cat", "deer",
           "dog", "frog", "horse", "ship", "truck"]

# ★ 数据集位置：写死在这里，想换地方只改下面这一行
DATA_DIR = r"D:\C++\cnn_demo\data\cifar-10-batches-py"

# =====================================================
# 第 1 步: 加载 CIFAR-10
# =====================================================
def get_data(dir_path, train_n, test_n):
    """读取 CIFAR-10, 只取前 n 张。返回 (训练图,训练标签,测试图, 测试标签)"""
    tr_imgs, tr_labs, te_imgs, te_labs = [], [], [], []
    label_names = []

    for name in sorted(os.listdir(dir_path)):
        p = os.path.join(dir_path, name)
        if not os.path.isfile(p):
            continue
        if name.startswith("data_batch"):
            d = unpickle(p)
            tr_imgs.append(d["data"])
            tr_labs.extend(d["labels"])
        elif name.startswith("test_batch"):
            d = unpickle(p)
            te_imgs.append(d["data"])
            te_labs.extend(d["labels"])
        elif name == "batches.meta":
            label_names = unpickle(p)["label_names"]
HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "logs")
MODEL_DIR = os.path.join(HERE, "models")

def to_hwc(chunks, n):
    # 每张图是 3072 个数 = 3×32×32; reshape 成 (N,32,32,3)
    # 原来写死 reshape((50000,3,32,32)), 改成 -1 自适应
    arr = np.concatenate(chunks)
    arr = arr.reshape(-1, 3, 32, 32).transpose(0, 2, 3, 1)
    return arr[:n]

tr = to_hwc(tr_imgs, train_n)
te = to_hwc(te_imgs, test_n)
return tr, np.array(tr_labs)[:train_n], te, np.array(te_labs)[:test_n], label_names
class Cifar10Dataset(Dataset):
    def __init__(self, images, labels, transform=None):
        self.images = images
        self.labels = labels
        self.transform = transform

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, idx):
        img = self.images[idx]
        if self.transform:
            img = self.transform(img)
        return img, self.labels[idx]

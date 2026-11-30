import gzip
import struct
import numpy as np

import torch
from torch.utils.data import Dataset, DataLoader
import torchvision.transforms as transforms


def read_idx_images(filepath):
    """读取 idx 格式的图像文件（支持 .gz 压缩文件）"""
    with gzip.open(filepath, 'rb') as f:
        magic = struct.unpack('>I', f.read(4))[0]
        num_images = struct.unpack('>I', f.read(4))[0]
        rows = struct.unpack('>I', f.read(4))[0]
        cols = struct.unpack('>I', f.read(4))[0]
        images = np.frombuffer(f.read(), dtype=np.uint8)
        images = images.reshape(num_images, rows, cols)
    return images


def read_idx_labels(filepath):
    """读取 idx 格式标签文件"""
    with gzip.open(filepath, 'rb') as f:
        magic = struct.unpack('>I', f.read(4))[0]
        num_labels = struct.unpack('>I', f.read(4))[0]
        labels = np.frombuffer(f.read(), dtype=np.uint8)
    return labels


# 自定义MNIST数据集类
class MnistDataset(Dataset):
    def __init__(self, img_path, label_path, transform=None):
        self.images = read_idx_images(img_path)
        self.labels = read_idx_labels(label_path)
        self.transform = transform

    def __len__(self):
        # 返回样本总数
        return len(self.images)

    def __getitem__(self, index):
        # 增加 .copy() 消除numpy只读数组警告
        img = self.images[index].copy()
        label = self.labels[index]

        if self.transform:
            img = self.transform(img)
        return img, label


# ===================== 主程序 =====================
if __name__ == "__main__":
    # 训练集文件
    train_img_path = "train-images-idx3-ubyte.gz"
    train_label_path = "train-labels-idx1-ubyte.gz"
    # 测试集文件
    test_img_path = "t10k-images-idx3-ubyte.gz"
    test_label_path = "t10k-labels-idx1-ubyte.gz"

    # 数据预处理：转为张量 + 归一化（MNIST均值方差固定）
    transform = transforms.Compose([
        transforms.ToTensor(),
        transforms.Normalize((0.1307,), (0.3081,))
    ])

    # 构建训练、测试数据集
    train_dataset = MnistDataset(train_img_path, train_label_path, transform=transform)
    test_dataset = MnistDataset(test_img_path, test_label_path, transform=transform)

    # 构建数据加载器
    train_loader = DataLoader(
        dataset=train_dataset,
        batch_size=64,
        shuffle=True
    )
    test_loader = DataLoader(
        dataset=test_dataset,
        batch_size=64,
        shuffle=False
    )

    # 测试读取训练集一个batch
    print("====训练集batch====")
    for imgs, labels in train_loader:
        print("图像batch形状：", imgs.shape)    # [batch, channel, 28,28]
        print("标签batch形状：", labels.shape)
        break

    # 测试读取测试集一个batch
    print("\n====测试集batch====")
    for imgs, labels in test_loader:
        print("图像batch形状：", imgs.shape)
        print("标签batch形状：", labels.shape)
        break

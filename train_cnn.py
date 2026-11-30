# -*- coding: utf-8 -*-
r"""
=========================================================
 CNN 图片三分类  ——  车 / 鸡 / 狗
=========================================================

任务: 给一张照片, 判断它是车(car)、鸡(chicken) 还是狗(dog)。

【数据在哪】
  D:\C++\intelligent\CNN\
      img_data\          训练数据 2852 张
          car\             953 张
          chicken\         923 张
          dog\             976 张
      img_test\          测试数据 214 张
          car\              87 张
          chicken\          58 张
          dog\              69 张

  ★ 这种"一个类别一个文件夹"的结构, PyTorch 有现成的类可以用:
        torchvision.datasets.ImageFolder
    它会自动读文件夹名当类别名, 文件夹里的图片自动打上对应标签。
    不用像 shapes_data 那样手写 labels.txt。

  ★ 原图尺寸乱七八糟(1920x1080、800x800、700x495 都有), 必须统一
    resize 成同样的尺寸才能喂给网络。这里统一成 128x128。

【代码一共 5 步】
    第 1 步  读数据 (ImageFolder)
    第 2 步  划分训练集 / 验证集
    第 3 步  搭 CNN
    第 4 步  训练
    第 5 步  测 img_test + 随机挑 30 张看看

运行(注意要用装了 torch 的那个 python):
    "D:/minicoda/minicoda/envs/IS/python.exe" train_cnn.py
=========================================================
"""

import os
import sys
import time

import torch
import torch.nn as nn
from PIL import ImageFile
from torch.utils.data import DataLoader, Subset
from torchvision import transforms
from torchvision.datasets import ImageFolder

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


# 爬虫抓下来的图经常有几张没下完整, PIL 默认会直接报错中断训练:
#     OSError: image file is truncated (36 bytes not processed)
# 打开这个开关, 让它"能读多少读多少", 而不是整个脚本崩掉。
# 实测这套数据 3064 张里有 4 张是坏的(都在 img_test 里), 不影响大局。
ImageFile.LOAD_TRUNCATED_IMAGES = True


# 图片统一缩放到这个尺寸。太大跑得慢, 太小看不清
IMG_SIZE = 128

# 训练 / 验证的划分比例。从 img_data 里抽 20% 当验证集
VAL_RATIO = 0.2

# ★ 训练轮数。调代码阶段 3 轮够了; 正式训练改成 15~20
EPOCHS = 3

# ★ 只拿前这么多张图来训练。设成 None 就是用全部 2852 张。
#   调代码阶段 100 张就行, 十几秒跑完。
#   ⚠️ 100 张 3 轮是【学不出东西】的, 正确率就在 33% 上下(瞎猜),
#      这只能证明"代码能跑", 不代表代码有问题。想要真成绩:
#          QUICK_N = None, EPOCHS = 15
QUICK_N = 100


# =====================================================================
# 第 1 步: 读数据
# =====================================================================
# ImageFolder 会自动:
#   - 扫描目录下所有子文件夹
#   - 每个子文件夹 = 一个类别, 按文件夹名排序编号
#         car -> 0,  chicken -> 1,  dog -> 2
#   - 把每个图片文件都读成 (图片, 标签) 的形式
#
# transform 是"读图时顺便做的加工", 比如缩放、翻转、转成张量。

def build_transforms():
    """
    训练用的加工 和 测试用的加工 不一样, 为什么?
      训练时: 要"加料"(数据增强) —— 随机翻转/旋转/调色,
              等于人工造出更多样的样本, 防止死记硬背(过拟合)
      测试时: 只能"老老实实" —— 只缩放到统一尺寸, 不能乱动,
              不然测出来的成绩不作数
    """
    train_tf = transforms.Compose([
        transforms.Resize((IMG_SIZE, IMG_SIZE)),   # 统一尺寸
        transforms.RandomHorizontalFlip(),         # 随机左右翻转
        transforms.RandomRotation(10),             # 随机转 ±10 度
        transforms.ColorJitter(0.2, 0.2, 0.2),     # 随机调亮度/对比度/饱和度
        transforms.ToTensor(),                     # 像素 0~255 -> 0~1
    ])

    test_tf = transforms.Compose([
        transforms.Resize((IMG_SIZE, IMG_SIZE)),   # 只统一尺寸, 别的都不做
        transforms.ToTensor(),
    ])

    return train_tf, test_tf


# =====================================================================
# 第 2 步: 划分训练集 / 验证集
# =====================================================================
# img_data 里没有单独的验证集, 所以从里面抽 20% 出来。
#
# ★ 这里有个小坑: 划分出来的"验证集", 用的应该是不加料的 transform。
#   所以建两个 ImageFolder 指向同一个目录, 只是 transform 不同,
#   然后按同一批下标去切 —— 这样能保证两边拿到的图片完全一致。

def build_datasets(train_root, test_root, limit=None):
    train_tf, test_tf = build_transforms()

    full_aug = ImageFolder(train_root, transform=train_tf)   # 加了料的, 给训练用
    full_raw = ImageFolder(train_root, transform=test_tf)    # 没加料的, 给验证用

    n_total = len(full_aug)
    n_val = int(n_total * VAL_RATIO)

    # 打乱下标, 前 n_val 个当验证集, 剩下的当训练集
    g = torch.Generator().manual_seed(0)
    shuffled = torch.randperm(n_total, generator=g).tolist()
    val_idx = shuffled[:n_val]
    train_idx = shuffled[n_val:]

    if limit:                        # 只取这么多张, 调代码阶段用
        train_idx = train_idx[:limit]
        val_idx = val_idx[:max(limit // 4, 8)]

    train_set = Subset(full_aug, train_idx)
    val_set = Subset(full_raw, val_idx)
    test_set = ImageFolder(test_root, transform=test_tf)

    return train_set, val_set, test_set


# =====================================================================
# 第 3 步: 搭 CNN
# =====================================================================
# 结构就是"卷积 -> 池化"重复 4 次, 后面接全连接:
#
#   输入 3 x 128 x 128
#     ↓ 卷积(3->32)   + BN + ReLU + 池化      32 x 64 x 64
#     ↓ 卷积(32->64)  + BN + ReLU + 池化      64 x 32 x 32
#     ↓ 卷积(64->128) + BN + ReLU + 池化      128 x 16 x 16
#     ↓ 卷积(128->128)+ BN + ReLU + 池化      128 x 8 x 8
#     ↓ 全局平均池化                           128 x 1 x 1
#     ↓ 拉直 + Dropout + 全连接
#   3 个分数  (车 / 鸡 / 狗)
#
# 比 simple_cnn.py 多的是:
#   BN        批量归一化, 训练更稳
#   池化 4 次  图从 128 一路缩到 8, 越缩感受的范围越大
#   全局池化   省参数, 也不用写死 fc 的输入尺寸
#   Dropout   随机丢一部分神经元, 防止过拟合

class ConvBlock(nn.Module):
    """一个"卷积块": 卷积 -> BN -> ReLU -> 池化"""

    def __init__(self, in_ch, out_ch):
        super().__init__()
        self.conv = nn.Conv2d(in_ch, out_ch, 3, padding=1, bias=False)
        self.bn = nn.BatchNorm2d(out_ch)
        self.pool = nn.MaxPool2d(2)

    def forward(self, x):
        x = torch.relu(self.bn(self.conv(x)))
        return self.pool(x)


class Net(nn.Module):
    def __init__(self, num_classes=3):
        super().__init__()
        self.block1 = ConvBlock(3, 32)       # 128 -> 64
        self.block2 = ConvBlock(32, 64)      # 64  -> 32
        self.block3 = ConvBlock(64, 128)     # 32  -> 16
        self.block4 = ConvBlock(128, 128)    # 16  -> 8

        self.pool = nn.AdaptiveAvgPool2d(1)  # 每张特征图取平均 -> 1x1
        self.dropout = nn.Dropout(0.3)
        self.fc = nn.Linear(128, num_classes)

    def forward(self, x):
        x = self.block1(x)
        x = self.block2(x)
        x = self.block3(x)
        x = self.block4(x)
        x = self.pool(x)
        x = x.flatten(1)
        x = self.dropout(x)
        return self.fc(x)


# =====================================================================
# 第 4 步: 训练
# =====================================================================

def run_one_epoch(model, loader, optimizer, loss_fn, train_mode):
    """跑一轮。train_mode=True 是训练(要改参数), False 是验证(只看成绩)"""
    model.train(train_mode)              # ★ 有 BN 和 Dropout, 必须切换模式

    total_loss, correct, total = 0.0, 0, 0

    with torch.set_grad_enabled(train_mode):
        for images, labels in loader:
            if train_mode:
                optimizer.zero_grad()

            output = model(images)
            loss = loss_fn(output, labels)

            if train_mode:
                loss.backward()
                optimizer.step()

            total_loss += loss.item()
            correct += (output.argmax(1) == labels).sum().item()
            total += len(labels)

    return total_loss / len(loader), correct / total * 100


def train(model, train_loader, val_loader, epochs):
    loss_fn = nn.CrossEntropyLoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)

    for epoch in range(epochs):
        t0 = time.time()
        tr_loss, tr_acc = run_one_epoch(model, train_loader, optimizer, loss_fn, True)
        va_loss, va_acc = run_one_epoch(model, val_loader, optimizer, loss_fn, False)
        print(f"  第 {epoch + 1:2d} 轮   训练 错误{tr_loss:.3f} 正确率{tr_acc:5.1f}%"
              f"   |   验证 错误{va_loss:.3f} 正确率{va_acc:5.1f}%"
              f"   ({time.time() - t0:.0f}秒)")


# =====================================================================
# 第 5 步: 测试
# =====================================================================

def test(model, loader, class_names):
    """在整个测试集上算总分, 顺便统计每一类的表现"""
    model.eval()
    per_class_correct = {i: 0 for i in range(len(class_names))}
    per_class_total = {i: 0 for i in range(len(class_names))}
    correct, total = 0, 0

    with torch.no_grad():
        for images, labels in loader:
            pred = model(images).argmax(1)
            for p, t in zip(pred.tolist(), labels.tolist()):
                per_class_total[t] += 1
                if p == t:
                    per_class_correct[t] += 1
                    correct += 1
                total += 1

    print(f"\n第5步 考试: 测试 {total} 张, 答对 {correct} 张, "
          f"总正确率 {correct / total * 100:.1f}%")
    print("  分类别:")
    for i, name in enumerate(class_names):
        n, c = per_class_total[i], per_class_correct[i]
        print(f"    {name:9s} {c:3d}/{n:3d}  {c / n * 100:5.1f}%")


# =====================================================================
# 主程序
# =====================================================================

if __name__ == "__main__":
    torch.manual_seed(0)

    # 也可以在命令行临时覆盖, 不用改文件:
    #     python train_cnn.py 900 8      -> 900 张训练图, 跑 8 轮
    #     python train_cnn.py all 15     -> 用全部图片, 跑 15 轮
    if len(sys.argv) > 1:
        QUICK_N = None if sys.argv[1].lower() == "all" else int(sys.argv[1])
    if len(sys.argv) > 2:
        EPOCHS = int(sys.argv[2])

    # ---- 数据位置: 写死在这里, 想换地方只改下面这一行 ----
    DATA_DIR = r"C:\Users\方越\Desktop\智能系统设计与开发"
    train_root = os.path.join(DATA_DIR, "img_data")
    test_root = os.path.join(DATA_DIR, "img_test")

    for d in (train_root, test_root):
        if not os.path.isdir(d):
            print(f"找不到数据目录: {d}")
            sys.exit(1)

    # ---- 第 1+2 步: 数据 ----
    train_set, val_set, test_set = build_datasets(train_root, test_root, limit=QUICK_N)
    class_names = ImageFolder(train_root).classes      # ['car', 'chicken', 'dog']

    print(f"第1步 读数据: {train_root}")
    print(f"  类别(按文件夹名排序): {class_names}")
    print(f"第2步 划分: 训练 {len(train_set)} 张, 验证 {len(val_set)} 张, "
          f"测试 {len(test_set)} 张")
    if QUICK_N:
        print(f"  (调代码模式: 只用了前 {QUICK_N} 张训练图, "
              f"想要好成绩把 QUICK_N 改成 None)")

    # ★ num_workers: 开几个子进程去读图片。
    #   这套图是 1920x1080 的大图, 解码很费时间。开多进程能让"读图"和
    #   "训练"同时进行, 不会 CPU 闲着干等, 全量训练时能快好几倍。
    #   但 Windows 下开子进程本身有开销, 图少的时候反而更慢, 所以按数量定。
    nw = 4 if len(train_set) > 500 else 0
    train_loader = DataLoader(train_set, batch_size=32, shuffle=True, num_workers=nw)
    val_loader = DataLoader(val_set, batch_size=32, num_workers=nw)
    test_loader = DataLoader(test_set, batch_size=32, num_workers=nw)

    # ---- 第 3 步: 建模型 ----
    model = Net()
    n = sum(p.numel() for p in model.parameters())
    print(f"第3步 建模型: 参数量 {n}")

    # ---- 第 4 步: 训练 ----
    print(f"第4步 训练 ({EPOCHS} 轮):")
    train(model, train_loader, val_loader, epochs=EPOCHS)

    # ---- 第 5 步: 考试 ----
    test(model, test_loader, class_names)

    # ---- 从测试集里随机挑 30 张, 一张一张看它答的 ----
    print("\n随机挑 30 张测试图看看:")
    picks = torch.randperm(len(test_set))[:30]
    hit = 0
    for k in picks:
        img, label = test_set[int(k)]
        with torch.no_grad():
            pred = model(img.unsqueeze(0)).argmax(1).item()
        ok = pred == label
        hit += ok
        print(f"  正确答案 {class_names[label]:9s}  模型答 {class_names[pred]:9s}"
              f"   {'对' if ok else '错'}")
    print(f"\n  这 30 张里答对 {hit} 张 ({hit / 30 * 100:.0f}%)")

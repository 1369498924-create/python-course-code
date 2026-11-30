# -*- coding: utf-8 -*-
r"""
=========================================================
 用 ResNet18 做 CIFAR-10 图像分类
=========================================================
 由 ResNetClassify.ipynb 转换而来。原 notebook 里的坑比较多, 一并修掉了:
    1. 原 CELL 3 是"联网下载 CIFAR-10"版, 已删除 —— 改用本地已有的数据
   2. 原 CELL 5 有一行 `import torchvision.models as ResNet, ResNet18_Weights`,
      这是语法错误(不能这么 import 一个类), 运行必报错 —— 已删除。
      那一节讲的是"直接用 torchvision 的预训练 ResNet", 和本脚本主线
      (自定义 ResNet18_cifar10) 是两条路, 只用后者。
   3. 原 CELL 9 在【训练之前】就 load_state_dict 加载了一个还不存在的
      权重文件 `./models/best_resnet18_cifar10.pth`, 会直接 FileNotFoundError
      —— 已删除。
   4. 原代码用 seaborn / sklearn 画图, 那两个包没装 —— 改成纯 matplotlib
   5. plt.show() 会卡住脚本 —— 改成存图片 + 可选弹窗
   6. 数据路径改成自动查找, 在哪个目录运行都能找到

 【数据集】
     数据集路径已修改为：C:\Users\方越\Desktop\智能系统设计与开发\cifar-10-batches-py\cifar-10-batches-py
     ★ 文件夹内必须包含：data_batch_1~5、test_batch、batches.meta

 【流程】
     步骤 1  读数据 (CIFAR-10)
     步骤 2  搭 ResNet18
     步骤 3  定义损失函数和优化器
     步骤 4  训练
     步骤 5  测试 + 可视化

 运行: 使用你的conda环境python.exe运行本脚本
"""
import json
import os
import pickle
import sys
import time

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
import torchvision.transforms as transforms
from torch.utils.data import DataLoader, Dataset

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# ★ 不设这两行, 图里的中文会显示成方块 □□□
plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False

# =====================================================================
# 可调参数
# =====================================================================

EPOCHS = 10               # 训练轮数
BATCH_SIZE = 128
SHOW_FIGURES = "--no-show" not in sys.argv

# MAX_TRAIN = None 使用全部50000张训练样本，符合实验要求
MAX_TRAIN = None

# 抽样的随机种子。固定住, 每次运行抽到的是同一批图, 结果可复现
SPLIT_SEED = 0

# ★ ========== 修改后的数据集路径（指向内层文件夹） ==========
DATA_DIR = r"C:\Users\方越\Desktop\智能系统设计与开发\cifar-10-batches-py\cifar-10-batches-py"

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "logs")
MODEL_DIR = os.path.join(HERE, "models")

CIFAR10_MEAN = (0.4914, 0.4822, 0.4465)
CIFAR10_STD = (0.2023, 0.1994, 0.2010)

CLASS_NAMES = ["plane", "car", "bird", "cat", "deer",
               "dog", "frog", "horse", "ship", "truck"]

# =====================================================================
# 步骤 1: 读数据
# =====================================================================
# CIFAR-10 官方给的是 pickle 格式: 每个 data_batch_N 是一个字典,
# 里面有 'data'(10000x3072 的像素) 和 'labels'(10000 个标签)。
# 像素是 32x32 的彩色图, 但存成了一维, 要 reshape 回去。

def check_data_dir():
    """
    检查数据集在不在。
    """
    if os.path.isdir(DATA_DIR):
        return True
    print("找不到 CIFAR-10 数据!")
    print(f"  预期目录: {DATA_DIR}")
    print()
    print("  该目录下应该有这些文件:")
    print("    data_batch_1 ~ data_batch_5, test_batch, batches.meta")
    return False

def unpickle(file):
    with open(file, "rb") as fo:
        return pickle.load(fo, encoding="latin1")

def get_data(dir_path):
    """读出 (训练图, 测试图, 训练标签, 测试标签, 类别名)"""
    data_train, data_test = [], []
    train_labels, test_labels = [], []
    label_names = []

    for name in sorted(os.listdir(dir_path)):
        full = os.path.join(dir_path, name)
        if not os.path.isfile(full):
            continue
        if "data_batch" in name:
            d = unpickle(full)
            data_train.append(d["data"])
            train_labels.extend(d["labels"])
        elif "test_batch" in name:
            d = unpickle(full)
            data_test.append(d["data"])
            test_labels.extend(d["labels"])
        elif name.endswith(".meta"):
            label_names = unpickle(full)["label_names"]

    # (N, 3072) -> (N, 3, 32, 32) -> (N, 32, 32, 3)  变成 "高 x 宽 x 通道"
    data_train = np.concatenate(data_train).reshape(-1, 3, 32, 32).transpose(0, 2, 3, 1)
    data_test = np.concatenate(data_test).reshape(-1, 3, 32, 32).transpose(0, 2, 3, 1)

    return (data_train, data_test, np.array(train_labels),
            np.array(test_labels), label_names)

class Cifar10Dataset(Dataset):
    """自己包的 CIFAR-10 数据集"""

    def __init__(self, images, labels, transform=None):
        self.images = images
        self.labels = labels
        self.transform = transform

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, idx):
        image = self.images[idx]
        label = self.labels[idx]
        if self.transform:
            image = self.transform(image)
        # transform 里含 ToPILImage
        return image, label

def build_transforms():
    """训练时加数据增强, 测试时只归一化"""
    train_tf = transforms.Compose([
        transforms.ToPILImage(),
        transforms.RandomCrop(32, padding=4),        # 随机裁剪
        transforms.RandomHorizontalFlip(),           # 随机左右翻转
        transforms.ToTensor(),
        transforms.Normalize(CIFAR10_MEAN, CIFAR10_STD),
    ])
    test_tf = transforms.Compose([
        transforms.ToTensor(),
        transforms.Normalize(CIFAR10_MEAN, CIFAR10_STD),
    ])
    return train_tf, test_tf

# =====================================================================
# 步骤 2: 搭 ResNet18
# =====================================================================
# ★ 注意: 标准 ResNet 是给 224x224 的 ImageNet 设计的, 开头是
#   7x7 卷积 + 步长2 + 最大池化, 一上来就把图缩到 1/4。
#   CIFAR-10 只有 32x32, 再那么缩就成了 8x8, 信息丢太多。
#   所以这里做了特化: 开头改成 3x3 卷积 + 步长1, 不做最大池化。

class BasicBlock(nn.Module):
    """一个残差块: 两层 3x3 卷积 + 一条捷径"""
    expansion = 1

    def __init__(self, in_planes, planes, stride=1):
        super(BasicBlock, self).__init__()
        self.conv1 = nn.Conv2d(in_planes, planes, kernel_size=3,
                               stride=stride, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(planes)
        self.conv2 = nn.Conv2d(planes, planes, kernel_size=3,
                               stride=1, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(planes)

        # 捷径: 形状对得上就原样传, 对不上就用 1x1 卷积调
        self.shortcut = nn.Sequential()
        if stride != 1 or in_planes != self.expansion * planes:
            self.shortcut = nn.Sequential(
                nn.Conv2d(in_planes, self.expansion * planes,
                          kernel_size=1, stride=stride, bias=False),
                nn.BatchNorm2d(self.expansion * planes),
            )

    def forward(self, x):
        out = torch.relu(self.bn1(self.conv1(x)))
        out = self.bn2(self.conv2(out))
        out = out + self.shortcut(x)     # ★ 残差: 把捷径加回来
        return torch.relu(out)

class ResNet(nn.Module):
    """CIFAR-10 特化版 ResNet"""

    def __init__(self, block, num_blocks, num_classes=10):
        super(ResNet, self).__init__()
        self.in_planes = 64
        # 特化点: 3x3 卷积 + 步长1, 不像标准版那样一上来就缩 1/4
        self.conv1 = nn.Conv2d(3, 64, kernel_size=3, stride=1, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(64)

        self.layer1 = self._make_layer(block, 64, num_blocks[0], stride=1)
        self.layer2 = self._make_layer(block, 128, num_blocks[1], stride=2)
        self.layer3 = self._make_layer(block, 256, num_blocks[2], stride=2)
        self.layer4 = self._make_layer(block, 512, num_blocks[3], stride=2)

        self.avgpool = nn.AdaptiveAvgPool2d((1, 1))
        self.linear = nn.Linear(512 * block.expansion, num_classes)

    def _make_layer(self, block, planes, num_blocks, stride):
        strides = [stride] + [1] * (num_blocks - 1)   # 只有第一个块降采样
        layers = []
        for s in strides:
            layers.append(block(self.in_planes, planes, s))
            self.in_planes = planes * block.expansion
        return nn.Sequential(*layers)

    def forward(self, x):
        out = torch.relu(self.bn1(self.conv1(x)))
        out = self.layer1(out)
        out = self.layer2(out)
        out = self.layer3(out)
        out = self.layer4(out)
        out = self.avgpool(out)
        out = out.view(out.size(0), -1)
        return self.linear(out)

def ResNet18_cifar10(num_classes=10):
    return ResNet(BasicBlock, [2, 2, 2, 2], num_classes)

# =====================================================================
# 步骤 3: 损失函数 和 优化器
# =====================================================================

def build_criterion_optimizer(model):
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.SGD(model.parameters(), lr=0.01, momentum=0.9,
                          weight_decay=5e-4)
    # 每 5 轮把学习率打个 5 折, 让后期收敛更稳
    scheduler = optim.lr_scheduler.StepLR(optimizer, step_size=5, gamma=0.5)
    return criterion, optimizer, scheduler

# =====================================================================
# 步骤 4: 训练 / 测试
# =====================================================================

def train(model, criterion, optimizer, device, train_loader, epoch, epochs):
    model.train()
    running_loss, correct, total = 0.0, 0, 0

    for batch_idx, (data, target) in enumerate(train_loader):
        inputs, labels = data.to(device), target.to(device)
        optimizer.zero_grad()
        outputs = model(inputs)
        loss = criterion(outputs, labels)
        loss.backward()
        optimizer.step()

        running_loss += loss.item()
        _, predicted = outputs.max(1)
        total += labels.size(0)
        correct += predicted.eq(labels).sum().item()

        if batch_idx % 50 == 0:
            print(f"    第 {epoch + 1}/{epochs} 轮, "
                  f"第 {batch_idx}/{len(train_loader)} 批, "
                  f"当前损失 {loss.item():.4f}")

    return running_loss / len(train_loader), 100.0 * correct / total

def test(model, criterion, device, test_loader):
    model.eval()
    test_loss, correct, total = 0.0, 0, 0
    all_pred, all_true = [], []

    with torch.no_grad():
        for data, target in test_loader:
            inputs, labels = data.to(device), target.to(device)
            outputs = model(inputs)
            test_loss += criterion(outputs, labels).item()
            _, predicted = outputs.max(1)
            total += labels.size(0)
            correct += predicted.eq(labels).sum().item()
            all_pred.extend(predicted.cpu().numpy())
            all_true.extend(labels.cpu().numpy())

    return (test_loss / len(test_loader), 100.0 * correct / total,
            np.array(all_pred), np.array(all_true))

# =====================================================================
# 步骤 5: 可视化
# =====================================================================
# 全用 matplotlib, 不依赖 seaborn / sklearn
def plot_training_curves(train_losses, train_accs, test_losses, test_accs, save_path):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))
    ep = range(1, len(train_losses) + 1)

    ax1.plot(ep, train_losses, "b-", marker="o", label="训练损失")
    ax1.plot(ep, test_losses, "r-", marker="s", label="测试损失")
    ax1.set_xlabel("轮次 (Epoch)")
    ax1.set_ylabel("损失 (Loss)")
    ax1.set_title("训练 / 测试 损失曲线")
    ax1.legend()
    ax1.grid(True, alpha=0.3)

    ax2.plot(ep, train_accs, "b-", marker="o", label="训练正确率")
    ax2.plot(ep, test_accs, "r-", marker="s", label="测试正确率")
    ax2.set_xlabel("轮次 (Epoch)")
    ax2.set_ylabel("正确率 (%)")
    ax2.set_title("训练 / 测试 正确率曲线")
    ax2.legend()
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig(save_path, dpi=150)
    print(f"  图片已保存: {save_path}")
    if SHOW_FIGURES:
        plt.show()
    plt.close(fig)

def plot_confusion_matrix(cm, class_names, save_path):
    """用 matplotlib 画混淆矩阵(不依赖 seaborn)"""
    fig, ax = plt.subplots(figsize=(10, 8))
    im = ax.imshow(cm, cmap="Blues")

    thresh = cm.max() / 2.0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center", fontsize=9,
                    color="white" if cm[i, j] > thresh else "black")

    ax.set_title("混淆矩阵 - ResNet18 on CIFAR-10", fontsize=15, fontweight="bold", pad=15)
    ax.set_xlabel("预测标签 (Predicted)", fontsize=12)
    ax.set_ylabel("真实标签 (True)", fontsize=12)
    ax.set_xticks(range(len(class_names)))
    ax.set_yticks(range(len(class_names)))
    ax.set_xticklabels(class_names, rotation=45, ha="right")
    ax.set_yticklabels(class_names)
    fig.colorbar(im, ax=ax, shrink=0.8)

    acc = np.trace(cm) / np.sum(cm)
    fig.text(0.5, 0.02, f"整体准确率: {acc:.2%}  |  总样本数: {np.sum(cm)}",
             ha="center", fontsize=11, style="italic")

    plt.tight_layout()
    plt.savefig(save_path, dpi=150)
    print(f"  图片已保存: {save_path}")
    if SHOW_FIGURES:
        plt.show()
    plt.close(fig)

def visualize_predictions(images, true_labels, pred_labels, class_names, save_path):
    """挑 10 张测试图看看预测得对不对"""
    fig, axes = plt.subplots(2, 5, figsize=(12, 5))
    axes = axes.flatten()
    for i in range(10):
        axes[i].imshow(images[i].astype(np.float32) / 255.0)
        t, p = true_labels[i], pred_labels[i]
        axes[i].set_title(f"真实: {class_names[t]}\n预测: {class_names[p]}",
                          color="green" if t == p else "red", fontsize=10)
        axes[i].axis("off")
    plt.tight_layout()
    plt.savefig(save_path, dpi=150)
    print(f"  图片已保存: {save_path}")
    if SHOW_FIGURES:
        plt.show()
    plt.close(fig)

# =====================================================================
# 主程序
# =====================================================================

def main():
    torch.manual_seed(0)
    os.makedirs(LOG_DIR, exist_ok=True)
    os.makedirs(MODEL_DIR, exist_ok=True)

    # ---- 检查数据在不在 ----
    if not check_data_dir():
        sys.exit(1)
    print(f"步骤 1  读数据: {DATA_DIR}")

    train_images, test_images, train_labels, test_labels, label_names = get_data(DATA_DIR)
    print(f"  训练集 {len(train_images)} 张, 测试集 {len(test_images)} 张")

    # MAX_TRAIN = None，使用全部训练样本，不抽样
    if MAX_TRAIN and MAX_TRAIN < len(train_images):
        rng = np.random.default_rng(SPLIT_SEED)
        idx = rng.choice(len(train_images), MAX_TRAIN, replace=False)
        train_images = train_images[idx]
        train_labels = train_labels[idx]
        cnt = np.bincount(train_labels, minlength=10)
        print(f"  ⚠️ 从 50000 张里【随机抽了】{MAX_TRAIN} 张训练 "
              f"(改 MAX_TRAIN = None 用全部)")
        print(f"     各类别张数: {list(cnt)}")

    train_tf, test_tf = build_transforms()
    train_dataset = Cifar10Dataset(train_images, train_labels, transform=train_tf)
    test_dataset = Cifar10Dataset(test_images, test_labels, transform=test_tf)
    train_loader = DataLoader(train_dataset, batch_size=BATCH_SIZE,
                              shuffle=True, num_workers=0)
    test_loader = DataLoader(test_dataset, batch_size=BATCH_SIZE,
                             shuffle=False, num_workers=0)

    # ---- 步骤 2: 建模型 ----
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = ResNet18_cifar10(10).to(device)
    n = sum(p.numel() for p in model.parameters())
    print(f"步骤 2  搭网络: ResNet18 (CIFAR-10 特化版), 参数量 {n}, 设备 {device}")

    # ---- 步骤 3 ----
    criterion, optimizer, scheduler = build_criterion_optimizer(model)
    print(f"步骤 3  损失函数 CrossEntropyLoss, 优化器 SGD (lr=0.01)")

    # ---- 步骤 4: 训练 ----
    print(f"步骤 4  训练 {EPOCHS} 轮:")
    train_losses, train_accs, test_losses, test_accs, lrs = [], [], [], [], []
    best_acc = 0.0
    best_path = os.path.join(MODEL_DIR, "best_resnet18_cifar10.pth")

    for epoch in range(EPOCHS):
        t0 = time.time()
        tr_loss, tr_acc = train(model, criterion, optimizer, device,
                                train_loader, epoch, EPOCHS)
        te_loss, te_acc, _, _ = test(model, criterion, device, test_loader)
        scheduler.step()

        train_losses.append(tr_loss)
        train_accs.append(tr_acc)
        test_losses.append(te_loss)
        test_accs.append(te_acc)
        lrs.append(optimizer.param_groups[0]["lr"])

        # 保存最佳模型
        if te_acc > best_acc:
            best_acc = te_acc
            torch.save(model.state_dict(), best_path)

        print(f"  第 {epoch + 1} 轮完成: lr={lrs[-1]:.6f} "
              f"训练损失 {tr_loss:.4f} 正确率 {tr_acc:.2f}% | "
              f"测试损失 {te_loss:.4f} 正确率 {te_acc:.2f}%"
              f"  ({time.time() - t0:.0f}秒)")

    log_file = os.path.join(LOG_DIR, "training_log_resnet18.json")
    with open(log_file, "w", encoding="utf-8") as f:
        json.dump({"train_losses": train_losses, "train_accs": train_accs,
                   "test_losses": test_losses, "test_accs": test_accs,
                   "learn_rate": lrs}, f, indent=4)
    print(f"  训练日志已保存: {log_file}")

    # ---- 步骤 5: 测试 + 可视化 ----
    print("步骤 5  用最佳模型测试:")
    model.load_state_dict(torch.load(best_path))
    model.eval()
    final_loss, final_acc, predictions, labels = test(model, criterion, device, test_loader)
    print(f"  最佳模型测试正确率: {final_acc:.2f}%")

    plot_training_curves(train_losses, train_accs, test_losses, test_accs,
                         os.path.join(LOG_DIR, "training_curves.png"))

    # 混淆矩阵(自己算, 不用 sklearn)
    cm = np.zeros((10, 10), dtype=int)
    for t, p in zip(labels, predictions):
        cm[t, p] += 1
    plot_confusion_matrix(cm, CLASS_NAMES, os.path.join(LOG_DIR, "confusion_matrix.png"))

    # 挑 10 张看看
    idx = np.random.choice(len(test_images), 10, replace=False)
    visualize_predictions(test_images[idx], labels[idx], predictions[idx],
                          CLASS_NAMES, os.path.join(LOG_DIR, "prediction_samples.png"))

    print("\n全部完成。结果在:", LOG_DIR)

if __name__ == "__main__":
    main()

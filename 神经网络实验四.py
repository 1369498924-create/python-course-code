# -*- coding: utf-8 -*-
"""
实验：卷积神经网络LeNet变体与Fashion-MNIST图像分类
内容：
1. 环境与设备检查
2. 数据集准备（Fashion-MNIST）
3. 自定义LeNet变体CNN网络结构
4. 训练与验证循环
5. 训练结果可视化（损失曲线与准确率曲线）
6. 单张图片预测演示
7. 模型保存
说明：使用卷积神经网络LeNet变体完成Fashion-MNIST十类服装图像分类，
掌握卷积层、池化层、激活层的使用，对比MLP理解CNN优势。
"""

import os
import random
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager
import platform
import torch
from torch import nn
import torch.nn.functional as F
from torch.utils.data import DataLoader
from torchvision import transforms, datasets

# 解决OMP libiomp5md.dll重复加载报错
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

# ====== 解决 matplotlib 中文显示问题 ======
_sys_name = platform.system()
if _sys_name == "Windows":
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'SimSun']
elif _sys_name == "Darwin":
    plt.rcParams['font.sans-serif'] = ['PingFang SC', 'Heiti TC', 'Arial Unicode MS']
else:
    plt.rcParams['font.sans-serif'] = ['Noto Sans CJK SC', 'WenQuanYi Micro Hei', 'SimHei']
plt.rcParams['axes.unicode_minus'] = False

# =========================
# 0. 可复现性与输出目录
# =========================
SEED = 42
random.seed(SEED)
torch.manual_seed(SEED)
if torch.cuda.is_available():
    torch.cuda.manual_seed(SEED)

OUTPUT_DIR = Path(__file__).resolve().parent / "outputs_exp_cnn"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def section(title: str):
    """分段打印分割线"""
    print("\n" + "=" * 68)
    print(title)
    print("=" * 68)


# =========================
# 1. 环境与设备检查
# =========================
def check_environment():
    section("1. 环境与设备检查")
    if torch.cuda.is_available():
        print("GPU名称：", torch.cuda.get_device_name(0))
        device = torch.device("cuda")
    else:
        print("当前使用CPU运行；CNN训练CPU速度较慢，建议GPU。")
        device = torch.device("cpu")
    print("当前计算设备：", device)
    return device


# =========================
# 2. 数据集准备（Fashion-MNIST）
# =========================
def load_dataset(batch_size=128, resize=None):
    """
    加载Fashion-MNIST数据集，返回训练集与测试集DataLoader
    """
    section("2. 数据集准备（Fashion-MNIST）")

    transform_list = []
    if resize:
        transform_list.append(transforms.Resize(resize))
    transform_list.append(transforms.ToTensor())
    transform = transforms.Compose(transform_list)

    class_names = ['T恤', '裤子', '套衫', '裙子', '外套',
                   '凉鞋', '汗衫', '运动鞋', '包包', '靴子']

    data_root = Path(__file__).resolve().parent / "dataset" / "FashionMNIST"
    data_root.mkdir(parents=True, exist_ok=True)

    mnist_train = datasets.FashionMNIST(
        root=str(data_root),
        train=True,
        download=True,
        transform=transform,
    )
    mnist_test = datasets.FashionMNIST(
        root=str(data_root),
        train=False,
        download=True,
        transform=transform,
    )

    train_loader = DataLoader(
        mnist_train,
        batch_size=batch_size,
        shuffle=True,
        num_workers=0,
    )
    test_loader = DataLoader(
        mnist_test,
        batch_size=batch_size,
        shuffle=False,
        num_workers=0,
    )

    print("训练集样本数：", len(mnist_train))
    print("测试集样本数：", len(mnist_test))
    print("训练批次数：", len(train_loader))
    print("测试批次数：", len(test_loader))

    batch_images, batch_labels = next(iter(train_loader))
    print("一个batch的图像形状：", batch_images.shape)
    print("一个batch的标签形状：", batch_labels.shape)
    print("前5个样本的标签：", batch_labels[:5].tolist())
    print("前5个样本的类别：", [class_names[i] for i in batch_labels[:5].tolist()])

    return train_loader, test_loader, class_names


# =========================
# 3. 自定义LeNet变体CNN网络结构
# =========================
class LeNetVariant(nn.Module):
    """
    LeNet变体CNN，适配FashionMNIST输入 1×28×28
    结构：
    Conv1(1→6, 5×5) → ReLU → MaxPool
    Conv2(6→16, 5×5) → ReLU → MaxPool
    Flatten
    FC1(256 → 120) → ReLU + Dropout
    FC2(120 → 84)  → ReLU + Dropout
    FC3(84  → 10)
    """

    def __init__(self):
        super().__init__()
        # 卷积层
        self.conv1 = nn.Conv2d(in_channels=1, out_channels=6, kernel_size=5, padding=2)
        self.conv2 = nn.Conv2d(in_channels=6, out_channels=16, kernel_size=5)
        # 池化层
        self.pool = nn.MaxPool2d(kernel_size=2, stride=2)
        # 全连接层
        self.fc1 = nn.Linear(16 * 5 * 5, 120)
        self.fc2 = nn.Linear(120, 84)
        self.fc3 = nn.Linear(84, 10)

        self.dropout = nn.Dropout(p=0.2)

    def forward(self, x):
        # [B,1,28,28]
        x = self.pool(F.relu(self.conv1(x)))  # B,6,14,14
        x = self.pool(F.relu(self.conv2(x)))  # B,16,5,5
        x = x.view(x.shape[0], -1)
        x = self.dropout(F.relu(self.fc1(x)))
        x = self.dropout(F.relu(self.fc2(x)))
        x = self.fc3(x)
        return x


def build_model(device):
    """构建模型、打印网络结构与参数量"""
    section("3. 自定义LeNet变体CNN网络结构")
    model = LeNetVariant().to(device)
    print("网络结构：")
    print(model)

    total_params = sum(p.numel() for p in model.parameters())
    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"\n总参数量：{total_params:,}")
    print(f"可训练参数量：{trainable_params:,}")
    return model


# =========================
# 4. 训练与验证循环
# =========================
def train_one_epoch(model, dataloader, loss_fn, optimizer, device):
    model.train()
    total_loss = 0.0
    total_correct = 0
    total_samples = 0

    for images, labels in dataloader:
        images = images.to(device)
        labels = labels.to(device)

        optimizer.zero_grad()
        pred = model(images)
        loss = loss_fn(pred, labels)
        loss.backward()
        optimizer.step()

        total_loss += loss.item() * images.size(0)
        pred_classes = torch.argmax(pred, dim=1)
        total_correct += (pred_classes == labels).sum().item()
        total_samples += images.size(0)

        if not torch.isfinite(loss):
            print("WARNING: non-finite loss, ending training ", loss.item())
            break

    avg_loss = total_loss / total_samples
    avg_acc = total_correct / total_samples
    return avg_loss, avg_acc


def validate(model, dataloader, loss_fn, device):
    model.eval()
    total_loss = 0.0
    total_correct = 0
    total_samples = 0

    with torch.no_grad():
        for images, labels in dataloader:
            images = images.to(device)
            labels = labels.to(device)
            pred = model(images)
            loss = loss_fn(pred, labels)

            total_loss += loss.item() * images.size(0)
            pred_classes = torch.argmax(pred, dim=1)
            total_correct += (pred_classes == labels).sum().item()
            total_samples += images.size(0)

    avg_loss = total_loss / total_samples
    avg_acc = total_correct / total_samples
    return avg_loss, avg_acc


def train_model(model, train_loader, test_loader, device):
    section("4. 训练与验证循环")
    loss_fn = nn.CrossEntropyLoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=0.001)

    epochs = 15
    train_losses = []
    test_losses = []
    train_accs = []
    test_accs = []

    print(f"训练轮数：{epochs}")
    print(f"优化器：Adam，学习率：0.001")
    print(f"损失函数：CrossEntropyLoss")
    print("-" * 68)

    for epoch in range(1, epochs + 1):
        train_loss, train_acc = train_one_epoch(model, train_loader, loss_fn, optimizer, device)
        test_loss, test_acc = validate(model, test_loader, loss_fn, device)

        train_losses.append(train_loss)
        test_losses.append(test_loss)
        train_accs.append(train_acc)
        test_accs.append(test_acc)

        print(
            f"Epoch {epoch:02d}/{epochs} | "
            f"Train Loss: {train_loss:.4f}  Acc: {train_acc:.4f} | "
            f"Test  Loss: {test_loss:.4f}  Acc: {test_acc:.4f}"
        )
    return model, train_losses, test_losses, train_accs, test_accs


# =========================
# 5. 训练结果可视化
# =========================
def save_results(train_losses, test_losses, train_accs, test_accs):
    section("5. 训练结果可视化")

    # 损失曲线
    plt.figure(figsize=(7, 4.5))
    plt.plot(range(1, len(train_losses) + 1), train_losses,
             marker='o', markersize=3, label="Train Loss")
    plt.plot(range(1, len(test_losses) + 1), test_losses,
             marker='s', markersize=3, label="Test Loss")
    plt.xlabel("Epoch")
    plt.ylabel("CrossEntropy Loss")
    plt.title("Training and Test Loss (LeNet-CNN)")
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    loss_path = OUTPUT_DIR / "loss_curve.png"
    plt.savefig(loss_path, dpi=180)
    plt.close()

    # 准确率曲线
    plt.figure(figsize=(7, 4.5))
    plt.plot(range(1, len(train_accs) + 1), train_accs,
             marker='o', markersize=3, label="Train Accuracy")
    plt.plot(range(1, len(test_accs) + 1), test_accs,
             marker='s', markersize=3, label="Test Accuracy")
    plt.xlabel("Epoch")
    plt.ylabel("Accuracy")
    plt.title("Training and Test Accuracy (LeNet-CNN)")
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    acc_path = OUTPUT_DIR / "accuracy_curve.png"
    plt.savefig(acc_path, dpi=180)
    plt.close()

    print("损失曲线已保存：", loss_path)
    print("准确率曲线已保存：", acc_path)


# =========================
# 6. 单张图片预测演示
# =========================
def predict_single_image(model, test_loader, class_names, device):
    section("6. 单张图片预测演示")
    model.eval()

    dataiter = iter(test_loader)
    images, labels = next(dataiter)

    img_tensor = images[0]
    true_label = labels[0].item()

    plt.figure(figsize=(4, 4))
    plt.imshow(img_tensor.squeeze().numpy(), cmap="gray")
    plt.title(f"True: {class_names[true_label]}")
    plt.axis("off")
    plt.tight_layout()
    img_path = OUTPUT_DIR / "sample_prediction.png"
    plt.savefig(img_path, dpi=180)
    plt.close()

    with torch.no_grad():
        output = model(img_tensor.unsqueeze(0).to(device))
        output = output.squeeze(0)
        probs = torch.softmax(output, dim=0)
        pred_idx = torch.argmax(probs).item()

    print(f"真实标签：{class_names[true_label]}（{true_label}）")
    print(f"预测结果：{class_names[pred_idx]}（{pred_idx}）")
    print(f"预测概率：{probs[pred_idx].item() * 100:.2f}%")
    print("\n各类别概率分布：")
    for i, name in enumerate(class_names):
        print(f"  {name:4s}: {probs[i].item() * 100:6.2f}%")
    print("\n预测示例图已保存：", img_path)


# =========================
# 7. 模型保存
# =========================
def save_model(model):
    section("7. 模型保存")
    model_path = OUTPUT_DIR / "lenet_fashion_mnist.pth"
    torch.save(model.state_dict(), model_path)
    print("模型权重已保存：", model_path)
    print("（使用 model.load_state_dict(torch.load(path)) 即可加载）")


# =========================
# 8. 主程序
# =========================
def main():
    device = check_environment()
    train_loader, test_loader, class_names = load_dataset(batch_size=128)
    model = build_model(device)
    model, train_losses, test_losses, train_accs, test_accs = train_model(
        model, train_loader, test_loader, device
    )
    save_results(train_losses, test_losses, train_accs, test_accs)
    predict_single_image(model, test_loader, class_names, device)
    save_model(model)

    section("实验完成")
    print("请重点回答以下问题：")
    print("1. CNN相比之前MLP有什么优势？卷积、池化层各自作用是什么？")
    print("2. 为什么LeNet里卷积核是5×5，padding设置为2？特征图尺寸如何计算？")
    print("3. 对比MLP与CNN的参数量、最终测试准确率，分析差异原因。")
    print("4. 观察损失曲线，是否存在过拟合？可以怎么优化（增加数据增强、调整dropout、BN层等）？")
    print("5. 尝试修改卷积核数量、学习率、epoch，观察准确率变化。")


if __name__ == "__main__":
    main()
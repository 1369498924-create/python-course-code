# -*- coding: utf-8 -*-
"""
实验2：多层感知机（MLP）与Fashion-MNIST图像分类
完整实现代码

内容：
1. 环境与设备检查
2. 数据集准备（Fashion-MNIST）
3. 自定义MLP网络结构
4. 训练与验证循环
5. 训练结果可视化（损失曲线与准确率曲线）
6. 单张图片预测演示
7. 模型保存

说明：本实验在实验1的基础上，使用多层感知机（MLP）完成Fashion-MNIST
十类服装图像分类任务，重点掌握分类任务的网络设计、损失函数选择、
准确率计算以及Dropout正则化的使用。
"""

import os                                       #导入操作系统模块，解决OMP libiomp5md.dll重复加载报错
import random
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager             #导入字体管理器（方便后续扩展字体配置）
import platform                                 #导入平台模块，用来判断当前操作系统（Windows/macOS/Linux），解决中文显示问题
import torch
from torch import nn
import torch.nn.functional as F                 #神经网络的函数式接口，如 F.relu（ReLU 激活函数）
from torch.utils.data import DataLoader
#视觉工具库，transforms 做数据预处理（转Tensor、Resize等），datasets 提供现成的数据集（FashionMNIST），注意与实验1的区别
from torchvision import transforms, datasets

# 解决OMP libiomp5md.dll（OpenMP 库）重复加载报错问题（若没有此问题，可忽略）
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

# ====== 解决 matplotlib 中文显示问题 ======
# matplotlib 默认字体不包含中文字形，画含中文的图（标题、标签等）会出现方框或报警告
# 这里根据操作系统自动选择系统已有的中文字体
_sys_name = platform.system()
if _sys_name == "Windows":
    # Windows：微软雅黑 / 黑体 / 宋体
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'SimSun']
elif _sys_name == "Darwin":
    # macOS：苹方 / 黑体
    plt.rcParams['font.sans-serif'] = ['PingFang SC', 'Heiti TC', 'Arial Unicode MS']
else:
    # Linux：Noto / 文泉驿
    plt.rcParams['font.sans-serif'] = ['Noto Sans CJK SC', 'WenQuanYi Micro Hei', 'SimHei']
# 解决负号 '-' 显示为方块的问题
plt.rcParams['axes.unicode_minus'] = False

# =========================
# 0. 可复现性与输出目录
# =========================
SEED = 42                                # 固定随机数种子，保证每次运行结果一致，实验可复现
random.seed(SEED)
torch.manual_seed(SEED)                  # PyTorch CPU 张量随机种子
if torch.cuda.is_available():
    torch.cuda.manual_seed(SEED)         # GPU 随机种子（有GPU时生效）

# 自动创建 outputs 输出文件夹，所有保存结果统一放在这里
OUTPUT_DIR = Path(__file__).resolve().parent / "outputs_exp2"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
# parents=True：自动创建所有上级不存在的父文件夹
# exist_ok=True：文件夹已存在时不报错


def section(title: str):
    """section工具函数：打印分割线，控制台输出分段，方便查看实验输出"""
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
        device = torch.device("cuda")                       # 统一设备对象
    else:
        print("当前使用CPU运行；本实验无需GPU也可完成。")
        device = torch.device("cpu")
    print("当前计算设备：", device)
    return device                                           # 传给后面所有函数，全程统一设备


# =========================
# 2. 数据集准备（Fashion-MNIST）
# =========================
def load_dataset(batch_size=256, resize=None):
    """
    加载Fashion-MNIST数据集，返回训练集与测试集的DataLoader。

    参数：
        batch_size: 每个批次的样本数量
        resize:     若提供整数，则将图片resize到该尺寸（默认为None，保持原始28x28）
    返回：
        train_loader: 训练集数据加载器
        test_loader:  测试集数据加载器
        class_names:  类别名称列表
    """
    section("2. 数据集准备（Fashion-MNIST）")

    # 数据预处理：先转成Tensor（自动归一化到[0,1]）
    # 若需要resize，则在ToTensor之前插入Resize操作
    transform_list = []
    if resize:                                            # 如果 resize 参数不是 None/0/空
        transform_list.append(transforms.Resize(resize))  # 就往列表里加一个 Resize 变换
    transform_list.append(transforms.ToTensor())          #把图片转成 Tensor，同时像素值自动从 [0,255] 缩放到 [0,1]
    transform = transforms.Compose(transform_list)           # Compose 把列表里的所有变换‌按顺序组合‌成一个整体

    # Fashion-MNIST 类别名称（与数据集中标签顺序对应）
    class_names = ['T恤', '裤子', '套衫', '裙子', '外套',
                   '凉鞋', '汗衫', '运动鞋', '包包', '靴子']  #Fashion-MNIST 的 10 个类别中文名，索引 0~9 分别对应这 10 类

    # 数据集存放路径（自动创建dataset文件夹）
    data_root = Path(__file__).resolve().parent / "dataset" / "FashionMNIST"
    data_root.mkdir(parents=True, exist_ok=True)

    # 训练集（train=True）
    mnist_train = datasets.FashionMNIST(
        root=str(data_root),                                  #指定数据集保存位置
        train=True,
        download=True,                                       # 本地没有就自动下载
        transform=transform,                                #前面定义好的数据变换操作对象，直接作用在原始图像上
    )
    # 测试集（train=False）
    mnist_test = datasets.FashionMNIST(
        root=str(data_root),
        train=False,                                         #train=False 表示是测试集
        download=True,
        transform=transform,
    )

    # 构建DataLoader
    train_loader = DataLoader(
        mnist_train,
        batch_size=batch_size,
        shuffle=True,                  # 训练集打乱顺序，增强泛化能力
        num_workers=0,                 # Windows下建议设为0（关闭多进程），避免报错
    )
    test_loader = DataLoader(
        mnist_test,
        batch_size=batch_size,
        shuffle=False,                 # 测试集不需要打乱
        num_workers=0,
    )

    # 打印数据集基本信息
    print("训练集样本数：", len(mnist_train))
    print("测试集样本数：", len(mnist_test))
    print("训练批次数：", len(train_loader))
    print("测试批次数：", len(test_loader))

    # 查看一个batch的形状
    batch_images, batch_labels = next(iter(train_loader))
    print("一个batch的图像形状：", batch_images.shape)   # [batch_size, 1, 28, 28]
    print("一个batch的标签形状：", batch_labels.shape)   # [batch_size]
    print("前5个样本的标签：", batch_labels[:5].tolist())                             #将前5个样本的标签张量转换为列表
    print("前5个样本的类别：", [class_names[i] for i in batch_labels[:5].tolist()])

    return train_loader, test_loader, class_names


# =========================
# 3. 自定义MLP网络结构
# =========================
class MyNet(nn.Module):
    """
    四层全连接的多层感知机（MLP），用于Fashion-MNIST十分类。

    结构：输入784维 -> 256 -> 128 -> 64 -> 输出10维
    每层（除输出层）后接ReLU激活与Dropout正则化。
    """

    def __init__(self):
        super().__init__()
        # 四层全连接层（Linear = 线性变换 = 全连接层）
        self.fc1 = nn.Linear(784, 256)    # 输入784维（28x28图片展开），输出256维
        self.fc2 = nn.Linear(256, 128)    # 第二层：256 -> 128
        self.fc3 = nn.Linear(128, 64)     # 第三层：128 -> 64
        self.fc4 = nn.Linear(64, 10)      # 输出层：64 -> 10（对应10个类别）

        # Dropout：训练时随机"掐死"20%的神经元，防止过拟合
        # 验证/测试时自动失效（需要配合model.eval()）
        self.dropout = nn.Dropout(p=0.2)

    def forward(self, x):
        """前向传播：定义数据从输入到输出的计算路径"""
        # 将图片展平：[batch, 1, 28, 28] -> [batch, 784]
        # view相当于reshape，-1表示自动推断该维度大小，x.shape[0]返回第 0 维的大小，即batch的值
        x = x.view(x.shape[0], -1)

        # 三个隐藏层：线性变换 -> ReLU激活 -> Dropout
        x = self.dropout(F.relu(self.fc1(x)))
        x = self.dropout(F.relu(self.fc2(x)))
        x = self.dropout(F.relu(self.fc3(x)))

        # 输出层：不需要Dropout，也不需要Softmax
        # 因为CrossEntropyLoss内部已经包含Softmax
        x = self.fc4(x)

        return x


def build_model(device):
    """构建模型并打印结构信息"""
    section("3. 自定义MLP网络结构")

    model = MyNet().to(device)                 # 实例化网络并搬到指定设备
    print("网络结构：")
    print(model)

    # 统计参数量
    total_params = sum(p.numel() for p in model.parameters())
    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"\n总参数量：{total_params:,}")
    print(f"可训练参数量：{trainable_params:,}")

    return model


# =========================
# 4. 训练与验证循环
# =========================
def train_one_epoch(model, dataloader, loss_fn, optimizer, device):
    """遍历全部训练集一次，返回平均损失与平均准确率"""
    model.train()                              # 训练模式：启用Dropout、BatchNorm等训练专用层
    total_loss = 0.0                           # 累计损失
    total_correct = 0                          # 累计预测正确的样本数
    total_samples = 0                          # 累计样本总数

    for images, labels in dataloader:
        images = images.to(device)
        labels = labels.to(device)

        # (1) 清空上一批次累积的梯度
        optimizer.zero_grad()

        # (2) 前向传播
        pred = model(images)

        # (3) 计算损失
        loss = loss_fn(pred, labels)

        # (4) 反向传播，计算梯度
        loss.backward()

        # (5) 根据梯度更新参数
        optimizer.step()

        # 统计损失与准确率
        total_loss += loss.item() * images.size(0)         # loss是batch平均损失，乘样本数得该批次总损失
        pred_classes = torch.argmax(pred, dim=1)           # 取概率最大的类别作为预测结果
        total_correct += (pred_classes == labels).sum().item()
        total_samples += images.size(0)

        # 检测loss是否发散（NaN或无穷大），是就提前终止
        if not torch.isfinite(loss):
            print("WARNING: non-finite loss, ending training ", loss.item())
            break

    avg_loss = total_loss / total_samples
    avg_acc = total_correct / total_samples
    return avg_loss, avg_acc


def validate(model, dataloader, loss_fn, device):
    """在验证/测试集上评估模型，返回平均损失与平均准确率"""
    model.eval()                               # 评估模式：关闭Dropout、BatchNorm冻结
    total_loss = 0.0
    total_correct = 0
    total_samples = 0

    # 验证阶段不需要计算梯度，节省显存、加速运算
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
    """完整训练流程，训练多个epoch并记录每轮指标"""
    section("4. 训练与验证循环")

    # 损失函数：交叉熵损失（适合多分类任务，内部已含Softmax）
    loss_fn = nn.CrossEntropyLoss()

    # 优化器：Adam自适应学习率优化器，Adam 自适应调整学习率比SGD更快收敛
    optimizer = torch.optim.Adam(model.parameters(), lr=0.001)

    epochs = 15                                # 训练15轮
    train_losses = []
    test_losses = []
    train_accs = []
    test_accs = []

    print(f"训练轮数：{epochs}")
    print(f"优化器：Adam，学习率：0.001")
    print(f"损失函数：CrossEntropyLoss")
    print("-" * 68)

    for epoch in range(1, epochs + 1):
        # 训练一个epoch
        train_loss, train_acc = train_one_epoch(
            model, train_loader, loss_fn, optimizer, device
        )
        # 在测试集上评估
        test_loss, test_acc = validate(model, test_loader, loss_fn, device)

        # 记录指标
        train_losses.append(train_loss)
        test_losses.append(test_loss)
        train_accs.append(train_acc)
        test_accs.append(test_acc)

        # 打印每轮结果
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
    """绘制损失曲线与准确率曲线，保存为图片文件"""
    section("5. 训练结果可视化")

    # --- 损失曲线 ---
    plt.figure(figsize=(7, 4.5))
    plt.plot(range(1, len(train_losses) + 1), train_losses,
             marker='o', markersize=3, label="Train Loss")
    plt.plot(range(1, len(test_losses) + 1), test_losses,
             marker='s', markersize=3, label="Test Loss")
    plt.xlabel("Epoch")
    plt.ylabel("CrossEntropy Loss")
    plt.title("Training and Test Loss")
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()                         # 自动调整布局，防止文字重叠
    loss_path = OUTPUT_DIR / "loss_curve.png"
    plt.savefig(loss_path, dpi=180)            # 保存图片，dpi=180保证清晰度
    plt.close()                                # 关闭画布，释放内存

    # --- 准确率曲线 ---
    plt.figure(figsize=(7, 4.5))
    plt.plot(range(1, len(train_accs) + 1), train_accs,
             marker='o', markersize=3, label="Train Accuracy")
    plt.plot(range(1, len(test_accs) + 1), test_accs,
             marker='s', markersize=3, label="Test Accuracy")
    plt.xlabel("Epoch")
    plt.ylabel("Accuracy")
    plt.title("Training and Test Accuracy")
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
    """从测试集中取一张图片，用训练好的模型预测其类别"""
    section("6. 单张图片预测演示")

    model.eval()

    # 从测试集取一个batch
    dataiter = iter(test_loader)
    images, labels = next(dataiter)

    # 取第一张图片
    img_tensor = images[0]                     # [1, 28, 28]
    true_label = labels[0].item()

    # 将图片保存为文件
    plt.figure(figsize=(4, 4))
    plt.imshow(img_tensor.squeeze().numpy(), cmap="gray")   #
    plt.title(f"True: {class_names[true_label]}")
    plt.axis("off")
    plt.tight_layout()
    img_path = OUTPUT_DIR / "sample_prediction.png"
    plt.savefig(img_path, dpi=180)
    plt.close()

    # 送入模型预测
    with torch.no_grad():
        output = model(img_tensor.unsqueeze(0).to(device))  # 增加batch维，搬到设备
        output = output.squeeze(0)                          # 去掉batch维
        probs = torch.softmax(output, dim=0)                # 转为概率分布
        pred_idx = torch.argmax(probs).item()               # 取概率最大的类别索引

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
    """保存模型权重到文件"""
    section("7. 模型保存")

    model_path = OUTPUT_DIR / "mlp_fashion_mnist.pth"
    torch.save(model.state_dict(), model_path)            #保存模型的‌权重字典‌（只存参数值，不存网络结构）
    print("模型权重已保存：", model_path)
    print("（使用 model.load_state_dict(torch.load(path)) 即可加载）")


# =========================
# 8. 主程序
# =========================
def main():
    # 1. 环境检查
    device = check_environment()

    # 2. 加载数据集
    train_loader, test_loader, class_names = load_dataset(batch_size=256)

    # 3. 构建模型
    model = build_model(device)

    # 4. 训练
    model, train_losses, test_losses, train_accs, test_accs = train_model(
        model, train_loader, test_loader, device
    )

    # 5. 可视化结果
    save_results(train_losses, test_losses, train_accs, test_accs)

    # 6. 单图预测演示
    predict_single_image(model, test_loader, class_names, device)

    # 7. 保存模型
    save_model(model)

    # 实验完成 & 思考题
    section("实验完成")
    print("请重点回答以下问题：")
    print("1. 为什么分类任务使用CrossEntropyLoss而不是MSELoss？")
    print("2. Dropout是如何防止过拟合的？训练和测试时有什么不同？")
    print("3. 输出层为什么不需要手动加Softmax？")
    print("4. 观察训练曲线与测试曲线，是否存在过拟合？如何改进？")
    print("5. 尝试修改网络结构（层数、隐藏单元数、Dropout概率），观察准确率变化。")


if __name__ == "__main__":
    main()

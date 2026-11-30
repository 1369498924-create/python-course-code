import torch
from torch import nn
from torch.utils.data import Dataset, DataLoader, random_split
from pathlib import Path
import matplotlib.pyplot as plt
import random

SEED = 42  #固定随机数，保证每次运行代码产生的随机噪声、随机划分数据集结果完全一样，实验可复现
random.seed(SEED)
torch.manual_seed(SEED)  # pytorch CPU 张量随机种子，GPU还需要额外cuda种子
torch.cuda.manual_seed(SEED)

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "outputs" #获取当前脚本的绝对路径，自动创建outputs文件夹
OUTPUT_DIR.mkdir(parents=True, exist_ok=True) # parents=True自动创建所有上级不存在的父文件夹，不管单层还是多层，建议固定写法；exist_ok=True 文件夹存在就不报错

def section(title: str):
    print("\n"+"=" * 68)
    print(title)
    print("=" * 68)

# ==============================
# 1. 环境与设备检查
# ==============================
def check_environment():
    section("1. 环境与设备检查")
    print("PyTorch版本: ", torch.__version__)
    print("CUDA是否可用: ", torch.cuda.is_available())
    #判断电脑能不能用GPU
    if torch.cuda.is_available():
        print("GPU名称: ", torch.cuda.get_device_name(0))
        device = torch.device("cuda")                    #统一设备对象
    else:
        print("当前使用CPU运行；本实验无需GPU也可完成。")
        device = torch.device("cpu")
    print("当前计算设备: ", device)
    return device                                        #传给后面所有函数，全程统一设备

# ==============================
# 2. Tensor基础操作（仅部分，其他可参考PPT）
# ==============================
def tensor_basics(device):
    section("2. Tensor基础操作")
    # 2.1 创建Tensor
    a = torch.tensor([[1.0, 2.0], [3.0, 4.0]])
    b = torch.ones((2, 2))
    c = torch.arange(0, 6).reshape(2, 3)
    r = torch.randn(2, 3)

    print("a =\n", a)
    print("b =\n", b)
    print("c =\n", c)
    print("随机Tensor r =\n", r)
    print("a.shape =", a.shape, "a.dtype =", a.dtype)
    print("a.device =", a.device)

    # 2.2 基本运算
    print("\na + b =\n", a + b)
    print("a * b（逐元素乘）=\n", a * b)
    print("a @ b（矩阵乘）=\n", a @ b)
    print("a.mean() =", a.mean().item())
    print("a.max() =", a.max().item())

    # 2.3 索引与切片
    print("\na[0, 1] =", a[0, 1].item())
    print("a[:, 0] =", a[:, 0])

    # 2.4 形状变换
    d = torch.arange(12)
    print("\n原始d.shape =", d.shape)
    d2 = d.reshape(3, 4)
    print("reshape后d2.shape =", d2.shape)
    print(d2)

    # 设备迁移演示
    a_dev = a.to(device)
    print("\n迁移到目标设备后 a_dev.device =", a_dev.device)
    print("【属性解释】")
    print("shape：张量每个维度的大小，描述张量的形状")
    print("dtype：张量内部元素的数据类型，如float32、int64")
    print("device：张量存储所在设备，cpu或者cuda(gpu)")

# ==============================
# 3. Autograd与计算图
# ==============================
def autograd_demo():
    section("3. Autograd与计算图")
    # 目标函数：y = x^2 + 3x + 1
    # 理论导数：dy/dx = 2x + 3；当x=2时，dy/dx=7
    x = torch.tensor(data=2.0, requires_grad=True)    # requires_grad=True 标记张量需要计算梯度
    y = x ** 2 + 3 * x + 1

    print("x =", x.item())
    print("y = x^2 + 3x + 1 =", y.item())
    print("y.grad_fn =", y.grad_fn)                   #反向求导函数，记录y是通过哪种运算得到的

    y.backward()                                     #回溯计算图、链式求导
    print("PyTorch自动求得 dy/dx =", x.grad.item())
    print("理论结果 dy/dx = 2x + 3 =", 2 * x.item() + 3)

    # 梯度累积演示
    z = x ** 2
    z.backward()
    print("再次backward后x.grad =", x.grad.item(), "(注意：梯度默认累积)")  # .grad 保存算出来的梯度数值

    # 梯度清零
    x.grad.zero_()
    print("执行x.grad.zero_()后x.grad =", x.grad.item())                 #训练循环每轮必须手动清零梯度

    # no_grad演示
    with torch.no_grad():                             #上下文管理器：关闭计算图，不记录梯度，用于推理/验证，节省显存、加速
        y_eval = x ** 2 + 3 * x + 1
    print("torch.no_grad()中y_eval.requires_grad =", y_eval.requires_grad)

# ==============================
# 4. Dataset 与 DataLoader
# ==============================
class LinearRegressionDataset(Dataset):
    def __init__(self, n_samples=240):
        self.x = torch.linspace(-3, 3, n_samples).unsqueeze(1)
        self.y = 3 * self.x + 2 + 0.6 * torch.randn(n_samples, 1)

    def __len__(self):
        return len(self.x)

    def __getitem__(self, index):
        return self.x[index], self.y[index]

def dataset_demo():
    section("4. Dataset与DataLoader")
    dataset = LinearRegressionDataset(n_samples=240)
    train_set, val_set = random_split(dataset, [192, 48])

    train_loader = DataLoader(
        train_set,
        batch_size=32,        #每个批次32个样本
        shuffle=True,        #打乱样本顺序
        num_workers=0        # windows 下建议0，只用主进程加载数据，避免报错
    )
    val_loader = DataLoader(
        val_set,
        batch_size=32,
        shuffle=False,
        num_workers=0
    )

    print("总样本数：", len(dataset))
    print("训练集样本数：", len(train_set))
    print("验证集样本数：", len(val_set))
    print("训练批次：", len(train_loader))
    print("验证批次：", len(val_loader))

    # 取出一个batch查看输入输出shape
    batch_x, batch_y = next(iter(train_loader))
    print("\n一个batch输入 batch_x.shape =", batch_x.shape)
    print("一个batch标签 batch_y.shape =", batch_y.shape)
    return train_loader, val_loader, dataset

# ==============================
# 5. 最小线性模型训练与验证循环
# ==============================
def train_model(train_loader, val_loader, dataset, device):
    section("5. 线性模型训练验证循环")
    model = nn.Linear(1, 1).to(device)
    loss_fn = nn.MSELoss()
    optimizer = torch.optim.SGD(model.parameters(), lr=0.05)

    epochs = 40
    train_loss_list = []
    val_loss_list = []

    for epoch in range(epochs):
        model.train()
        total_train_loss = 0.0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            pred = model(x)
            loss = loss_fn(pred, y)
            loss.backward()
            optimizer.step()
            total_train_loss += loss.item()
        avg_train_loss = total_train_loss / len(train_loader)
        train_loss_list.append(avg_train_loss)

        model.eval()
        total_val_loss = 0.0
        with torch.no_grad():
            for x, y in val_loader:
                x, y = x.to(device), y.to(device)
                pred = model(x)
                loss = loss_fn(pred, y)
                total_val_loss += loss.item()
        avg_val_loss = total_val_loss / len(val_loader)
        val_loss_list.append(avg_val_loss)

        if (epoch+1) % 5 == 0:
            print(f"Epoch [{epoch+1:2d}/{epochs}] | Train Loss: {avg_train_loss:.4f} | Val Loss: {avg_val_loss:.4f}")

    w = model.weight.item()
    b = model.bias.item()
    print(f"\n训练结束，模型参数 weight = {w:.4f}（理论值3），bias = {b:.4f}（理论值2）")

    # 损失曲线图
    plt.figure(figsize=(10,6))
    plt.plot(train_loss_list, label="Train Loss", color="#1f77b4", linewidth=2)
    plt.plot(val_loss_list, label="Validation Loss", color="#ff7f0e", linewidth=2)
    plt.title("Training and Validation Loss", fontsize=20)
    plt.xlabel("Epoch", fontsize=16)
    plt.ylabel("MSE Loss", fontsize=16)
    plt.legend(fontsize=14)
    plt.grid(False)
    plt.savefig(OUTPUT_DIR / "loss_curve.png", dpi=300, bbox_inches="tight")
    plt.show()

    # 拟合散点图
    plt.figure(figsize=(10,6))
    all_x = dataset.x.to(device)
    all_y = dataset.y.to(device)
    y_pred = model(all_x).detach()
    plt.scatter(all_x.cpu().numpy(), all_y.cpu().numpy(), label="Samples", color="#1f77b4", alpha=0.7)
    plt.plot(all_x.cpu().numpy(), y_pred.cpu().numpy(), label="Model Fit", color="#1f77b4", linewidth=3)
    plt.title("Linear Regression Fit", fontsize=20)
    plt.xlabel("x", fontsize=16)
    plt.ylabel("y", fontsize=16)
    plt.legend(fontsize=14)
    plt.savefig(OUTPUT_DIR / "fit_curve.png", dpi=300, bbox_inches="tight")
    plt.show()
    print(f"两张图片已保存至：{OUTPUT_DIR}")

    # 这一行必须存在，并且顶格写，不能缩进！！
    return model, train_loss_list, val_loss_list



# ==============================
# 主函数，顺序执行所有实验模块
# ==============================
if __name__ == "__main__":
    dev = check_environment()
    tensor_basics(dev)
    autograd_demo()
    train_loader, val_loader, dataset = dataset_demo()
    trained_model, train_loss_hist, val_loss_hist = train_model(train_loader, val_loader, dataset, dev)

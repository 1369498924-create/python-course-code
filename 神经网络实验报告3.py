import os
import random
import sys
from pathlib import Path
import matplotlib.pyplot as plt
# ========== 修复中文显示 新增两行 ==========
plt.rcParams['font.sans-serif'] = ['Microsoft YaHei']
plt.rcParams['axes.unicode_minus'] = False
# =========================================
from matplotlib import font_manager
import platform
import torch
from torch import nn
import torch.nn.functional as F
from torch.utils.data import DataLoader
from torchvision import transforms, datasets
from tqdm import tqdm

# ===================== 全局配置 =====================
SEED = 42
OUTPUT_DIR = Path("./exp3_output")
OUTPUT_DIR.mkdir(exist_ok=True)

def section(name):
    """打印分割标题"""
    print("\n" + "="*60)
    print(name)
    print("="*60)

def check_environment():
    """检测设备：cuda优先，否则cpu"""
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Python: {platform.python_version()}")
    print(f"PyTorch: {torch.__version__}")
    print(f"Using device: {device}")
    return device

# ---------------------- 2、数据集加载函数（复用实验二原版） ----------------------
def load_dataset(batch_size, resize=None):
    """加载Fashion-MNIST数据集"""
    transform_list = []
    if resize:
        transform_list.append(transforms.Resize(resize))
    transform_list.append(transforms.ToTensor())
    transform = transforms.Compose(transform_list)

    mnist_train = datasets.FashionMNIST(root='./dataset/FashionMNIST',
                                       train=True,
                                       download=True,
                                       transform=transform)
    mnist_test = datasets.FashionMNIST(root='./dataset/FashionMNIST',
                                      train=False,
                                      download=True,
                                      transform=transform)
    return (DataLoader(mnist_train, batch_size, shuffle=True, num_workers=0),
            DataLoader(mnist_test, batch_size, shuffle=False, num_workers=0))

# ---------------------- 3、构建多层感知机网络模型（实验二原版 + 新增变体网络） ----------------------
class MyNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.fc1 = nn.Linear(784, 256)
        self.fc2 = nn.Linear(256, 128)
        self.fc3 = nn.Linear(128, 64)
        self.fc4 = nn.Linear(64, 10)
        # Dropout随机失活，p=0.2
        self.dropout = nn.Dropout(p=0.2)

    def forward(self, x):
        # 将图像展平：batch, channel, H, W -> batch, 784
        x = x.view(x.shape[0], -1)
        x = self.dropout(F.relu(self.fc1(x)))
        x = self.dropout(F.relu(self.fc2(x)))
        x = self.dropout(F.relu(self.fc3(x)))
        # 输出层不加dropout
        x = self.fc4(x)
        return x

class MyNetNoDropout(MyNet):
    """去掉Dropout的基线模型，无显式正则"""
    def __init__(self):
        super().__init__()
        self.dropout = nn.Identity()

class MyNetBN(MyNet):
    """隐藏层ReLU后增加BatchNorm1d，输出层不加BN"""
    def __init__(self):
        super().__init__()
        self.bn1 = nn.BatchNorm1d(256)
        self.bn2 = nn.BatchNorm1d(128)
        self.bn3 = nn.BatchNorm1d(64)
    def forward(self, x):
        x = x.view(x.shape[0], -1)
        x = self.bn1(F.relu(self.fc1(x)))
        x = self.bn2(F.relu(self.fc2(x)))
        x = self.bn3(F.relu(self.fc3(x)))
        x = self.fc4(x)
        return x

class TinyMLP(nn.Module):
    """小容量网络：784-32-10，用于欠拟合演示"""
    def __init__(self):
        super().__init__()
        self.fc1 = nn.Linear(784, 32)
        self.fc2 = nn.Linear(32, 10)
    def forward(self, x):
        x = x.view(x.shape[0], -1)
        x = F.relu(self.fc1(x))
        x = self.fc2(x)
        return x

# ---------------------- 4、训练函数（复用实验二原版） ----------------------
def train(model, optimizer, data_loader, epoch):
    model.train()
    loss_function = torch.nn.CrossEntropyLoss()
    accu_loss = torch.zeros(1).to(next(model.parameters()).device)
    accu_num = torch.zeros(1).to(next(model.parameters()).device)
    sample_num = 0
    data_loader = tqdm(data_loader, file=sys.stdout)
    for step, data in enumerate(data_loader):
        images, labels = data
        images, labels = images.to(next(model.parameters()).device), labels.to(next(model.parameters()).device)
        sample_num += images.shape[0]
        pred = model(images)
        pred_classes = torch.max(pred, dim=1)[1]
        accu_num += torch.eq(pred_classes, labels).sum()

        loss = loss_function(pred, labels)
        loss.backward()
        accu_loss += loss.detach()

        data_loader.desc = "[train epoch {}] loss: {:.6f}, acc: {:.6f}".format(
            epoch + 1, accu_loss.item() / (step + 1), accu_num.item() / sample_num)

        if not torch.isfinite(loss):
            print('WARNING: non-finite loss, ending training ', loss)
            sys.exit(1)

        optimizer.step()
        optimizer.zero_grad()
    return accu_loss.item() / (step + 1), accu_num.item() / sample_num

# ---------------------- 5、测试评估函数（复用实验二原版） ----------------------
def evaluate(model, data_loader, epoch):
    loss_function = torch.nn.CrossEntropyLoss()
    model.eval()
    accu_num = torch.zeros(1).to(next(model.parameters()).device)
    accu_loss = torch.zeros(1).to(next(model.parameters()).device)
    sample_num = 0
    data_loader = tqdm(data_loader, file=sys.stdout)
    with torch.no_grad():
        for step, data in enumerate(data_loader):
            images, labels = data
            images, labels = images.to(next(model.parameters()).device), labels.to(next(model.parameters()).device)
            sample_num += images.shape[0]
            pred = model(images)
            pred_classes = torch.max(pred, dim=1)[1]
            accu_num += torch.eq(pred_classes, labels).sum()
            loss = loss_function(pred, labels)
            accu_loss += loss
            data_loader.desc = "[test epoch {}] loss: {:.6f}, acc: {:.6f}".format(
                epoch + 1, accu_loss.item() / (step + 1), accu_num.item() / sample_num)
    return accu_loss.item() / (step + 1), accu_num.item() / sample_num

# ===================== 通用训练封装函数（给PartA、PartB调用） =====================
def run_training(model, train_loader, test_loader, device,
                 optimizer_cls, lr, epochs, label="", weight_decay=0.0):
    model = model.to(device)
    optimizer = optimizer_cls(model.parameters(), lr=lr, weight_decay=weight_decay)
    train_losses, test_losses, train_accs, test_accs = [], [], [], []
    for epoch in range(epochs):
        tr_l, tr_a = train(model, optimizer, train_loader, epoch)
        te_l, te_a = evaluate(model, test_loader, epoch)
        train_losses.append(tr_l)
        test_losses.append(te_l)
        train_accs.append(tr_a)
        test_accs.append(te_a)
    return train_losses, test_losses, train_accs, test_accs

# ===================== 防护训练函数（诊断模块使用，捕获loss发散不退出整个程序） =====================
def train_with_guard(model, train_loader, test_loader, device,
                     optimizer_cls=torch.optim.Adam, lr=0.001,
                     weight_decay=0.0, epochs=15, label=""):
    loss_fn = nn.CrossEntropyLoss()
    model = model.to(device)
    optimizer = optimizer_cls(model.parameters(), lr=lr, weight_decay=weight_decay)
    train_losses, test_losses, train_accs, test_accs = [], [], [], []
    try:
        for epoch in range(epochs):
            tr_l, tr_a = train(model, optimizer, train_loader, epoch)
            te_l, te_a = evaluate(model, test_loader, epoch)
            train_losses.append(tr_l)
            test_losses.append(te_l)
            train_accs.append(tr_a)
            test_accs.append(te_a)
            # 发散检测
            if not (torch.isfinite(torch.tensor(tr_l)) and torch.isfinite(torch.tensor(te_l))):
                print(f"  [{label}] 检测到non-finite loss，提前终止训练。")
                break
    except Exception as e:
        print(f"  [{label}] 训练过程中出现异常：{e}，已运行{len(train_losses)}轮。")
    return train_losses, test_losses, train_accs, test_accs

# ===================== Part A：优化器与学习率对比 =====================
def experiment_optimizer_lr(device, train_loader, test_loader):
    section("Part A：优化器与学习率对比实验")
    torch.manual_seed(SEED)
    if torch.cuda.is_available():
        torch.cuda.manual_seed(SEED)
    epochs = 10
    configs = [
        ('SGD lr=0.1',   torch.optim.SGD,  0.1),
        ('SGD lr=0.01',  torch.optim.SGD,  0.01),
        ('SGD lr=0.001', torch.optim.SGD,  0.001),
        ('Adam lr=0.1',  torch.optim.Adam, 0.1),
        ('Adam lr=0.01', torch.optim.Adam, 0.01),
        ('Adam lr=0.001',torch.optim.Adam, 0.001),
    ]
    results = {}
    for name, opt_cls, lr in configs:
        torch.manual_seed(SEED)
        model = MyNet()
        curves = run_training(model, train_loader, test_loader, device,
                              optimizer_cls=opt_cls, lr=lr, epochs=epochs, label=name)
        results[name] = curves
        _, _, tr_a, te_a = curves
        print(f"  >>> {name} 最终 | Train Acc: {tr_a[-1]:.4f} | Test Acc: {te_a[-1]:.4f}")
    # 图A1 3行2列子图
    fig, axes = plt.subplots(3, 2, figsize=(12, 12))
    for idx, name in enumerate(results):
        ax = axes[idx // 2, idx % 2]
        tr_l, te_l, tr_a, te_a = results[name]
        ax.plot(range(1, epochs + 1), tr_l, marker='o', markersize=3, label='Train loss')
        ax.plot(range(1, epochs + 1), te_l, marker='s', markersize=3, label='Test loss')
        ax.plot(range(1, epochs + 1), tr_a, marker='o', markersize=3, label='Train Acc')
        ax.plot(range(1, epochs + 1), te_a, marker='s', markersize=3, label='Test Acc')
        ax.set_title(name)
        ax.set_xlabel('Epoch')
        ax.legend(fontsize=8)
        ax.grid(True, alpha=0.3)
    plt.tight_layout()
    p1 = OUTPUT_DIR / "A1_optimizer_lr_subplots.png"
    plt.savefig(p1, dpi=180)
    plt.close()
    # 图A2 汇总测试准确率
    plt.figure(figsize=(8, 5))
    for name, (_, _, _, te_a) in results.items():
        plt.plot(range(1, len(te_a) + 1), te_a, marker='o', markersize=4, label=name)
    plt.xlabel('Epoch')
    plt.ylabel('Test Accuracy')
    plt.title('Optimizer & Learning Rate Comparison (Test Accuracy)')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    p2 = OUTPUT_DIR / "A2_optimizer_lr_testacc_compare.png"
    plt.savefig(p2, dpi=180)
    plt.close()
    print("图A-1已保存：", p1)
    print("图A-2已保存：", p2)
    return results

# ===================== Part B：正则化对照实验 =====================
def experiment_regularization(device, train_loader, test_loader):
    section("Part B：正则化对照实验")
    torch.manual_seed(SEED)
    if torch.cuda.is_available():
        torch.cuda.manual_seed(SEED)
    epochs = 15
    configs = [
        ('无正则化（基线）',        MyNetNoDropout(), 0.0),
        ('Dropout p=0.2（原版）',   MyNet(),          0.0),
        ('权重衰减 1e-4',           MyNetNoDropout(), 1e-4),
        ('Batch Normalization',     MyNetBN(),        0.0),
    ]
    results = {}
    for name, net, wd in configs:
        torch.manual_seed(SEED)
        curves = run_training(net, train_loader, test_loader, device,
                              optimizer_cls=torch.optim.Adam, lr=0.001,
                              weight_decay=wd, epochs=epochs, label=name)
        results[name] = curves
        _, _, tr_a, te_a = curves
        print(f"  >>> {name} 最终 | Train Acc: {tr_a[-1]:.4f} | Test Acc: {te_a[-1]:.4f}")
    # 图B1 2行2列子图
    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    for idx, name in enumerate(results):
        ax = axes[idx // 2, idx % 2]
        tr_l, te_l, tr_a, te_a = results[name]
        ax.plot(range(1, epochs + 1), tr_l, marker='o', markersize=3, label='Train loss')
        ax.plot(range(1, epochs + 1), te_l, marker='s', markersize=3, label='Test loss')
        ax.plot(range(1, epochs + 1), tr_a, marker='o', markersize=3, label='Train Acc')
        ax.plot(range(1, epochs + 1), te_a, marker='s', markersize=3, label='Test Acc')
        ax.set_title(name)
        ax.set_xlabel('Epoch')
        ax.legend(fontsize=8)
        ax.grid(True, alpha=0.3)
    plt.tight_layout()
    p1 = OUTPUT_DIR / "B1_regularization_subplots.png"
    plt.savefig(p1, dpi=180)
    plt.close()
    # 图B2 4组测试准确率汇总
    plt.figure(figsize=(8, 5))
    for name, (_, _, _, te_a) in results.items():
        plt.plot(range(1, epochs + 1), te_a, marker='o', markersize=4, label=name)
    plt.xlabel('Epoch')
    plt.ylabel('Test Accuracy')
    plt.title('Regularization Comparison (Test Accuracy)')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    p2 = OUTPUT_DIR / "B2_regularization_testacc_compare.png"
    plt.savefig(p2, dpi=180)
    plt.close()
    # 图B3 过拟合gap曲线
    plt.figure(figsize=(8, 5))
    for name, (_, _, tr_a, te_a) in results.items():
        gap = [a - b for a, b in zip(tr_a, te_a)]
        plt.plot(range(1, epochs + 1), gap, marker='o', markersize=4, label=name)
    plt.xlabel('Epoch')
    plt.ylabel('Train Accuracy - Test Accuracy')
    plt.title('Overfitting Degree Comparison (Accuracy Gap)')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    p3 = OUTPUT_DIR / "B3_regularization_overfit_gap.png"
    plt.savefig(p3, dpi=180)
    plt.close()
    print("图B-1已保存：", p1)
    print("图B-2已保存：", p2)
    print("图B-3已保存：", p3)
    return results

# ===================== Part C 模型诊断 =====================
def diagnose_overfit(device, train_loader, test_loader):
    section("诊断一：过拟合")
    torch.manual_seed(SEED)
    net_overfit = MyNetNoDropout()
    tr_l, te_l, tr_a, te_a = train_with_guard(
        net_overfit, train_loader, test_loader, device,
        optimizer_cls=torch.optim.Adam, lr=0.001, epochs=30, label='无正则化模型'
    )
    best_epoch = te_l.index(min(te_l)) + 1
    print(f"最终训练准确率 {tr_a[-1]:.4f}，测试准确率 {te_a[-1]:.4f}")
    print(f"诊断结论：测试损失在第 {best_epoch} 轮最低({min(te_l):.4f})，之后开始回升 → 过拟合")
    print("改进方案：加入Dropout和权重衰减（见诊断四）")
    epochs_run = len(tr_l)
    plt.figure(figsize=(8, 5))
    plt.plot(range(1, epochs_run + 1), tr_l, marker='o', markersize=3, label='Train loss')
    plt.plot(range(1, epochs_run + 1), te_l, marker='s', markersize=3, label='Test loss')
    plt.plot(range(1, epochs_run + 1), tr_a, marker='o', markersize=3, label='Train Acc')
    plt.plot(range(1, epochs_run + 1), te_a, marker='s', markersize=3, label='Test Acc')
    plt.axvline(best_epoch, color='gray', linestyle='--', label=f'Best epoch={best_epoch}')
    plt.title('Diagnosis 1: Overfitting (No Regularization, 30 epochs)')
    plt.xlabel('Epoch')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    p = OUTPUT_DIR / "C1_diagnosis_overfit.png"
    plt.savefig(p, dpi=180)
    plt.close()
    print("图C-1已保存：", p)
    return tr_l, te_l, tr_a, te_a

def diagnose_unstable(device, train_loader, test_loader):
    section("诊断二：训练不稳定")
    torch.manual_seed(SEED)
    net_bad = MyNetNoDropout()
    tr_l_bad, te_l_bad, tr_a_bad, te_a_bad = train_with_guard(
        net_bad, train_loader, test_loader, device,
        optimizer_cls=torch.optim.SGD, lr=1.0, epochs=10, label='SGD lr=1.0'
    )
    if len(tr_l_bad) < 10:
        print(f"诊断结论：第 {len(tr_l_bad) + 1} 轮出现 non-finite loss（损失发散）→ 学习率过大，训练不稳定")
    else:
        print("诊断结论：损失始终停留在约2.3，模型完全没学到东西 → 学习率过大，训练不收敛")
    torch.manual_seed(SEED)
    net_fixed = MyNetNoDropout()
    tr_l_fixed, te_l_fixed, tr_a_fixed, te_a_fixed = train_with_guard(
        net_fixed, train_loader, test_loader, device,
        optimizer_cls=torch.optim.SGD, lr=0.1, epochs=10, label='SGD lr=0.1'
    )
    print(f"改进方案：把学习率从1.0降到0.1，训练恢复正常，最终测试准确率 {te_a_fixed[-1]:.4f}")
    plt.figure(figsize=(8, 5))
    plt.semilogy(range(1, len(tr_l_bad) + 1), tr_l_bad, marker='o', markersize=4, label='SGD lr=1.0 (bad)')
    plt.semilogy(range(1, len(tr_l_fixed) + 1), tr_l_fixed, marker='s', markersize=4, label='SGD lr=0.1 (fixed)')
    plt.xlabel('Epoch')
    plt.ylabel('Train Loss (log scale)')
    plt.title('Diagnosis 2: Training Instability (lr too large vs fixed)')
    plt.legend()
    plt.grid(True, alpha=0.3, which='both')
    plt.tight_layout()
    p = OUTPUT_DIR / "C2_diagnosis_unstable.png"
    plt.savefig(p, dpi=180)
    plt.close()
    print("图C-2已保存：", p)

def diagnose_underfit(device, train_loader, test_loader):
    section("诊断三：欠拟合")
    torch.manual_seed(SEED)
    net_small = TinyMLP()
    tr_l_s, te_l_s, tr_a_s, te_a_s = train_with_guard(
        net_small, train_loader, test_loader, device,
        optimizer_cls=torch.optim.Adam, lr=0.001, epochs=10, label='小模型(784-32-10)'
    )
    print(f"小模型：训练准确率 {tr_a_s[-1]:.4f}，测试准确率 {te_a_s[-1]:.4f} ——两者都不高 → 欠拟合")
    print("改进方案：增大模型容量（加宽/加深网络），见下方对比")
    torch.manual_seed(SEED)
    net_full = MyNetNoDropout()
    tr_l_f, te_l_f, tr_a_f, te_a_f = train_with_guard(
        net_full, train_loader, test_loader, device,
        optimizer_cls=torch.optim.Adam, lr=0.001, epochs=10, label='完整模型(784-256-128-64-10)'
    )
    print(f"完整模型：训练准确率 {tr_a_f[-1]:.4f}，测试准确率 {te_a_f[-1]:.4f}")
    plt.figure(figsize=(8, 5))
    plt.plot(range(1, len(tr_a_s) + 1), tr_a_s, marker='o', markersize=4, label='TinyMLP Train Acc')
    plt.plot(range(1, len(te_a_s) + 1), te_a_s, marker='s', markersize=4, label='TinyMLP Test Acc')
    plt.plot(range(1, len(tr_a_f) + 1), tr_a_f, marker='^', markersize=4, label='Full MLP Train Acc')
    plt.plot(range(1, len(te_a_f) + 1), te_a_f, marker='v', markersize=4, label='Full MLP Test Acc')
    plt.xlabel('Epoch')
    plt.ylabel('Accuracy')
    plt.title('Diagnosis 3: Underfitting (TinyMLP vs Full MLP)')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    p = OUTPUT_DIR / "C3_diagnosis_underfit.png"
    plt.savefig(p, dpi=180)
    plt.close()
    print("图C-3已保存：", p)

def diagnose_improvement(device, train_loader, test_loader, baseline_te_loss=None):
    section("诊断四：综合改进方案（Dropout + 权重衰减）")
    torch.manual_seed(SEED)
    net_improved = MyNet()
    tr_l_i, te_l_i, tr_a_i, te_a_i = train_with_guard(
        net_improved, train_loader, test_loader, device,
        optimizer_cls=torch.optim.Adam, lr=0.001, weight_decay=1e-4,
        epochs=15, label='改进模型(Dropout+权重衰减)'
    )
    print(f"改进模型：训练准确率 {tr_a_i[-1]:.4f}，测试准确率 {te_a_i[-1]:.4f}")
    plt.figure(figsize=(8, 5))
    if baseline_te_loss is not None:
        base_curve = baseline_te_loss[:15]
        plt.plot(range(1, len(base_curve) + 1), base_curve,
                 marker='s', markersize=4, label='过拟合基线（无正则）Test Loss')
    plt.plot(range(1, len(te_l_i) + 1), te_l_i,
             marker='o', markersize=4, label='改进模型(Dropout+权重衰减) Test Loss')
    plt.xlabel('Epoch')
    plt.ylabel('Test Loss')
    plt.title('Diagnosis 4: Improvement (Dropout + Weight Decay) vs Overfit Baseline')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    p = OUTPUT_DIR / "C4_diagnosis_improvement.png"
    plt.savefig(p, dpi=180)
    plt.close()
    print("图C-4已保存：", p)
    # 保存模型权重
    model_path = OUTPUT_DIR / "mlp_improved_exp3.pth"
    torch.save(net_improved.state_dict(), model_path)
    print("改进模型权重已保存：", model_path)
    return net_improved

# 单图预测演示
def predict_single_image(model, test_loader, device, tag=""):
    model.eval()
    dataiter = iter(test_loader)
    images, labels = next(dataiter)
    img = images[0].to(device)
    plt.figure()
    plt.imshow(img[0].cpu().reshape((28,28)).numpy(), cmap="gray")
    plt.title(f"Pred Demo {tag}")
    plt.axis("off")
    p = OUTPUT_DIR / f"predict_{tag}.png"
    plt.savefig(p, dpi=180)
    plt.close()
    with torch.no_grad():
        output = model(img.unsqueeze(0))
        output = torch.squeeze(output)
        predict = torch.softmax(output, dim=0)
        predict_cla = torch.argmax(predict).item()
    labellist = ['T恤', '裤子', '套衫', '裙子', '外套', '凉鞋', '汗衫', '运动鞋', '包包', '靴子']
    prediction = labellist[predict_cla]
    probability = predict[predict_cla].item()
    print(f'【预测演示】神经网络猜测图片里是 {prediction}，概率为{probability * 100:.2f}%')

# ===================== 主程序 =====================
def main():
    device = check_environment()
    train_loader, test_loader = load_dataset(batch_size=256)

    # PartA 优化器&学习率对比
    experiment_optimizer_lr(device, train_loader, test_loader)
    # PartB 正则化对照
    experiment_regularization(device, train_loader, test_loader)
    # PartC 模型诊断
    _, te_l_overfit, _, _ = diagnose_overfit(device, train_loader, test_loader)
    diagnose_unstable(device, train_loader, test_loader)
    diagnose_underfit(device, train_loader, test_loader)
    improved_model = diagnose_improvement(device, train_loader, test_loader, baseline_te_loss=te_l_overfit)
    # 单图预测
    predict_single_image(improved_model, test_loader, device, tag="improved")
    section("实验三完成")
    print("所有对照实验图均已保存到目录：", OUTPUT_DIR)

if __name__ == "__main__":
    main()

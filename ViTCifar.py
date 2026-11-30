# ==========【放在最最顶部，matplotlib无界面后端】==========
import matplotlib
matplotlib.use('Agg')   # 后台保存图片，不弹出窗口
# ======================================================

import os
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import Dataset, DataLoader
from transformers import ViTForImageClassification
# 屏蔽transformers的UNEXPECTED/MISSING警告
from transformers.utils import logging
logging.set_verbosity_error()

from torchvision import transforms
import matplotlib.pyplot as plt
from sklearn.metrics import confusion_matrix

# ===================== 配置参数 =====================
DATA_DIR = r"C:\Users\方越\Desktop\智能设计与开发实验3\cifar-10-batches-py\cifar-10-batches-py"
MODEL_NAME = r"C:\Users\方越\Desktop\智能设计与开发实验3\vit-base-patch16-224-in21k\vit-base-patch16-224-in21k"

LOG_DIR = "./logs"
os.makedirs(LOG_DIR, exist_ok=True)
MODEL_SAVE_PATH = "./logs/vit_best.pth"

# 解决matplotlib中文乱码
plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False

CLASSES = ["airplane", "automobile", "bird", "cat", "deer", "dog", "frog", "horse", "ship", "truck"]
TRAIN_N = 150
TEST_N = 60
EPOCHS = 3
BATCH_SIZE = 8
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print(f"使用设备: {DEVICE}")

# ========== 路径检查 ==========
train_file = os.path.join(DATA_DIR, "data_batch_1")
test_file = os.path.join(DATA_DIR, "test_batch")
if os.path.exists(train_file):
    print("✅ 成功找到data_batch_1！")
else:
    print(f"❌ 找不到文件：{train_file}")
if os.path.exists(test_file):
    print("✅ 成功找到test_batch！")
else:
    print(f"❌ 找不到文件：{test_file}")

# ===================== 读取CIFAR10 =====================
def unpickle(file):
    import pickle
    with open(file, 'rb') as fo:
        return pickle.load(fo, encoding='bytes')

def get_data(data_dir, train_n, test_n):
    tr_imgs = []
    tr_labs = []
    for i in range(1, 6):
        batch = unpickle(os.path.join(data_dir, f"data_batch_{i}"))
        tr_imgs.append(batch[b'data'])
        tr_labs.extend(batch[b'labels'])
    te_batch = unpickle(os.path.join(data_dir, "test_batch"))
    te_imgs = [te_batch[b'data']]
    te_labs = te_batch[b'labels']
    meta = unpickle(os.path.join(data_dir, "batches.meta"))
    label_names = [name.decode() for name in meta[b'label_names']]

    def to_hwc(chunks, n):
        arr = np.concatenate(chunks)
        arr = arr.reshape(-1, 3, 32, 32).transpose(0, 2, 3, 1)
        return arr[:n]

    tr = to_hwc(tr_imgs, train_n)
    te = to_hwc(te_imgs, test_n)
    return tr, np.array(tr_labs)[:train_n], te, np.array(te_labs)[:test_n], label_names

# ===================== Dataset =====================
class Cifar10Dataset(Dataset):
    def __init__(self, images, labels, transform=None):
        self.images = images
        self.labels = labels
        self.transform = transform

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, idx):
        img = self.images[idx]
        if self.transform is not None:
            img = self.transform(img)
        return img, self.labels[idx]

# ===================== 预处理 =====================
train_transform = transforms.Compose([
    transforms.ToPILImage(),
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize([0.5,0.5,0.5], [0.5,0.5,0.5])
])
test_transform = transforms.Compose([
    transforms.ToPILImage(),
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize([0.5,0.5,0.5], [0.5,0.5,0.5])
])

# ===================== 绘图函数 =====================
def plot_confusion_matrix(cm, class_names, save_path):
    fig, ax = plt.subplots(figsize=(8,8))
    im = ax.imshow(cm, cmap="Blues")
    th = cm.max() / 2
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(j, i, str(cm[i,j]), ha="center", va="center",
                    color="white" if cm[i,j]>th else "black")
    ax.set_xticks(np.arange(len(class_names)))
    ax.set_yticks(np.arange(len(class_names)))
    ax.set_xticklabels(class_names, rotation=45)
    ax.set_yticklabels(class_names)
    plt.xlabel("predict")
    plt.ylabel("true")
    plt.title("Confusion Matrix")
    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    plt.close()

def plot_samples(imgs, trues, preds, class_names, save_path):
    fig, axes = plt.subplots(2,5, figsize=(12,5))
    axes = axes.flatten()
    for i, ax in enumerate(axes):
        img = imgs[i].transpose(1,2,0)
        img = (img * 0.5 + 0.5).clip(0,1)
        ax.imshow(img)
        ax.set_title(f"T:{class_names[trues[i]]}\nP:{class_names[preds[i]]}")
        ax.axis("off")
    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    plt.close()

def plot_curve(train_loss_list, test_loss_list, train_acc_list, test_acc_list, save_path):
    fig, (ax1, ax2) = plt.subplots(1,2,figsize=(14,5))
    x = np.arange(1, len(train_loss_list)+1)
    ax1.plot(x, train_loss_list, "o-", label="train loss")
    ax1.plot(x, test_loss_list, "s-", label="test loss")
    ax1.set_xlabel("Epoch")
    ax1.set_ylabel("Loss")
    ax1.legend()
    ax1.grid(alpha=0.3)

    ax2.plot(x, train_acc_list, "o-", label="train acc")
    ax2.plot(x, test_acc_list, "s-", label="test acc")
    ax2.set_xlabel("Epoch")
    ax2.set_ylabel("Accuracy(%)")
    ax2.legend()
    ax2.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    plt.close()

# ===================== 主训练入口 =====================
def main():
    print("步骤1：读取CIFAR10数据")
    tr_img, tr_lab, te_img, te_lab, label_names = get_data(DATA_DIR, TRAIN_N, TEST_N)
    print(f"训练集:{tr_img.shape[0]}张，测试集:{te_img.shape[0]}张")

    print("步骤2：构建数据集与加载器")
    train_ds = Cifar10Dataset(tr_img, tr_lab, transform=train_transform)
    test_ds = Cifar10Dataset(te_img, te_lab, transform=test_transform)
    train_loader = DataLoader(train_ds, batch_size=BATCH_SIZE, shuffle=True)
    test_loader = DataLoader(test_ds, batch_size=BATCH_SIZE, shuffle=False)

    print("步骤3：加载ViT预训练模型")
    model = ViTForImageClassification.from_pretrained(
        MODEL_NAME,
        num_labels=10,
        ignore_mismatched_sizes=True,
        attn_implementation="eager",
    ).to(DEVICE)

    optimizer = torch.optim.Adam(model.parameters(), lr=1e-4)
    loss_fn = nn.CrossEntropyLoss()

    train_loss_list = []
    test_loss_list = []
    train_acc_list = []
    test_acc_list = []
    best_acc = 0

    print("步骤4：开始训练")
    for epoch in range(EPOCHS):
        model.train()
        total_loss = 0
        total_correct = 0
        total_samples = 0
        for imgs, labels in train_loader:
            imgs, labels = imgs.to(DEVICE), labels.to(DEVICE)
            out = model(imgs)
            logits = out.logits
            loss = loss_fn(logits, labels)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()

            total_loss += loss.item()
            preds = torch.argmax(logits, dim=1)
            total_correct += torch.sum(preds == labels).item()
            total_samples += imgs.shape[0]
        avg_loss = total_loss / len(train_loader)
        train_acc = total_correct / total_samples * 100
        train_loss_list.append(avg_loss)
        train_acc_list.append(train_acc)

        model.eval()
        test_loss = 0
        test_correct = 0
        test_total = 0
        with torch.no_grad():
            for imgs, labels in test_loader:
                imgs, labels = imgs.to(DEVICE), labels.to(DEVICE)
                logits = model(imgs).logits
                loss = loss_fn(logits, labels)
                test_loss += loss.item()
                pred = torch.argmax(logits, dim=1)
                test_correct += torch.sum(pred == labels).item()
                test_total += imgs.shape[0]
        avg_test_loss = test_loss / len(test_loader)
        test_acc = test_correct / test_total *100
        test_loss_list.append(avg_test_loss)
        test_acc_list.append(test_acc)

        print(f"Epoch {epoch+1}/{EPOCHS}, Train Loss: {avg_loss:.4f}, Train Acc:{train_acc:.2f}% | Test Loss:{avg_test_loss:.4f}, Test Acc:{test_acc:.2f}%")
        if test_acc>best_acc:
            best_acc = test_acc
            torch.save(model.state_dict(), MODEL_SAVE_PATH)
            print(f"保存最优模型，当前最佳测试准确率 {best_acc:.2f}%")

    # 绘制loss/acc曲线
    plot_curve(train_loss_list, test_loss_list, train_acc_list, test_acc_list, os.path.join(LOG_DIR, "loss_acc_curve.png"))

    print("步骤5：测试集推理，绘制混淆矩阵与预测样例")
    model.load_state_dict(torch.load(MODEL_SAVE_PATH))
    model.eval()
    all_preds = []
    all_trues = []
    all_test_imgs = []
    with torch.no_grad():
        for imgs, labels in test_loader:
            imgs = imgs.to(DEVICE)
            logits = model(imgs).logits
            pred = torch.argmax(logits, dim=1).cpu().numpy()
            all_preds.extend(pred)
            all_trues.extend(labels.numpy())
            all_test_imgs.extend(imgs.cpu().numpy())
    cm = confusion_matrix(all_trues, all_preds)
    plot_confusion_matrix(cm, CLASSES, os.path.join(LOG_DIR, "confusion_matrix.png"))

    idx = np.random.choice(len(test_ds), min(10, len(test_ds)), replace=False)
    plot_samples(np.array(all_test_imgs)[idx], np.array(all_trues)[idx], np.array(all_preds)[idx], CLASSES, os.path.join(LOG_DIR, "prediction_samples.png"))

    # 注意力热力图可视化
    def visualize_attention(model, dataset, idx, save_path):
        model.eval()
        image, label = dataset[idx]
        inp = image.unsqueeze(0).to(DEVICE)
        with torch.no_grad():
            out = model(pixel_values=inp, output_attentions=True)
        atts = out.attentions
        if not atts:
            print("⚠️ 没有拿到注意力权重！")
            return
        last_attn = atts[-1][0]
        avg_attn = last_attn.mean(dim=0)
        patch_attn = avg_attn[1:,1:].mean(dim=1)
        grid = patch_attn.reshape(14,14).cpu().numpy()
        disp = image.cpu() * 0.5 + 0.5
        disp = disp.permute(1,2,0).clip(0,1).numpy()
        amap = torch.tensor(grid).unsqueeze(0).unsqueeze(0)
        amap = F.interpolate(amap, size=(224,224), mode="bilinear", align_corners=False).squeeze().numpy()
        fig, (a1,a2) = plt.subplots(1,2, figsize=(11,5.5))
        a1.imshow(disp)
        a1.set_title(f"原图 真实标签：{CLASSES[label]}")
        a1.axis("off")
        a2.imshow(disp)
        a2.imshow(amap, cmap="hot", alpha=0.5)
        a2.set_title("注意力热力图，越亮代表模型关注区域")
        a2.axis("off")
        plt.tight_layout()
        plt.savefig(save_path, dpi=150, bbox_inches='tight')
        plt.close()
        print(f"注意力图保存至 {save_path}")

    print("步骤 6 可视化注意力图:")
    visualize_attention(model, test_ds, idx[0], os.path.join(LOG_DIR, "attention_vis.png"))
    print("\n✅全部完成。结果图片、模型保存在 logs文件夹")

if __name__ == "__main__":
    main()

import os
import random
import sys
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib import font_manager
import platform

import torch
from torch import nn
import torch.nn.functional as F
from torch.utils.data import DataLoader
from torchvision import transforms, datasets
from tqdm import tqdm

# ---------------------- 2、数据集加载函数 ----------------------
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

# ---------------------- 3、构建多层感知机网络模型 ----------------------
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

# ---------------------- 4、训练函数 ----------------------
def train(model, optimizer, data_loader, epoch):
    model.train()
    loss_function = torch.nn.CrossEntropyLoss()
    accu_loss = torch.zeros(1)
    accu_num = torch.zeros(1)
    sample_num = 0
    data_loader = tqdm(data_loader, file=sys.stdout)
    for step, data in enumerate(data_loader):
        images, labels = data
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

# ---------------------- 5、测试评估函数 ----------------------
def evaluate(model, data_loader, epoch):
    loss_function = torch.nn.CrossEntropyLoss()
    model.eval()
    accu_num = torch.zeros(1)
    accu_loss = torch.zeros(1)
    sample_num = 0
    data_loader = tqdm(data_loader, file=sys.stdout)
    with torch.no_grad():
        for step, data in enumerate(data_loader):
            images, labels = data
            sample_num += images.shape[0]
            pred = model(images)
            pred_classes = torch.max(pred, dim=1)[1]
            accu_num += torch.eq(pred_classes, labels).sum()
            loss = loss_function(pred, labels)
            accu_loss += loss
            data_loader.desc = "[test epoch {}] loss: {:.6f}, acc: {:.6f}".format(
                epoch + 1, accu_loss.item() / (step + 1), accu_num.item() / sample_num)
    return accu_loss.item() / (step + 1), accu_num.item() / sample_num

# ---------------------- 6、主程序入口 ----------------------
if __name__ == '__main__':
    # 加载数据集，batch_size=256
    train_iter, test_iter = load_dataset(batch_size=256)
    net = MyNet()
    optimizer = torch.optim.Adam(net.parameters(), lr=0.001)

    train_losses, test_losses, trainAccuracy, testAccuracy = [], [], [], []
    print("------------开始训练-----------")
    epoch_num = 15
    for epoch in range(epoch_num):
        train_loss, train_acc = train(model=net, optimizer=optimizer, data_loader=train_iter, epoch=epoch)
        test_loss, test_acc = evaluate(model=net, data_loader=test_iter, epoch=epoch)
        train_losses.append(train_loss)
        test_losses.append(test_loss)
        trainAccuracy.append(train_acc)
        testAccuracy.append(test_acc)
        # 保存每一轮模型
        torch.save(net.state_dict(), "./model-{}.pth".format(epoch + 1))

    # ===== 绘制损失&准确率曲线 =====
    plt.figure(figsize=(10, 4))
    plt.subplot(1,2,1)
    plt.plot(train_losses, label='Train loss')
    plt.plot(test_losses, label='Test loss')
    plt.xlabel("epoch")
    plt.ylabel("loss")
    plt.legend()
    plt.title("Loss Curve")

    plt.subplot(1,2,2)
    plt.plot(trainAccuracy, label='Train Accuracy')
    plt.plot(testAccuracy, label='Test Accuracy')
    plt.xlabel("epoch")
    plt.ylabel("accuracy")
    plt.legend()
    plt.title("Accuracy Curve")
    plt.tight_layout()
    plt.show()

    # ===== 单张图片推理预测 =====
    net.eval()
    dataiter = iter(test_iter)
    images, labels = next(dataiter)
    img = images[0]
    # 可视化图片
    plt.figure()
    plt.imshow(img.reshape((28, 28)).numpy(), cmap="gray")
    plt.title("Test Image")
    plt.show()

    # 推理
    with torch.no_grad():
        output = net(img.unsqueeze(0)) # 增加batch维度
        output = torch.squeeze(output)
        predict = torch.softmax(output, dim=0)
        predict_cla = torch.argmax(predict).item()

    labellist = ['T恤', '裤子', '套衫', '裙子', '外套', '凉鞋', '汗衫', '运动鞋', '包包', '靴子']
    prediction = labellist[predict_cla]
    probability = predict[predict_cla].item()
    print(f'神经网络猜测图片里是 {prediction}，概率为{probability * 100:.2f}%')

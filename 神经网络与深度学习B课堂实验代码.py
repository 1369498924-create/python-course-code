import torch
import torch.nn as nn

# 模型定义
model = nn.Sequential(
    nn.Embedding(10, 5),                 # 词汇表大小10，嵌入维度5
    nn.RNN(5, 128, nonlinearity='tanh', batch_first=True),
    # RNN输出形状：[batch, seq_len=6, hidden_size=128]
    nn.Flatten(start_dim=1),             # 从第1维开始展平：把 [6,128] → 6*128
    nn.Linear(128 * 6, 5),               # 全连接层，输出5个结点
    nn.Softmax(dim=-1)
)

# 打印模型和参数信息
print("网络模型结构：\n", model)
print("\n模型参数信息：")
for name, param in model.named_parameters():
    print(f"{name}: {param.shape}")

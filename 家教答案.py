import torch
import torch.nn as nn

# 输入张量 [batch, channel, H, W]
x = torch.tensor([[[[1, 1, 0, 1],
                    [3, -3, 4, 2],
                    [2, 0, 1, 3],
                    [4, 2, -1, 0]]]], dtype=torch.float32)

# 最大池化，2×2窗口，步长2，padding=0等价VALID模式
pool = nn.MaxPool2d(kernel_size=(2,2), stride=(2,2), padding=0)
y = pool(x)

print("输出结果:\n", y)
print("输出尺寸:", y.shape)
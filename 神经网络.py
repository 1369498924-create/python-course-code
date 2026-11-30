import torch
import torch.nn as nn
import matplotlib.pyplot as plt

# 1. 输入张量
x = torch.randn(4, 3, 28, 28)
# 2. 卷积+激活
conv = nn.Conv2d(3, 2, 3, stride=1, padding=0)
out = nn.ReLU()(conv(x))
print(out.shape) # torch.Size([4, 2, 26, 26])

# ==========可视化代码==========
# 取出第0张图片，第0通道的特征图
feature_map = out[0,0].detach().numpy()
plt.imshow(feature_map, cmap='gray')
plt.title("Feature Map after Conv") # 英文标题，不会报中文警告
plt.show()

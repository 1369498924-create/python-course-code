import torch
import numpy as np

# empty：开辟内存，不初始化
x = torch.empty(2, 3)

# rand：2行3列，0~1随机浮点数张量
x = torch.rand(2, 3)
print(x[1][2])

# zeros：全0张量
x = torch.zeros(2, 3)

# ones：全1张量
x = torch.ones(2, 3)
for i in range(x.shape[0]):
    for j in range(x.shape[1]):
        print(x[i, j])
print(x.shape[0])
print(x.shape[1])

# 一维张量
x = torch.tensor([1.0, 2.0, 3.0])
for i in np.ndindex(x.shape):
    print(x[i])

# numpy数组转tensor，此时x是一维！
x = torch.from_numpy(np.array([1, 2, 3]))
print(x)
for i in x:
    print(i)

# ==========【报错根源】==========
# 上面这行执行完，x是一维 [1,2,3]
# 下面这两行原本写的 x[0,1] / x[:,1] 对一维张量是非法的！
# 所以我们重新定义一个二维张量，名字还是x，覆盖掉一维的
x = torch.tensor([[1, 2, 3],
                  [4, 5, 6]])

# 索引：访问单个元素
print(x[0, 1])  # tensor(2)

# 切片：获取子张量
print(x[:, 1])   # tensor([2, 5]) - 所有行的第2列
print(x[0:2, 1:3])  # tensor([[2, 3], [5, 6]])

# 高级索引：使用布尔掩码
mask = x > 3
print(x[mask])  # tensor([4, 5, 6])

# 矩阵运算部分
x = torch.tensor([[1, 2], [3, 4]])
y = torch.tensor([[5, 6], [7, 8]])

# 逐元素运算
print(x + y)        # 加法
print(x - y)        # 减法
print(x * y)        # 逐元素乘法（哈达玛积）
print(x / y)        # 除法

# 矩阵乘法
print(torch.matmul(x, y))
print(x @ y)

# 转置
print(x.T)

# 形状变换
print(x.view(1, 4))
print(x.reshape(1, 4))

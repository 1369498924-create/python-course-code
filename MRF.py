import cv2
import numpy as np
import matplotlib.pyplot as plt

# 1. 读取图像并转为二值图
I = cv2.imread('25bcef137f4bf280ed92448fa24e4e5f.png', cv2.IMREAD_GRAYSCALE)
if I is None:
    raise FileNotFoundError("找不到图片，请确认 25bcef137f4bf280ed92448fa24e4e5f.png 和代码放在同一个文件夹！")

_, I1 = cv2.threshold(I, 127, 255, cv2.THRESH_BINARY)

plt.figure(figsize=(12, 9))
plt.subplot(2, 2, 1)
plt.imshow(I1, cmap='gray')
plt.title('Original Binary Image')
plt.axis('off')

# 2. 加入椒盐噪声 (20%)，修正随机采样
J = I.copy()
noise_ratio = 0.2
num_noise = int(noise_ratio * J.size)

# 正确生成二维随机坐标
rows = np.random.randint(0, J.shape[0], num_noise)
cols = np.random.randint(0, J.shape[1], num_noise)
J[rows, cols] = 255 - J[rows, cols]

_, J1 = cv2.threshold(J, 127, 255, cv2.THRESH_BINARY)

plt.subplot(2, 2, 2)
plt.imshow(J1, cmap='gray')
plt.title('Noisy Image (20% salt&pepper)')
plt.axis('off')

# 3. MRF ICM 降噪，Ising 模型，-1 黑，1 白
Y = np.where(J1 == 0, -1, 1).astype(float)
m, n = Y.shape
X = Y.copy()

h = 0
beta = 3.5
eta = 0.1
max_iter = 50  # 增加上限，避免无限循环
iteration = 0

while True:
    tot = 0
    for i in range(1, m - 1):
        for j in range(1, n - 1):
            temp = X[i, j]
            # 邻域四项
            nb = X[i - 1, j] + X[i + 1, j] + X[i, j - 1] + X[i, j + 1]

            # X=-1 的能量
            E1 = h * (-1) - beta * (-1) * nb - eta * (-1) * Y[i, j]
            # X=1 的能量
            E2 = h * (1) - beta * (1) * nb - eta * (1) * Y[i, j]

            if E1 < E2:
                X[i, j] = -1
            else:
                X[i, j] = 1

            if temp != X[i, j]:
                tot += 1

    iteration += 1
    print(f"Iteration {iteration}, changed pixels: {tot}")

    if tot < 1 or iteration >= max_iter:
        break

# 转回 0~255
J2 = np.where(X == -1, 0, 255).astype(np.uint8)

plt.subplot(2, 2, 3)
plt.imshow(J2, cmap='gray')
plt.title('MRF Denoised Result (ICM)')
plt.axis('off')

# 增加一个对比：简单中值滤波，方便对比效果
median_denoised = cv2.medianBlur(J1, 3)
plt.subplot(2, 2, 4)
plt.imshow(median_denoised, cmap='gray')
plt.title('Median Filter (Reference)')
plt.axis('off')

plt.tight_layout()
plt.show()

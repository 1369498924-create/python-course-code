import numpy as np
import matplotlib.pyplot as plt
# 修复中文乱码
plt.rcParams["font.family"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False
from sklearn.datasets import load_digits
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

# ====================== 1. 数据探索与标准化 ======================
digits = load_digits()
X_raw = digits.data  # shape (1797, 64)
y = digits.target
print(f"原始数据形状：{X_raw.shape}，标签形状：{y.shape}")
print(f"标签类别：{np.unique(y)}")

# 标准化（PCA对量纲敏感）
scaler = StandardScaler()
X = scaler.fit_transform(X_raw)

# ====================== 2. 方差贡献率分析 ======================
# 先拟合全部主成分，看累计方差
pca_full = PCA().fit(X)
explained_ratio = pca_full.explained_variance_ratio_
cum_ratio = np.cumsum(explained_ratio)

plt.figure(figsize=(8, 4))
plt.plot(range(1, len(explained_ratio)+1), cum_ratio, marker='o', markersize=2)
plt.axhline(y=0.8, color='r', linestyle='--', label='80%信息阈值')
plt.xlabel('主成分数量')
plt.ylabel('累计方差贡献率')
plt.title('PCA累计方差贡献率曲线')
plt.grid(True, alpha=0.3)
plt.legend()
plt.show()
print(f"前2个主成分方差贡献率之和：{cum_ratio[1]:.4f}")

# ====================== 3. 降维到2维 + 可视化 ======================
pca_2d = PCA(n_components=2)
X_2d = pca_2d.fit_transform(X)
print(f"降维后数据形状：{X_2d.shape}")

plt.figure(figsize=(8,6))
scatter = plt.scatter(X_2d[:,0], X_2d[:,1], c=y, cmap="tab10", alpha=0.7, s=20)
plt.colorbar(scatter, label="手写数字标签")
plt.xlabel(f"PC1（贡献率 {explained_ratio[0]:.3f}）")
plt.ylabel(f"PC2（贡献率 {explained_ratio[1]:.3f}）")
plt.title("64维手写数字 PCA降维至2维散点图")
plt.grid(alpha=0.3)
plt.show()

# ====================== 4. 主成分载荷分析（Eigendigit 特征数字） ======================
# components_就是载荷矩阵：主成分方向向量，reshape回8*8图像
pc1 = pca_2d.components_[0].reshape(8,8)
pc2 = pca_2d.components_[1].reshape(8,8)

fig, (ax1, ax2) = plt.subplots(1,2, figsize=(6,3))
im1 = ax1.imshow(pc1, cmap="gray")
ax1.set_title("PC1 载荷图（第一主成分）")
ax1.set_xticks([])
ax1.set_yticks([])
im2 = ax2.imshow(pc2, cmap="gray")
ax2.set_title("PC2 载荷图（第二主成分）")
ax2.set_xticks([])
ax2.set_yticks([])
plt.colorbar(im1, ax=ax1, shrink=0.8)
plt.colorbar(im2, ax=ax2, shrink=0.8)
plt.suptitle("主成分载荷可视化（特征数字）")
plt.tight_layout()
plt.show()

# ====================== 5. 降维重建、效果对比（原图 vs 2维PCA重建） ======================
X_recon = pca_2d.inverse_transform(X_2d)
# 反标准化回原始像素尺度
X_recon = scaler.inverse_transform(X_recon)

# 随机选6张图对比
idx_sample = [0, 100, 200, 300, 400, 500]
fig, axes = plt.subplots(2, 6, figsize=(12,4))
for col, idx in enumerate(idx_sample):
    # 原图
    axes[0,col].imshow(X_raw[idx].reshape(8,8), cmap="gray_r")
    axes[0,col].set_title(f'原图 {y[idx]}')
    axes[0,col].axis("off")
    # PCA重建图
    axes[1,col].imshow(X_recon[idx].reshape(8,8), cmap="gray_r")
    axes[1,col].set_title(f'重建 {y[idx]}')
    axes[1,col].axis("off")
plt.suptitle("原图 VS 2维PCA重建图像对比", y=1.02)
plt.tight_layout()
plt.show()

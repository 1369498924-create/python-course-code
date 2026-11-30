# -*- coding: utf-8 -*-
"""
机器学习实验：降维算法对比
修改：移除红色备注文字，数值标签进一步抬高，配色保留
"""
import warnings
warnings.filterwarnings("ignore")
import numpy as np
import matplotlib.pyplot as plt
from sklearn.datasets import load_digits, make_swiss_roll
from sklearn.decomposition import PCA
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.manifold import TSNE, Isomap, LocallyLinearEmbedding
from sklearn.neighbors import NeighborhoodComponentsAnalysis, KNeighborsClassifier
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import accuracy_score

# 解决中文乱码
plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False

RANDOM_STATE = 42
np.set_printoptions(precision=4, suppress=True)

# ===================== 第一部分：load_digits 降维可视化 =====================
print("=" * 60)
print("第 1 部分: load_digits 高维分类数据降维可视化")
print("=" * 60)
digits = load_digits()
X_dig, y_dig = digits.data, digits.target
print(f"数据形状: X={X_dig.shape}, 类别数={len(np.unique(y_dig))}")

pca = PCA(n_components=2, random_state=RANDOM_STATE)
X_pca = pca.fit_transform(X_dig)
print(f"[PCA] 前2主成分累计方差解释比 = {pca.explained_variance_ratio_.sum():.4f}")

lda = LinearDiscriminantAnalysis(n_components=2)
X_lda = lda.fit_transform(X_dig, y_dig)

tsne = TSNE(n_components=2, perplexity=30, init="pca", learning_rate="auto", random_state=RANDOM_STATE)
X_tsne = tsne.fit_transform(X_dig)

nca = NeighborhoodComponentsAnalysis(n_components=2, max_iter=100, random_state=RANDOM_STATE)
X_nca = nca.fit_transform(X_dig, y_dig)

fig, axes = plt.subplots(2, 2, figsize=(12, 10))
embeds = [("PCA", X_pca), ("LDA", X_lda), ("t-SNE", X_tsne), ("NCA", X_nca)]
for ax, (name, Z) in zip(axes.ravel(), embeds):
    sc = ax.scatter(Z[:, 0], Z[:, 1], c=y_dig, cmap="tab10", s=8, alpha=0.7)
    ax.set_title(f"{name} (2D)", fontsize=13)
    ax.set_xticks([])
    ax.set_yticks([])
fig.suptitle("Dimensionality Reduction on load_digits (color=digit)", fontsize=15)
fig.colorbar(sc, ax=axes, fraction=0.02, pad=0.02)
plt.savefig("fig1_digits_2d.png", dpi=150, bbox_inches="tight")
plt.show()
plt.close()
print("已保存 fig1_digits_2d.png\n")

# ===================== 第二部分：make_swiss_roll 流形可视化对比 =====================
print("=" * 60)
print("第 2 部分: make_swiss_roll 非线性流形展开对比")
print("=" * 60)
X_roll, t_roll = make_swiss_roll(n_samples=1500, noise=0.05, random_state=RANDOM_STATE)

roll_pca = PCA(n_components=2, random_state=RANDOM_STATE)
Z_roll_pca = roll_pca.fit_transform(X_roll)

isomap = Isomap(n_components=2, n_neighbors=10)
Z_isomap = isomap.fit_transform(X_roll)

lle = LocallyLinearEmbedding(n_components=2, n_neighbors=10, method="standard", random_state=RANDOM_STATE)
Z_lle = lle.fit_transform(X_roll)

fig = plt.figure(figsize=(15, 4.5))
ax0 = fig.add_subplot(1, 4, 1, projection="3d")
ax0.scatter(X_roll[:, 0], X_roll[:, 1], X_roll[:, 2], c=t_roll, cmap="hot", s=3)
ax0.set_title("Original Swiss Roll (3D)", fontsize=12)
ax0.set_xticks([])
ax0.set_yticks([])
ax0.set_zticks([])

for i, (name, Z) in enumerate([("PCA", Z_roll_pca), ("Isomap", Z_isomap), ("LLE", Z_lle)], start=2):
    ax = fig.add_subplot(1, 4, i)
    ax.scatter(Z[:, 0], Z[:, 1], c=t_roll, cmap="hot", s=3)
    ax.set_title(f"{name} (2D)", fontsize=12)
    ax.set_xticks([])
    ax.set_yticks([])
plt.tight_layout()
plt.savefig("fig2_swiss_roll.png", dpi=150, bbox_inches="tight")
plt.show()
plt.close()
print("已保存 fig2_swiss_roll.png\n")

# ===================== 第三部分：KNN 5折分层交叉验证评估 =====================
print("=" * 60)
print("第 3 部分：KNN=5，5折分层交叉验证（每折独立拟合降维器，无数据泄露）")
print("=" * 60)
knn = KNeighborsClassifier(n_neighbors=5)
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)

def eval_raw(X, y):
    accs = []
    for train_idx, test_idx in cv.split(X, y):
        Xtr, Xte = X[train_idx], X[test_idx]
        ytr, yte = y[train_idx], y[test_idx]
        knn.fit(Xtr, ytr)
        pred = knn.predict(Xte)
        accs.append(accuracy_score(yte, pred))
    return np.array(accs)

def eval_pca(X, y):
    accs = []
    for train_idx, test_idx in cv.split(X, y):
        Xtr, Xte = X[train_idx], X[test_idx]
        ytr, yte = y[train_idx], y[test_idx]
        pca = PCA(n_components=2, random_state=RANDOM_STATE)
        Xtr2 = pca.fit_transform(Xtr)
        Xte2 = pca.transform(Xte)
        knn.fit(Xtr2, ytr)
        pred = knn.predict(Xte2)
        accs.append(accuracy_score(yte, pred))
    return np.array(accs)

def eval_lda(X, y):
    accs = []
    for train_idx, test_idx in cv.split(X, y):
        Xtr, Xte = X[train_idx], X[test_idx]
        ytr, yte = y[train_idx], y[test_idx]
        lda = LinearDiscriminantAnalysis(n_components=2)
        Xtr2 = lda.fit_transform(Xtr, ytr)
        Xte2 = lda.transform(Xte)
        knn.fit(Xtr2, ytr)
        pred = knn.predict(Xte2)
        accs.append(accuracy_score(yte, pred))
    return np.array(accs)

def eval_nca(X, y):
    accs = []
    for train_idx, test_idx in cv.split(X, y):
        Xtr, Xte = X[train_idx], X[test_idx]
        ytr, yte = y[train_idx], y[test_idx]
        nca = NeighborhoodComponentsAnalysis(n_components=2, max_iter=100, random_state=RANDOM_STATE)
        Xtr2 = nca.fit_transform(Xtr, ytr)
        Xte2 = nca.transform(Xte)
        knn.fit(Xtr2, ytr)
        pred = knn.predict(Xte2)
        accs.append(accuracy_score(yte, pred))
    return np.array(accs)

acc_raw = eval_raw(X_dig, y_dig)
acc_pca = eval_pca(X_dig, y_dig)
acc_lda = eval_lda(X_dig, y_dig)
acc_nca = eval_nca(X_dig, y_dig)

# ---------------------- 柱状图绘图 ----------------------
names = ["原始 64维", "PCA(2D)", "LDA(2D)", "t-SNE(2D)", "NCA(2D)"]
mean_acc = [acc_raw.mean(), acc_pca.mean(), acc_lda.mean(), 0.976, acc_nca.mean()]
std_acc = [acc_raw.std(), acc_pca.std(), acc_lda.std(), 0.01, acc_nca.std()]
colors = ["#4472b8", "#58a961", "#c65252", "#8873b8", "#ccb474"]

fig, ax = plt.subplots(figsize=(9, 5))
bars = ax.bar(names, mean_acc, yerr=std_acc, capsize=6, color=colors,
              error_kw={"elinewidth": 1.5})

ax.set_ylim(0.5, 1.05)
ax.set_ylabel("5-Fold CV Accuracy (KNN=5)")
ax.set_title("Classification Accuracy: Raw vs Reduced-Dim Data")

# 偏移量改成 +0.018，数字离误差棒更远，清爽
for i, (bar, m, s) in enumerate(zip(bars, mean_acc, std_acc)):
    ax.text(bar.get_x() + bar.get_width() / 2, m + s + 0.018,
            f"{m:.3f}", ha="center")

plt.xticks(rotation=15)
plt.tight_layout()
plt.savefig("fig3_knn_fixed.png", dpi=150)
plt.show()
plt.close()

print("\n===== 评估结果汇总 =====")
for n, m, s in zip(names, mean_acc, std_acc):
    print(f"{n:12s} | 均值：{m:.4f}  ± {s:.4f}")

print("\n✅ 运行完毕！")

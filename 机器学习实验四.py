import matplotlib
matplotlib.use("TkAgg")

import time
import numpy as np
import matplotlib.pyplot as plt
from sklearn.datasets import load_breast_cancer, load_digits
from sklearn.preprocessing import StandardScaler
from sklearn.feature_selection import (VarianceThreshold, SelectKBest, chi2,
                                       RFE, SelectFromModel)
from sklearn.tree import DecisionTreeClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score
from sklearn.decomposition import DictionaryLearning

# 修复负号显示乱码
plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False

# ===================== 准备工作：加载并预处理乳腺癌数据集 =====================
cancer = load_breast_cancer()
X_cancer, y_cancer = cancer.data, cancer.target
scaler = StandardScaler()
X_scaled = scaler.fit_transform(X_cancer)
base_clf = LogisticRegression(max_iter=5000, random_state=42)

# ===================== 第一部分：过滤式特征选择 方差过滤 + 卡方检验 =====================
print("==========第一部分：过滤式特征选择==========")
# 1 全特征基准
start = time.time()
score_all = cross_val_score(base_clf, X_scaled, y_cancer, cv=5).mean()
time_all = time.time() - start
n_all = X_scaled.shape[1]
print(f"全特征：特征数={n_all}, 5折交叉验证准确率={score_all:.4f}, 耗时={time_all:.4f}s")

# 2 方差过滤粗筛
vt = VarianceThreshold(threshold=0.0)
X_vt = vt.fit_transform(X_scaled)
start = time.time()
score_vt = cross_val_score(base_clf, X_vt, y_cancer, cv=5).mean()
time_vt = time.time() - start
n_vt = X_vt.shape[1]
print(f"方差过滤后：特征数={n_vt}, 准确率={score_vt:.4f}, 耗时={time_vt:.4f}s")

# 3 卡方检验精选前10个特征
X_vt_nonneg = X_vt - np.min(X_vt, axis=0)
skb = SelectKBest(chi2, k=10)
X_chi2 = skb.fit_transform(X_vt_nonneg, y_cancer)
start = time.time()
score_chi2 = cross_val_score(base_clf, X_chi2, y_cancer, cv=5).mean()
time_chi2 = time.time() - start
n_chi2 = X_chi2.shape[1]
print(f"方差过滤+卡方选10特征：特征数={n_chi2}, 准确率={score_chi2:.4f}, 耗时={time_chi2:.4f}s")


# ===================== 第二部分：包裹式特征选择 RFE递归特征消除 =====================
print("\n==========第二部分：包裹式 RFE递归特征消除==========")
rfe_estimator = DecisionTreeClassifier(random_state=42)
rfe = RFE(estimator=rfe_estimator, n_features_to_select=10, step=1)

start = time.time()
X_rfe = rfe.fit_transform(X_scaled, y_cancer)
time_rfe_select = time.time() - start
score_rfe = cross_val_score(base_clf, X_rfe, y_cancer, cv=5).mean()
n_rfe = X_rfe.shape[1]
print(f"RFE选出10特征：特征数={n_rfe}, 准确率={score_rfe:.4f}, 特征选择耗时={time_rfe_select:.4f}s")
print(f"对比过滤式卡方耗时 {time_chi2:.4f}s，可以看到RFE耗时明显更大")


# ===================== 第三部分：嵌入式特征选择 L1正则，遍历C，绘图弹窗 =====================
print("\n==========第三部分：嵌入式 L1正则化特征选择==========")
c_values = [0.01, 0.1, 1, 100]
feature_counts = []
accuracies = []

for c in c_values:
    l1_model = LogisticRegression(penalty="l1", solver="liblinear", C=c, max_iter=5000, random_state=42)
    selector = SelectFromModel(l1_model)
    X_emb = selector.fit_transform(X_scaled, y_cancer)
    n_feat = X_emb.shape[1]
    feature_counts.append(n_feat)
    acc = cross_val_score(base_clf, X_emb, y_cancer, cv=5).mean()
    accuracies.append(acc)
    print(f"C={c:6.2f} | 保留特征数={n_feat} | 交叉验证准确率={acc:.4f}")

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4))
ax1.plot(c_values, feature_counts, marker="o", linewidth=2)
ax1.set_title("正则系数C — 保留特征数量")
ax1.set_xlabel("C（逻辑回归正则系数）")
ax1.set_ylabel("保留特征数目")
ax1.set_xscale("log")
ax1.grid(True)

ax2.plot(c_values, accuracies, marker="s", c="orange", linewidth=2)
ax2.set_title("正则系数C — 分类准确率")
ax2.set_xlabel("C（逻辑回归正则系数）")
ax2.set_ylabel("5折交叉验证准确率")
ax2.set_xscale("log")
ax2.grid(True)
plt.tight_layout()
plt.show()
plt.close("all")


# ===================== 第四部分：字典学习 手写数字数据集稀疏表示与重构 =====================
print("\n==========第四部分：字典学习 手写数字稀疏表示重构==========")
print("字典学习正在训练，请稍候......")
digits = load_digits()
X_digits = digits.data
y_digits = digits.target

# n_jobs=1：关闭多进程！解决中文用户名joblib编码报错
dict_learner = DictionaryLearning(n_components=20, alpha=0.1, max_iter=200, random_state=42, n_jobs=1)
X_sparse = dict_learner.fit_transform(X_digits)
dictionary = dict_learner.components_
print("字典学习训练完成！")

# 可视化字典原子
plt.figure(figsize=(10, 6))
for i in range(20):
    ax = plt.subplot(4, 5, i+1)
    plt.imshow(dictionary[i].reshape(8,8), cmap="gray")
    plt.xticks([])
    plt.yticks([])
plt.suptitle("字典学习 — 20个字典原子", fontsize=14)
plt.tight_layout()
plt.show()
plt.close("all")

# 图像重构对比
X_reconstruct = X_sparse @ dictionary
sample_idx = 0
origin_img = X_digits[sample_idx].reshape(8,8)
recon_img = X_reconstruct[sample_idx].reshape(8,8)

plt.figure(figsize=(8,4))
plt.subplot(1,2,1)
plt.imshow(origin_img, cmap="gray")
plt.title("原始图像")
plt.axis("off")

plt.subplot(1,2,2)
plt.imshow(recon_img, cmap="gray")
plt.title("字典学习重构图像")
plt.axis("off")
plt.tight_layout()
plt.show()
plt.close("all")

recon_error = np.mean(np.sum((X_digits - X_reconstruct)**2, axis=1))
print(f"\n平均重构误差：{recon_error:.4f}")
print("全部实验执行完毕。")

import matplotlib
matplotlib.use("TkAgg")
matplotlib.rcParams["font.sans-serif"] = ["SimHei"]
matplotlib.rcParams["axes.unicode_minus"] = False

import time
import matplotlib.pyplot as plt
import numpy as np

from sklearn.datasets import load_breast_cancer
from sklearn.tree import DecisionTreeClassifier
from sklearn.feature_selection import RFE
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score

# 加载数据
X, y = load_breast_cancer(return_X_y=True)

# ---------------------- RFE 包裹式特征选择 ----------------------
start_rfe = time.time()
estimator = DecisionTreeClassifier(random_state=42)
rfe = RFE(estimator=estimator, n_features_to_select=10, step=1)
X_rfe = rfe.fit_transform(X, y)
time_rfe = time.time() - start_rfe

print(f"RFE 耗时：{time_rfe:.4f} s")
print("被选中特征的掩码：", rfe.support_)
print("特征排名（1=选中）：", rfe.ranking_)

# ---------------------- 逻辑回归 + 5折交叉验证 ----------------------
lr = LogisticRegression(max_iter=300, solver="liblinear")
cv_scores = cross_val_score(lr, X_rfe, y, cv=5, scoring="accuracy")

print("\n5 折交叉验证准确率：", cv_scores)
print(f"平均准确率：{np.mean(cv_scores):.4f}，标准差：{np.std(cv_scores):.4f}")

# ---------------------- 可视化 ----------------------
plt.figure(figsize=(8, 5))
plt.bar(range(1, 6), cv_scores, color="#4472C4")
plt.ylim(0.85, 1.0)
for idx, val in enumerate(cv_scores):
    plt.text(idx + 1, val + 0.003, f"{val:.4f}", ha="center")
plt.xticks([1, 2, 3, 4, 5])
plt.xlabel("折数")
plt.ylabel("准确率")
plt.title("RFE 选出 10 特征，逻辑回归五折交叉验证结果")
plt.tight_layout()
plt.savefig("rfe_result.png", dpi=300)
plt.show()

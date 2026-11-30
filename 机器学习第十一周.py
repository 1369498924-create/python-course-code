import time
import matplotlib
matplotlib.use('TkAgg')
import matplotlib.pyplot as plt
from sklearn.datasets import load_breast_cancer
from sklearn.model_selection import train_test_split, cross_val_score
from sklearn.tree import DecisionTreeClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.feature_selection import RFE

plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False

# 加载数据集
data = load_breast_cancer()
X, y = data.data, data.target
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

# RFE 包裹式特征选择，基模型决策树，保留 10 个特征
rfe_estimator = DecisionTreeClassifier(random_state=42)
start_rfe = time.time()
rfe = RFE(estimator=rfe_estimator, n_features_to_select=10)
X_train_rfe = rfe.fit_transform(X_train, y_train)
X_test_rfe = rfe.transform(X_test)
time_rfe = time.time() - start_rfe

# 使用筛选出的 10 个特征训练逻辑回归，5 折交叉验证
lr = LogisticRegression(max_iter=5000, random_state=42)
cv_scores = cross_val_score(lr, X_train_rfe, y_train, cv=5)
cv_mean = cv_scores.mean()

# 基准：全部 30 特征的五折交叉验证，用于对比
lr_base = LogisticRegression(max_iter=5000, random_state=42)
cv_base = cross_val_score(lr_base, X_train, y_train, cv=5).mean()

# 控制台输出
print("===== RFE 包裹式特征选择结果 =====")
print(f"RFE 运行耗时：{time_rfe:.4f} s")
print(f"保留特征数量：10")
print(f"筛选后 5 折交叉验证平均准确率：{cv_mean:.4f}")
print(f"全部特征 5 折交叉验证平均准确率：{cv_base:.4f}")

# 绘图弹窗
labels = ["全部特征", "RFE选出10个特征"]
acc_list = [cv_base, cv_mean]

fig, ax = plt.subplots(figsize=(8, 5))
bars = ax.bar(labels, acc_list, color=["#4472C4", "#ED7D31"])
ax.set_ylim(0.85, 1.0)
ax.set_title("五折交叉验证准确率对比")
ax.set_ylabel("平均准确率")
for bar, val in zip(bars, acc_list):
    ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.003,
            f"{val:.4f}", ha="center")

plt.tight_layout()
plt.show()

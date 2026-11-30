import numpy as np
import matplotlib.pyplot as plt
from sklearn.datasets import make_moons, make_circles
from sklearn.cluster import DBSCAN, KMeans
from sklearn.preprocessing import StandardScaler

# -------------------------- 配置中文显示 --------------------------
plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False

# -------------------------- 1. 生成数据集 --------------------------
X_moon, _ = make_moons(n_samples=300, noise=0.1, random_state=42)
X_circle, _ = make_circles(n_samples=300, noise=0.08, factor=0.5, random_state=42)

scaler = StandardScaler()
X_moon_scaled = scaler.fit_transform(X_moon)
X_circle_scaled = scaler.fit_transform(X_circle)

# -------------------------- 2. 创建总画布 --------------------------
fig = plt.figure(figsize=(16, 14))
gs = fig.add_gridspec(4, 4)

# -------------------------- 第一行：原始数据 + DBSCAN聚类结果 --------------------------
# 1. 双月原始数据
ax1 = fig.add_subplot(gs[0, 0])
ax1.scatter(X_moon[:, 0], X_moon[:, 1], s=20)
ax1.set_title("双月数据集")

# 2. 同心圆原始数据
ax2 = fig.add_subplot(gs[0, 1])
ax2.scatter(X_circle[:, 0], X_circle[:, 1], s=20)
ax2.set_title("同心圆数据集")

# 3. 双月 DBSCAN
ax3 = fig.add_subplot(gs[0, 2])
db_moon = DBSCAN(eps=0.3, min_samples=5).fit(X_moon_scaled)
labels_moon = db_moon.labels_
ax3.scatter(X_moon_scaled[:, 0], X_moon_scaled[:, 1], c=labels_moon, s=30, cmap="coolwarm")
ax3.set_title("双月 DBSCAN, eps=0.3")

# 4. 同心圆 DBSCAN
ax4 = fig.add_subplot(gs[0, 3])
db_circle = DBSCAN(eps=0.25, min_samples=5).fit(X_circle_scaled)
labels_circle = db_circle.labels_
ax4.scatter(X_circle_scaled[:, 0], X_circle_scaled[:, 1], c=labels_circle, s=30, cmap="coolwarm")
ax4.set_title("同心圆 DBSCAN, eps=0.25")

# -------------------------- 第二、三行：不同 eps 对比 --------------------------
eps_list = [0.1, 0.2, 0.3, 0.4]

for i, eps in enumerate(eps_list):
    ax = fig.add_subplot(gs[1, i])
    labels = DBSCAN(eps=eps, min_samples=5).fit_predict(X_moon_scaled)
    ax.scatter(X_moon_scaled[:, 0], X_moon_scaled[:, 1], c=labels, s=25, cmap="coolwarm")
    ax.set_title(f"双月 eps={eps}")

for i, eps in enumerate(eps_list):
    ax = fig.add_subplot(gs[2, i])
    labels = DBSCAN(eps=eps, min_samples=5).fit_predict(X_circle_scaled)
    ax.scatter(X_circle_scaled[:, 0], X_circle_scaled[:, 1], c=labels, s=25, cmap="coolwarm")
    ax.set_title(f"同心圆 eps={eps}")

# -------------------------- 第四行：KMeans vs DBSCAN 决策边界 --------------------------
def plot_decision_boundary(model, X, ax, title, is_dbscan=False):
    h = 0.02
    x_min, x_max = X[:, 0].min() - 0.5, X[:, 0].max() + 0.5
    y_min, y_max = X[:, 1].min() - 0.5, X[:, 1].max() + 0.5
    xx, yy = np.meshgrid(np.arange(x_min, x_max, h),
                         np.arange(y_min, y_max, h))
    grid = np.c_[xx.ravel(), yy.ravel()]

    if is_dbscan:
        train_label = model.fit_predict(X)
        ax.scatter(X[:, 0], X[:, 1], c=train_label, s=30, cmap="coolwarm")
    else:
        model.fit(X)
        pred = model.predict(grid)
        pred = pred.reshape(xx.shape)
        ax.contourf(xx, yy, pred, alpha=0.3, cmap="coolwarm")
        ax.scatter(X[:, 0], X[:, 1], c=model.labels_, s=30, cmap="coolwarm")
    ax.set_title(title)

ax5 = fig.add_subplot(gs[3, 0])
km = KMeans(n_clusters=2, random_state=42, n_init="auto")
plot_decision_boundary(km, X_moon_scaled, ax5, "KMeans 决策边界", is_dbscan=False)

ax6 = fig.add_subplot(gs[3, 1])
db = DBSCAN(eps=0.3, min_samples=5)
plot_decision_boundary(db, X_moon_scaled, ax6, "DBSCAN 聚类", is_dbscan=True)

ax7 = fig.add_subplot(gs[3, 2])
km_circle = KMeans(n_clusters=2, random_state=42, n_init="auto")
plot_decision_boundary(km_circle, X_circle_scaled, ax7, "KMeans 同心圆", is_dbscan=False)

ax8 = fig.add_subplot(gs[3, 3])
db_circle2 = DBSCAN(eps=0.25, min_samples=5)
plot_decision_boundary(db_circle2, X_circle_scaled, ax8, "DBSCAN 同心圆", is_dbscan=True)

# -------------------------- 总标题与布局调整 --------------------------
fig.suptitle("DBSCAN聚类随堂作业结果汇总", fontsize=16, fontweight="bold")
plt.tight_layout(rect=[0, 0, 1, 0.97])
plt.show()

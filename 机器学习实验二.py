# =========================================================
# 聚类算法实验：KMeans + DBSCAN + 层次聚类
# =========================================================

import numpy as np
import matplotlib.pyplot as plt
from sklearn.datasets import load_iris, make_moons, make_circles
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans, DBSCAN, AgglomerativeClustering
from sklearn.metrics import silhouette_score, adjusted_rand_score
from scipy.cluster.hierarchy import dendrogram, linkage

plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False


# =========================================================
# 1. KMeans：Iris数据集 + 肘部法确定K
# =========================================================

iris = load_iris()
X = iris.data
y = iris.target
X_std = StandardScaler().fit_transform(X)

# 肘部法
inertia = []
for k in range(1, 10):
    model = KMeans(n_clusters=k, random_state=42, n_init=10)
    model.fit(X_std)
    inertia.append(model.inertia_)

plt.plot(range(1, 10), inertia, 'o-')
plt.xlabel('聚类数 K')
plt.ylabel('SSE')
plt.title('KMeans肘部法')
plt.show()

# 根据肘部图选择 K=3
kmeans = KMeans(n_clusters=3, random_state=42, n_init=10)
k_labels = kmeans.fit_predict(X_std)

plt.scatter(X_std[:, 0], X_std[:, 1], c=k_labels, cmap='viridis')
plt.xlabel('特征1')
plt.ylabel('特征2')
plt.title('KMeans聚类结果')
plt.show()


# =========================================================
# 2. DBSCAN：Moons 和 Circles
# =========================================================

moons, _ = make_moons(n_samples=300, noise=0.08, random_state=42)
circles, _ = make_circles(n_samples=300, noise=0.05,
                          factor=0.5, random_state=42)

moons = StandardScaler().fit_transform(moons)
circles = StandardScaler().fit_transform(circles)


# 不同 eps 和 min_samples 参数进行比较
def dbscan_compare(X, title, params):
    plt.figure(figsize=(12, 8))

    for i, (eps, min_samples) in enumerate(params, 1):
        model = DBSCAN(eps=eps, min_samples=min_samples)
        labels = model.fit_predict(X)

        plt.subplot(2, 2, i)
        plt.scatter(X[:, 0], X[:, 1], c=labels, cmap='viridis')
        plt.title(f'{title}: eps={eps}, min_samples={min_samples}')

    plt.tight_layout()
    plt.show()


# Moons参数实验
dbscan_compare(
    moons,
    'Moons DBSCAN',
    [(0.2, 3), (0.3, 5), (0.4, 5), (0.3, 10)]
)

# Circles参数实验
dbscan_compare(
    circles,
    'Circles DBSCAN',
    [(0.15, 3), (0.2, 5), (0.25, 5), (0.2, 10)]
)


# =========================================================
# 3. KMeans 和 DBSCAN 对比
# =========================================================

def compare_kmeans_dbscan(X, title):
    km = KMeans(n_clusters=2, random_state=42, n_init=10)
    db = DBSCAN(eps=0.3, min_samples=5)

    km_labels = km.fit_predict(X)
    db_labels = db.fit_predict(X)

    plt.figure(figsize=(10, 4))

    plt.subplot(1, 2, 1)
    plt.scatter(X[:, 0], X[:, 1], c=km_labels, cmap='viridis')
    plt.title(title + ' - KMeans')

    plt.subplot(1, 2, 2)
    plt.scatter(X[:, 0], X[:, 1], c=db_labels, cmap='viridis')
    plt.title(title + ' - DBSCAN')

    plt.tight_layout()
    plt.show()


compare_kmeans_dbscan(moons, 'Moons')
compare_kmeans_dbscan(circles, 'Circles')


# =========================================================
# 4. 层次聚类：AgglomerativeClustering + 树状图
# =========================================================

agg = AgglomerativeClustering(n_clusters=3)
agg_labels = agg.fit_predict(X_std)

plt.scatter(X_std[:, 0], X_std[:, 1],
            c=agg_labels, cmap='viridis')
plt.xlabel('特征1')
plt.ylabel('特征2')
plt.title('层次聚类结果')
plt.show()

# 绘制树状图
Z = linkage(X_std, method='ward')

plt.figure(figsize=(10, 5))
dendrogram(Z, truncate_mode='lastp', p=20)
plt.title('层次聚类树状图')
plt.xlabel('样本/簇')
plt.ylabel('距离')
plt.show()


# =========================================================
# 5. 三种算法评价：轮廓系数 + ARI
# =========================================================

# DBSCAN
db = DBSCAN(eps=0.5, min_samples=5)
db_labels = db.fit_predict(X_std)

# 三种算法标签
models = {
    'KMeans': k_labels,
    'DBSCAN': db_labels,
    'Agglomerative': agg_labels
}

results = []

for name, labels in models.items():

    # 轮廓系数：至少需要两个有效簇
    valid = labels != -1
    if len(set(labels[valid])) >= 2:
        sil = silhouette_score(X_std[valid], labels[valid])
    else:
        sil = np.nan

    # ARI
    ari = adjusted_rand_score(y, labels)

    results.append([name, sil, ari])
    print(f'{name}: 轮廓系数={sil:.3f}, ARI={ari:.3f}')


# =========================================================
# 6. 评价指标可视化
# =========================================================

names = [r[0] for r in results]
silhouette = [r[1] for r in results]
ari = [r[2] for r in results]

x = np.arange(len(names))
width = 0.35

plt.bar(x - width/2, silhouette, width, label='轮廓系数')
plt.bar(x + width/2, ari, width, label='ARI')

plt.xticks(x, names)
plt.ylabel('评价值')
plt.title('三种聚类算法性能比较')
plt.legend()
plt.show()
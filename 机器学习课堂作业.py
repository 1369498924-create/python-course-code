# 导入需要的包
import matplotlib.pyplot as plt
from sklearn import datasets
from sklearn.manifold import TSNE

# ========== 1.加载鸢尾花数据集 ==========
iris_data = datasets.load_iris()
features = iris_data.data
labels = iris_data.target
label_names = iris_data.target_names

# ========== 2.构建t-SNE降维模型 ==========
tsne_model = TSNE(n_components=2, perplexity=20, random_state=10, max_iter=1000)
features_2d = tsne_model.fit_transform(features)

# ========== 3.绘制可视化图 ==========
plt.rcParams['font.sans-serif'] = ['SimHei']  # 支持中文
plt.rcParams['axes.unicode_minus'] = False # 解决负号显示方框
plt.figure(figsize=(9,7))
scatter = plt.scatter(features_2d[:,0], features_2d[:,1], c=labels, s=60, alpha=0.8, cmap='plasma')

plt.title("鸢尾花数据集 t-SNE 二维降维可视化", fontsize=14)
plt.xlabel("t-SNE 维度1")
plt.ylabel("t-SNE 维度2")

# =====修复图例代码=====
handles = scatter.legend_elements()[0]
plt.legend(handles=handles, labels=label_names, title="花种类")

plt.grid(alpha=0.3)
plt.savefig("iris_tsne_2.png", dpi=300, bbox_inches="tight")
plt.show()

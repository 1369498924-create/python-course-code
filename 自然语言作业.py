# ======================（1）数据读取 加载库 ======================
import pandas as pd
import numpy as np
import jieba
from wordcloud import WordCloud
import matplotlib.pyplot as plt
from sklearn.model_selection import train_test_split, GridSearchCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier
from sklearn.neighbors import KNeighborsClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.decomposition import PCA, TruncatedSVD
from sklearn.cluster import KMeans, AgglomerativeClustering
from collections import Counter
from PIL import Image
import re
import warnings
warnings.filterwarnings("ignore")

plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False

# ============ 【正确路径 用户名：方越】 ============
base_path = r"C:\Users\方越\Desktop\自然语言\data\data"
news_path = base_path + r"\news.csv"
dic_path = base_path + r"\newdic1.txt"
stop_path = base_path + r"\stopword.txt"
bg_path = base_path + r"\background.jpg"

# ============ 修复：数据集无表头，手动指定两列 ============
df = pd.read_csv(news_path, encoding="utf-8", header=None)
df.columns = ["content", "label"]
print("原始数据形状：", df.shape)
print(df.head())

# ======================（2）文本预处理 ======================
# ①抽取新闻内容，去重、脱敏（题目说明无缺失值）
text_df = df[["content", "label"]].copy()
# 内容去重
text_df = text_df.drop_duplicates(subset="content")
print("去重后数据形状：", text_df.shape)

# 脱敏函数：手机号、网址
def desensitize(text):
    text = str(text)
    text = re.sub(r'1[3-9]\d{9}', "[手机号]", text)
    text = re.sub(r'http[s]?://\S+', "[链接]", text)
    return text
text_df["content"] = text_df["content"].apply(desensitize)

# ②加载自定义词典 newdic1.txt
jieba.load_userdict(dic_path)

# 加载停用词 stopword.txt 【这里改成gbk编码！！】
def load_stopwords(path):
    sw = set()
    with open(path, "r", encoding="gbk") as f:
        for line in f:
            w = line.strip()
            if w:
                sw.add(w)
    return sw
stop_words = load_stopwords(stop_path)

# 分词+过滤停用词
def cut_and_filter(text):
    words = jieba.lcut(str(text))
    words = [w for w in words if w not in stop_words and len(w.strip())>1]
    return words
text_df["words"] = text_df["content"].apply(cut_and_filter)

# ④lambda+apply 删除分词后的空列表
text_df["words_len"] = text_df["words"].apply(lambda x: len(x))
text_df = text_df[text_df["words_len"] > 0].reset_index(drop=True)
print("删除空文本后数据形状：", text_df.shape)

# ⑤自定义函数统计词频，保留每个类别词频>20，绘制词云（使用background.jpg背景）
def get_top_words(word_list, min_freq=20):
    cnt = Counter(word_list)
    res = {k:v for k,v in cnt.items() if v >= min_freq}
    return res

labels = text_df["label"].unique()
bg_img = np.array(Image.open(bg_path))
for lab in labels:
    sub = text_df[text_df["label"] == lab]
    all_words = []
    for wl in sub["words"]:
        all_words.extend(wl)
    top_word_dict = get_top_words(all_words, min_freq=20)
    print(f"\n类别【{lab}】词频≥20词汇数量：{len(top_word_dict)}个")
    wc = WordCloud(
        font_path="C:/Windows/Fonts/simhei.ttf",
        background_color="white",
        mask=bg_img,
        width=600, height=400
    )
    wc.generate_from_frequencies(top_word_dict)
    plt.figure()
    plt.imshow(wc)
    plt.title(f"类别【{lab}】词云图")
    plt.axis("off")
plt.show()

# 拼接分词列表为字符串，用于TF-IDF向量化
text_df["sentence"] = text_df["words"].apply(lambda x: " ".join(x))

# ====================== TF-IDF特征提取 ======================
tfidf = TfidfVectorizer()
X_tfidf = tfidf.fit_transform(text_df["sentence"])
y = text_df["label"]
print("TF-IDF特征维度：", X_tfidf.shape)

# 划分训练集、测试集
X_train, X_test, y_train, y_test = train_test_split(
    X_tfidf, y, test_size=0.2, random_state=42, stratify=y
)

# ======================（3）朴素贝叶斯 + SVM + DT + KNN 分类 ======================
models = {
    "MultinomialNB": MultinomialNB(),
    "SVM": SVC(),
    "DecisionTree": DecisionTreeClassifier(random_state=42),
    "KNN": KNeighborsClassifier()
}

result_report = {}
for name, clf in models.items():
    clf.fit(X_train, y_train)
    y_pred = clf.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    result_report[name] = {
        "acc": acc,
        "report": classification_report(y_test, y_pred)
    }
    print(f"\n======== {name} 模型结果 ========")
    print(f"准确率：{acc:.4f}")
    print(classification_report(y_test, y_pred))

# ======================（4）模型评价 + 三大维度优化（作业要求） ======================
"""
优化维度：
1. 数据层面：PCA降维（文本稀疏矩阵先TruncatedSVD稠密化后再PCA）
2. 模型选取：Kmeans聚类、层次聚类
3. 参数层面：GridSearchCV网格搜索调参
"""
# -------- 维度1：数据优化 PCA --------
svd = TruncatedSVD(n_components=200, random_state=42)
X_svd = svd.fit_transform(X_tfidf)
pca = PCA(n_components=0.85, random_state=42)
X_pca = pca.fit_transform(X_svd)
print(f"\nSVD+PCA降维前特征：{X_tfidf.shape}, 降维后：{X_pca.shape}")
X_train_pca, X_test_pca, y_train_pca, y_test_pca = train_test_split(
    X_pca, y, test_size=0.2, random_state=42, stratify=y
)
svm_pca = SVC()
svm_pca.fit(X_train_pca, y_train_pca)
y_pred_pca = svm_pca.predict(X_test_pca)
print(f"SVD+PCA降维后SVM准确率：{accuracy_score(y_test_pca,y_pred_pca):.4f}")

# -------- 维度2：模型选取优化 Kmeans、层次聚类 --------
n_cluster = len(labels)
kmeans = KMeans(n_clusters=n_cluster, random_state=42)
cluster_k = kmeans.fit_predict(X_pca)
print("\nKmeans聚类结果前10个标签：", cluster_k[:10])

agg_clustering = AgglomerativeClustering(n_clusters=n_cluster)
cluster_agg = agg_clustering.fit_predict(X_pca)
print("层次聚类结果前10个标签：", cluster_agg[:10])

# -------- 维度3：参数优化 GridSearchCV网格搜索 --------
# SVM调参
param_grid_svm = {
    "C": [0.1, 1, 10],
    "kernel": ["linear", "rbf"]
}
grid_svm = GridSearchCV(SVC(), param_grid_svm, cv=3, scoring="accuracy")
grid_svm.fit(X_train, y_train)
print("\nSVM最优参数：", grid_svm.best_params_)
print("SVM调参后最优交叉验证准确率：", grid_svm.best_score_)

# KNN调参
param_grid_knn = {
    "n_neighbors": [3,5,7,9],
    "weights": ["uniform","distance"]
}
grid_knn = GridSearchCV(KNeighborsClassifier(), param_grid_knn, cv=3)
grid_knn.fit(X_train, y_train)
print("KNN最优参数：", grid_knn.best_params_)
print("KNN调参后最优交叉验证准确率：", grid_knn.best_score_)

# 汇总原始模型准确率
print("\n===== 原始模型准确率汇总 =====")
for k,v in result_report.items():
    print(f"{k}: {v['acc']:.4f}")

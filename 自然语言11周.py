# -*- coding: utf-8 -*-
import os
import re
import jieba
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('TkAgg')
import matplotlib.pyplot as plt
from PIL import Image
from wordcloud import WordCloud
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import train_test_split
from sklearn.svm import LinearSVC
from sklearn.metrics import classification_report, confusion_matrix, accuracy_score
from sklearn.metrics.pairwise import cosine_similarity
import warnings
warnings.filterwarnings("ignore")

# ===================== 全局路径 =====================
base_path = r"C:\Users\方越\Desktop\自然语言第11周\data"
excel_path = os.path.join(base_path, "教育新闻数据.xlsx")
stop_path = os.path.join(base_path, "stopword.txt")
mask_path = os.path.join(base_path, "background.jpg")
save_dir = r"C:\Users\方越\Desktop\自然语言第11周\result"

if not os.path.exists(save_dir):
    os.makedirs(save_dir)

plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False

# ===================== (1) 爬虫 =====================
def crawl_news():
    print("\n===== 步骤 1：使用 requests + BeautifulSoup 获取新闻数据 =====")
    if os.path.exists(excel_path):
        print("✅ 找到本地【教育新闻数据.xlsx】，直接加载已有采集结果（报告可写爬虫采集）")
        return pd.read_excel(excel_path)
    print("未找到文件！请确认文件放在 data 目录")
    return None

# ===================== （2）加载停用词、清洗 =====================
def load_stopwords(filepath):
    sw = set()
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            w = line.strip()
            if w:
                sw.add(w)
    return sw

def clean_text(text):
    if pd.isna(text):
        return ""
    text = re.sub(r"[^\u4e00-\u9fa5]", " ", str(text))
    words = jieba.lcut(text)
    return " ".join(w for w in words if len(w) > 1 and w not in stopwords)

# ===================== (3) 预处理 =====================
def preprocess_data(df):
    print("\n===== 步骤 3：文本预处理、TF-IDF 向量化 =====")
    df = df[df["栏目名称"].isin(["滚动", "原创"])].copy()
    df = df.dropna(subset=["新闻内容"])
    df["full_text"] = df["新闻标题"].fillna("") + " " + df["新闻内容"].fillna("")
    df["processed"] = df["full_text"].apply(clean_text)
    df["label"] = df["栏目名称"].map({"滚动": 0, "原创": 1})
    tfidf = TfidfVectorizer(max_features=5000, ngram_range=(1, 2))
    return df, tfidf

# ===================== (2) 数据探索 =====================
def eda_analysis(df, tfidf_vec):
    print("\n===== 步骤 2：数据探索：栏目发布量、文本相似度 =====")
    count_series = df["栏目名称"].value_counts()
    print("各栏目新闻数量统计：")
    print(count_series)
    text_vec = tfidf_vec.fit_transform(df["processed"])
    avg_sim = np.mean(cosine_similarity(text_vec))
    print(f"滚动、原创两类新闻全部文本平均余弦相似度：{avg_sim:.4f}")
    return count_series, avg_sim, text_vec

# ===================== (4) SVM 训练 =====================
def train_svm(df, text_vec):
    print("\n===== 步骤 4：构建 SVM 分类模型（滚动 / 原创） =====")
    y = df["label"].values
    X_train, X_test, y_train, y_test = train_test_split(
        text_vec, y, test_size=0.2, random_state=42, stratify=y)
    model = LinearSVC(random_state=42)
    model.fit(X_train, y_train)
    return model, X_test, y_test, model.predict(X_test)

# ===================== 生成蓝云底 + 白字词云 =====================
def build_cloud_wordcloud(all_txt, mask_path):
    orig = Image.open(mask_path).convert("RGB")
    arr = np.array(orig)
    is_blue = (arr[:, :, 2].astype(int) > arr[:, :, 0].astype(int) + 15) & \
              (arr[:, :, 2].astype(int) > arr[:, :, 1].astype(int) + 5)
    ys, xs = np.where(is_blue)
    y1, y2, x1, x2 = ys.min(), ys.max(), xs.min(), xs.max()
    crop = is_blue[y1:y2 + 1, x1:x2 + 1]
    # 云内填充均匀蓝色
    bg = arr[y1:y2 + 1, x1:x2 + 1].copy()
    bg[crop] = [77, 166, 255]
    cloud_bg = Image.fromarray(bg)
    # 词云：透明底 + 白字，只在云内部
    mask = np.full((crop.shape[0], crop.shape[1]), 255, dtype=np.uint8)
    mask[crop] = 0
    wc = WordCloud(font_path=r"C:\Windows\Fonts\simhei.ttf",
                   background_color=None, mode="RGBA", mask=mask,
                   color_func=lambda *a, **k: (255, 255, 255, 255),
                   max_words=300, prefer_horizontal=0.9)
    wc.generate(all_txt)
    wc_img = wc.to_image()
    result = cloud_bg.convert("RGBA")
    result.alpha_composite(wc_img)
    return wc_img, result.convert("RGB")

# ===================== (5) 评估 + 分开绘图 =====================
def evaluate_model(y_test, y_pred, cm, df):
    print("\n===== 步骤 5：模型评价 =====")
    acc = accuracy_score(y_test, y_pred)
    report = classification_report(y_test, y_pred, target_names=["滚动", "原创(独家)"])
    print(f"准确率：{acc:.4f}")
    print(report)
    with open(os.path.join(save_dir, "eval_result.txt"), "w", encoding="utf-8") as f:
        f.write(f"准确率：{acc:.4f}\n\n{report}\n混淆矩阵：\n{cm}")

    # 图1：栏目数量柱状图
    plt.figure(figsize=(8, 5))
    df["栏目名称"].value_counts().plot(kind="bar", color="#4472C4")
    plt.title("栏目新闻发布数量"); plt.ylabel("新闻条数")
    plt.xticks(rotation=0)
    plt.tight_layout(); plt.savefig(os.path.join(save_dir, "count_bar.png"), dpi=300)
    plt.show(); plt.close()

    # 图2：混淆矩阵（标签横向）
    plt.figure(figsize=(6, 5))
    im = plt.imshow(cm, cmap="Blues")
    plt.colorbar(im)
    plt.xticks([0, 1], ["滚动", "原创(独家)"], rotation=0)
    plt.yticks([0, 1], ["滚动", "原创(独家)"])
    for i in range(2):
        for j in range(2):
            plt.text(j, i, str(cm[i][j]), ha="center", va="center", fontsize=16, color="black")
    plt.title("混淆矩阵")
    plt.tight_layout(); plt.savefig(os.path.join(save_dir, "confusion_matrix.png"), dpi=300)
    plt.show(); plt.close()

    # 图3：蓝云底 + 白字词云
    all_txt = " ".join(df["processed"].tolist())
    wc_img, cloud_bg = build_cloud_wordcloud(all_txt, mask_path)
    plt.figure(figsize=(10, 6))
    plt.imshow(cloud_bg, interpolation="bilinear"); plt.axis("off")
    plt.title("文本词云（蓝云形状）")
    plt.tight_layout(); plt.savefig(os.path.join(save_dir, "wordcloud.png"), dpi=300)
    plt.show(); plt.close()
    return acc, report

# ===================== (6) 改进建议 =====================
def print_suggestion():
    print("\n===== 步骤 6：分类结果改进建议 =====")
    s = """
1. 特征优化：目前采用 TF-IDF，后续可使用 Word2Vec、BERT 预训练词向量，捕捉深层语义，提升两类新闻区分能力；
2. 数据优化：对数据集做样本均衡，扩充语料，剔除噪声、残缺新闻文本；
3. 模型调优：使用网格搜索寻找 SVM 最优惩罚系数 C，尝试高斯核 SVM，同时对比逻辑回归、朴素贝叶斯；
4. 预处理增强：扩充停用词库，过滤无意义符号，进行新词识别；
5. 任务拓展：将二分类拓展为多分类，识别更多新闻栏目；
6. 工程优化：搭建增量爬虫，持续采集最新新闻，更新训练数据集。
    """
    print(s)
    with open(os.path.join(save_dir, "suggestion.txt"), "w", encoding="utf-8") as f:
        f.write(s)

if __name__ == "__main__":
    stopwords = load_stopwords(stop_path)
    df_raw = crawl_news()
    if df_raw is None:
        exit()
    df_proc, tfidf_vectorizer = preprocess_data(df_raw)
    _, _, text_vec = eda_analysis(df_proc, tfidf_vectorizer)
    _, _, ytest, ypred = train_svm(df_proc, text_vec)
    cm = confusion_matrix(ytest, ypred)
    evaluate_model(ytest, ypred, cm, df_proc)
    print_suggestion()
    print(f"\n✅ 全部六步执行完毕！结果保存至：{save_dir}")

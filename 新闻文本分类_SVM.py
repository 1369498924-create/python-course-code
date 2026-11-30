# -*- coding: utf-8 -*-
"""
教育新闻文本分类 —— SVM 区分「滚动」与「原创(独家)」栏目
完整流程：数据读取 -> EDA -> 预处理/向量化 -> SVM 训练 -> 模型评价 -> 结果可视化
"""
import os, re, warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import seaborn as sns
import jieba
from sklearn.model_selection import train_test_split
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import SVC, LinearSVC
from sklearn.metrics import (accuracy_score, precision_score, recall_score,
                             f1_score, confusion_matrix, classification_report)
from sklearn.decomposition import TruncatedSVD
warnings.filterwarnings('ignore')

# ---------- 中文字体 ----------
plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei']
plt.rcParams['axes.unicode_minus'] = False

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, 'data')
OUT = os.path.join(BASE, '结果输出')
os.makedirs(OUT, exist_ok=True)

# ============================================================
# (2) 数据探索 EDA
# ============================================================
print('=' * 60)
print('步骤2：数据探索')
print('=' * 60)
df = pd.read_excel(os.path.join(DATA, '教育新闻数据.xlsx'), sheet_name='Sheet1')
print('原始数据规模:', df.shape)

# 去掉新闻内容为空的行
df = df.dropna(subset=['新闻内容']).reset_index(drop=True)
print('剔除空内容后规模:', df.shape)

# 各栏目发布量
counts = df['栏目名称'].value_counts()
print('\n各栏目新闻发布量:')
print(counts)

fig, axes = plt.subplots(1, 2, figsize=(14, 5))
sns.barplot(x=counts.values, y=counts.index, ax=axes[0], palette='viridis')
axes[0].set_title('各栏目新闻发布量')
axes[0].set_xlabel('新闻数量')
axes[0].set_ylabel('栏目名称')
for i, v in enumerate(counts.values):
    axes[0].text(v + 2, i, str(v), va='center')

# 各栏目平均正文长度
df['正文长度'] = df['新闻内容'].astype(str).str.len()
avg_len = df.groupby('栏目名称')['正文长度'].mean().sort_values(ascending=False)
sns.barplot(x=avg_len.values, y=avg_len.index, ax=axes[1], palette='mako')
axes[1].set_title('各栏目平均正文长度(字)')
axes[1].set_xlabel('平均字数')
axes[1].set_ylabel('')
plt.tight_layout()
plt.savefig(os.path.join(OUT, '1_栏目分布与长度.png'), dpi=150, bbox_inches='tight')
plt.close()
print('已保存: 1_栏目分布与长度.png')

# ============================================================
# 二分类任务：滚动 vs 原创(独家)
# ============================================================
print('\n' + '=' * 60)
print('二分类任务：滚动  vs  原创(独家)')
print('=' * 60)
sub = df[df['栏目名称'].isin(['滚动', '原创'])].copy()
sub['label'] = (sub['栏目名称'] == '原创').astype(int)  # 原创=1, 滚动=0
print('样本数:', len(sub), ' | 滚动:', (sub.label==0).sum(), ' 原创:', (sub.label==1).sum())

# ============================================================
# (3) 文本预处理 + 向量化
# ============================================================
print('\n' + '=' * 60)
print('步骤3：文本预处理（jieba 分词 + 去停用词 + TF-IDF）')
print('=' * 60)

# 读停用词
with open(os.path.join(DATA, 'stopword.txt'), 'r', encoding='utf-8') as f:
    stopwords = set(w.strip() for w in f.readlines())
stopwords.update(['\ufeff', ' '])
print('停用词表大小:', len(stopwords))

# 合并标题+正文，清洗
def clean_text(t):
    t = str(t)
    t = re.sub(r'[^\u4e00-\u9fa5a-zA-Z]+', ' ', t)  # 只保留中英文
    return t

def tokenize(t):
    t = clean_text(t)
    words = jieba.lcut(t)
    words = [w for w in words if w not in stopwords and len(w) > 1]
    return ' '.join(words)

sub['corpus'] = (sub['新闻标题'].astype(str) + '。' + sub['新闻内容'].astype(str)).apply(tokenize)
print('预处理完成，示例语料前100字:', sub['corpus'].iloc[0][:100])

# TF-IDF
tfidf = TfidfVectorizer(max_features=5000, ngram_range=(1, 2), min_df=2)
X = tfidf.fit_transform(sub['corpus'])
y = sub['label'].values
print('TF-IDF 矩阵形状:', X.shape, ' 特征数:', len(tfidf.vocabulary_))

# 训练/测试划分
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y)
print('训练集:', X_train.shape[0], ' 测试集:', X_test.shape[0])

# ============================================================
# (4)(5) 构建 SVM 分类模型 + 评价
# ============================================================
print('\n' + '=' * 60)
print('步骤4-5：SVM 建模与评价')
print('=' * 60)

svm = LinearSVC(C=1.0, class_weight='balanced', random_state=42, max_iter=2000)
svm.fit(X_train, y_train)
y_pred = svm.predict(X_test)

acc = accuracy_score(y_test, y_pred)
prec = precision_score(y_test, y_pred)
rec = recall_score(y_test, y_pred)
f1 = f1_score(y_test, y_pred)
print(f'\n准确率 Accuracy : {acc:.4f}')
print(f'精确率 Precision: {prec:.4f}')
print(f'召回率   Recall : {rec:.4f}')
print(f'F1 分数        : {f1:.4f}')
print('\n分类报告:')
print(classification_report(y_test, y_pred, target_names=['滚动', '原创']))

# 混淆矩阵
cm = confusion_matrix(y_test, y_pred)
plt.figure(figsize=(6, 5))
sns.heatmap(cm, annot=True, fmt='d', cmap='Blues',
            xticklabels=['预测:滚动', '预测:原创'],
            yticklabels=['真实:滚动', '真实:原创'])
plt.title(f'SVM 混淆矩阵  (Acc={acc:.3f})')
plt.tight_layout()
plt.savefig(os.path.join(OUT, '2_混淆矩阵.png'), dpi=150, bbox_inches='tight')
plt.close()
print('已保存: 2_混淆矩阵.png')

# 各类 Top 关键词（SVM 权重）
coef = svm.coef_[0]
feat = np.array(tfidf.get_feature_names_out())
top_roll = feat[np.argsort(coef)[:20]]      # 权重最负 -> 滚动
top_orig = feat[np.argsort(coef)[-20:][::-1]]  # 权重最正 -> 原创
print('\n[有助于判断为「滚动」的 Top20 关键词]:')
print(' '.join(top_roll))
print('\n[有助于判断为「原创(独家)」的 Top20 关键词]:')
print(' '.join(top_orig))

fig, axes = plt.subplots(1, 2, figsize=(14, 7))
axes[0].barh(top_roll[::-1], sorted(coef)[:20][::-1], color='#4C72B0')
axes[0].set_title('「滚动」栏目 Top20 关键词 (SVM权重)')
axes[1].barh(top_orig[::-1], sorted(coef)[-20:], color='#C44E52')
axes[1].set_title('「原创/独家」栏目 Top20 关键词 (SVM权重)')
plt.tight_layout()
plt.savefig(os.path.join(OUT, '3_关键词权重.png'), dpi=150, bbox_inches='tight')
plt.close()
print('已保存: 3_关键词权重.png')

# 用 SVD 降维可视化两类分布
svd = TruncatedSVD(n_components=2, random_state=42)
X_2d = svd.fit_transform(X)
plt.figure(figsize=(8, 6))
plt.scatter(X_2d[y==0, 0], X_2d[y==0, 1], s=15, alpha=0.6, label='滚动', color='#4C72B0')
plt.scatter(X_2d[y==1, 0], X_2d[y==1, 1], s=15, alpha=0.6, label='原创', color='#C44E52')
plt.xlabel('SVD 维度1'); plt.ylabel('SVD 维度2')
plt.title('滚动 vs 原创 文本 TF-IDF 空间分布 (2D)')
plt.legend()
plt.tight_layout()
plt.savefig(os.path.join(OUT, '4_文本空间分布.png'), dpi=150, bbox_inches='tight')
plt.close()
print('已保存: 4_文本空间分布.png')

# 保存评价指标到 txt
with open(os.path.join(OUT, '模型评价结果.txt'), 'w', encoding='utf-8') as f:
    f.write('教育新闻 SVM 二分类（滚动 vs 原创/独家）\n')
    f.write('=' * 40 + '\n')
    f.write(f'测试集样本数: {len(y_test)}\n')
    f.write(f'准确率 Accuracy : {acc:.4f}\n')
    f.write(f'精确率 Precision: {prec:.4f}\n')
    f.write(f'召回率   Recall : {rec:.4f}\n')
    f.write(f'F1 分数        : {f1:.4f}\n\n')
    f.write(classification_report(y_test, y_pred, target_names=['滚动', '原创']))
print('\n已保存: 模型评价结果.txt')
print('\n全部完成，结果保存在:', OUT)

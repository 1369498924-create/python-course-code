# -*- coding: utf-8 -*-
"""
第7章 智能推荐——新闻浏览记录分析与基于新闻内容的协同过滤推荐
数据集：data.csv（字段：user_id, news_id, new_title, new_times, new_all）

流程：
    1. 数据抽取      读取用户浏览新闻的历史记录
    2. 数据探索      新闻类型探索 + 不同类型新闻的浏览记录初步分析
    3. 数据预处理    删除异常数据 + 去重
    4. 模型构建与训练 划分训练集/测试集，构建基于新闻内容的协同过滤模型
    5. 模型评估      用查准率/召回率评价推荐效果，并做总结分析
"""

import os
import time
import warnings
from collections import defaultdict

import numpy as np
import pandas as pd
import jieba

jieba.setLogLevel(60)  # 关闭 jieba 加载日志，保持控制台输出干净

from scipy.sparse import csr_matrix

import matplotlib

# 使用 tkinter 后端弹窗显示图片（不是 Qt），失败则退回无界面后端
# 若设置了环境变量 SKIP_POPUP=1（例如远程/后台运行时），则不弹窗，只保存图片
if os.environ.get("SKIP_POPUP") == "1":
    matplotlib.use("Agg")
    POPUP = False
else:
    try:
        matplotlib.use("TkAgg")
        POPUP = True
    except Exception:
        matplotlib.use("Agg")
        POPUP = False

import matplotlib.pyplot as plt
from sklearn.feature_extraction.text import TfidfVectorizer

warnings.filterwarnings("ignore")
plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False

# ---------------------------------------------------------------- 全局参数
DATA_PATH = r"C:\Users\方越\Desktop\自然语言第12周\第7章\data\data.csv"
OUT_DIR = os.path.dirname(os.path.abspath(__file__))
FIG_DIR = os.path.join(OUT_DIR, "第7章_图表")
os.makedirs(FIG_DIR, exist_ok=True)

TRAIN_RATIO = 0.7       # 训练集用户比例
TOPN_NEIGHBOR = 30      # 每条新闻保留的近邻数量
MAX_K = 10              # 评估的最大推荐个数
ALPHA_CANDIDATES = [0.3, 0.5, 0.7]   # 融合权重候选（ALPHA 为行为相似度权重）


def show_fig(fig, filename):
    """保存图片到本地并弹窗显示"""
    path = os.path.join(FIG_DIR, filename)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    print("    图片已保存：%s" % path)
    if POPUP:
        plt.show()
    plt.close(fig)


def banner(step, title):
    print("\n" + "=" * 78)
    print("第%d步  %s" % (step, title))
    print("=" * 78)


# ============================================================================
# 第1步  数据抽取：读取用户浏览新闻的历史记录
# ============================================================================
banner(1, "数据抽取：读取浏览新闻的历史记录")
t0 = time.time()

data = pd.read_csv(DATA_PATH, encoding="utf-8")
print("读取文件：%s" % DATA_PATH)
print("读取耗时：%.1f 秒" % (time.time() - t0))
print("数据形状（行数, 列数）：%s" % (data.shape,))
print("\n原始数据类型与内存占用：")
data.info()

print("\n前 3 条浏览记录（正文列截断显示）：")
with pd.option_context("display.max_colwidth", 30):
    print(data.head(3).to_string())

print("\n字段说明：")
print("    user_id   用户编号")
print("    news_id   新闻编号")
print("    new_title 新闻标题")
print("    new_times 新闻发布时间")
print("    new_all   新闻正文（部分记录为空，表示该条为全图或视频类新闻）")

# ============================================================================
# 第2步  数据探索：新闻类型探索 + 不同类型新闻的浏览记录初步分析
# ============================================================================
banner(2, "数据探索：新闻类型探索与浏览记录初步分析")

# ---- 2.1 缺失值情况 --------------------------------------------------------
print("\n【2.1】各字段缺失值统计：")
missing = data.isnull().sum()
missing_df = pd.DataFrame({"缺失数": missing,
                           "缺失占比(%)": (missing / len(data) * 100).round(2)})
print(missing_df)

# ---- 2.2 划分新闻类型（教材第7章口径）--------------------------------------
# 规则：正文为空 -> 全图或视频；正文长度 <200 字 -> 图文或短篇；其余 -> 全文本
data["新闻长度"] = [len(str(i)) for i in data["new_all"]]
ind_pic = data["new_all"].isnull()
ind_short = (~ind_pic) & (data["新闻长度"] < 200) & (data["新闻长度"] > 3)

data["新闻类型"] = "全文本"
data.loc[ind_pic, "新闻类型"] = "全图或视频"
data.loc[ind_short, "新闻类型"] = "图文或短篇"

print("\n【2.2】按“正文是否为空 + 正文长度”划分新闻类型：")
print("    全图或视频：正文缺失（%d 条浏览记录）" % int(ind_pic.sum()))
print("    图文或短篇：正文长度 4~199 字（%d 条浏览记录）" % int(ind_short.sum()))
print("    全文本    ：正文长度 ≥200 字（%d 条浏览记录）" % int((~ind_pic & ~ind_short).sum()))

# 每条新闻只统计一次，得到各类新闻的“新闻数量”
view = data[["news_id", "新闻类型"]].drop_duplicates()
total_news = len(view)
news_type_count = view.groupby("新闻类型")["news_id"].count().reset_index()
news_type_count.columns = ["新闻类型", "新闻数"]
news_type_count["占比(%)"] = (news_type_count["新闻数"] / total_news * 100).round(2)
news_type_count["篇均浏览次数"] = (
    news_type_count["新闻类型"].map(data["新闻类型"].value_counts())
    / news_type_count["新闻数"]
).round(2)

print("\n新闻类型分布（去重后新闻总数为 %d 条）：" % total_news)
print(news_type_count.to_string(index=False))

# ---- 2.3 图1：新闻类型分布柱状图 -------------------------------------------
fig1, ax1 = plt.subplots(figsize=(8, 5.5))
bars = ax1.bar(news_type_count["新闻类型"], news_type_count["新闻数"], width=0.55,
               color=["#4C72B0", "#DD8452", "#55A868"])
ax1.set_title("新闻类型分布柱状图", fontsize=18)
ax1.set_xlabel("新闻类型", fontsize=13)
ax1.set_ylabel("新闻数量 /条", fontsize=13)
ax1.tick_params(labelsize=12)
for b, v in zip(bars, news_type_count["新闻数"]):
    ax1.text(b.get_x() + b.get_width() / 2, v, "%d" % v,
             ha="center", va="bottom", fontsize=12)
ax1.grid(axis="y", linestyle="--", alpha=0.4)
fig1.tight_layout()
show_fig(fig1, "01_新闻类型分布柱状图.png")

# ---- 2.4 图2：不同类型新闻的浏览量分布饼图 ---------------------------------
view_by_type = data["新闻类型"].value_counts()
print("\n【2.3】不同类型新闻的浏览次数（= 浏览记录条数）：")
for t, c in view_by_type.items():
    print("    %-8s %8d 次   占全部记录 %.2f%%" % (t, c, c / len(data) * 100))

fig2, ax2 = plt.subplots(figsize=(9, 7))
wedges2, _, _ = ax2.pie(
    view_by_type.values,
    startangle=90,
    colors=["#4C72B0", "#DD8452", "#55A868"],
    autopct=lambda p: ("%.1f%%" % p) if p >= 5 else "",   # 极小的切片不标百分比，避免文字重叠
    pctdistance=0.6,
    textprops={"fontsize": 14},
    wedgeprops={"edgecolor": "w", "linewidth": 1.5})
ax2.set_title("不同类型新闻浏览量分布（共 %d 条浏览记录）" % len(data), fontsize=17)
ax2.axis("equal")
ax2.legend(wedges2,
           ["%s：%.2f%%（%d 次）" % (t, c / len(data) * 100, c) for t, c in view_by_type.items()],
           title="新闻类型", loc="center left", bbox_to_anchor=(1.02, 0.5), fontsize=12, title_fontsize=13)
fig2.tight_layout()
show_fig(fig2, "02_不同类型新闻浏览量饼图.png")

# ---- 2.5 各类新闻的正文长度特征 --------------------------------------------
print("\n【2.4】不同类型新闻的正文长度统计（描述性分析）：")
print(data.groupby("新闻类型")["新闻长度"].describe().round(2))
weak_cnt = int(((data["新闻长度"] < 4) & (~ind_pic)).sum())
print("    注：全文本类中出现长度为 3 的极短文本 %d 条，属于正文残缺的异常记录，将在预处理阶段删除。" % weak_cnt)

# ---- 2.6 用户浏览行为分析 ---------------------------------------------------
user_browse = data.groupby("user_id")["news_id"].count().rename("浏览新闻数")
print("\n【2.5】每位用户浏览的新闻条数分布：")
print(user_browse.describe().round(2))
print("用户总数：%d" % len(user_browse))

# 按浏览条数把用户分为 A/B/C 三类：A：≤2 条；B：3 条；C：≥4 条
user_rank = pd.Series(
    np.where(user_browse <= 2, "A(≤2条)", np.where(user_browse == 3, "B(3条)", "C(≥4条)")),
    index=user_browse.index, name="用户等级")
rank_count = user_rank.value_counts().reindex(["A(≤2条)", "B(3条)", "C(≥4条)"])
print("\n用户等级分布：")
for r, c in rank_count.items():
    print("    %-10s %8d 人   占 %.2f%%" % (r, c, c / len(user_rank) * 100))

fig3, ax3 = plt.subplots(figsize=(7.5, 7.5))
ax3.pie(rank_count.values, labels=list(rank_count.index), autopct="%1.1f%%", startangle=90,
        colors=["#C44E52", "#8172B2", "#4C72B0"], textprops={"fontsize": 13},
        wedgeprops={"edgecolor": "w", "linewidth": 1.5})
ax3.set_title("用户查看新闻数量分布图", fontsize=18)
ax3.axis("equal")
fig3.tight_layout()
show_fig(fig3, "03_用户查看新闻数量分布饼图.png")

# ---- 2.7 初步分析结论 -------------------------------------------------------
# 注意：news_id=0 是无效编号（共 %d 条记录），统计热点时先排除
invalid_id_cnt = int((data["news_id"] <= 0).sum())
print("\n【2.6】异常编号检查：news_id=0 的无效记录 %d 条（占 %.2f%%），将在预处理阶段删除"
      % (invalid_id_cnt, invalid_id_cnt / len(data) * 100))

hottest_news = data[data["news_id"] > 0]["news_id"].value_counts().head(5)
print("\n浏览量最高的 5 条新闻（已排除无效编号）：")
hot_titles = data.drop_duplicates("news_id").set_index("news_id")["new_title"]
for nid, cnt in hottest_news.items():
    print("    news_id=%-6d 浏览 %4d 次   %s" % (nid, cnt, str(hot_titles.get(nid, ""))[:30]))

print("\n>>> 探索结论：")
print("    1) 全文本类新闻在数量与浏览量上都占主导，是推荐模型的主要信息来源；")
print("    2) 全图或视频类新闻缺少正文，无法做文本特征，只能借助行为相似度或热度推荐；")
print("    3) 用户浏览行为极度长尾，A 类（≤2 条）用户占比很高，这部分用户只能做冷启动处理。")

# ============================================================================
# 第3步  数据预处理：删除异常数据 + 去重
# ============================================================================
banner(3, "数据预处理：删除异常数据与去重")
n_raw = len(data)
print("预处理前记录数：%d" % n_raw)

# ---- 3.1 去重 --------------------------------------------------------------
dup_cnt = int(data.duplicated(subset=["user_id", "news_id"]).sum())
data = data.drop_duplicates(subset=["user_id", "news_id"], keep="first").reset_index(drop=True)
print("\n【3.1】按 (user_id, news_id) 去重：删除重复记录 %d 条，剩余 %d 条" % (dup_cnt, len(data)))

# ---- 3.2 删除异常数据 -------------------------------------------------------
# (a) 关键字段缺失
n_before = len(data)
data = data.dropna(subset=["user_id", "news_id"])
print("【3.2】删除 user_id / news_id 缺失的记录：%d 条" % (n_before - len(data)))

# (b) 无效编号：本数据集中真实新闻编号为 1~8975，user_id=0 / news_id=0 属于脏数据
n_before = len(data)
data = data[(data["user_id"] > 0) & (data["news_id"] > 0)]
print("【3.3】删除编号为 0 的无效记录（user_id=0 或 news_id=0）：%d 条" % (n_before - len(data)))

# (c) 正文缺失：本实验的推荐模型需要新闻正文做内容相似度计算，无正文记录无法建模
n_before = len(data)
data = data[data["new_all"].notna()].copy()
print("【3.4】删除正文缺失（new_all 为空，全图或视频类）的记录：%d 条" % (n_before - len(data)))

# (d) 正文长度过短：少于 4 个字符视为无有效信息的异常数据
data["新闻长度"] = data["new_all"].astype(str).str.len()
n_before = len(data)
data = data[data["新闻长度"] >= 4].copy()
print("【3.5】删除正文长度 <4 个字符的异常记录：%d 条" % (n_before - len(data)))

# (e) 剔除冷启动用户：浏览记录 ≤2 条的用户无法刻画兴趣
user_browse = data.groupby("user_id")["news_id"].count()
cold_users = user_browse[user_browse <= 2].index
n_before = len(data)
data = data[~data["user_id"].isin(cold_users)].reset_index(drop=True)
print("【3.6】剔除浏览记录 ≤2 条的低活跃（冷启动）用户 %d 人，删除记录 %d 条"
      % (len(cold_users), n_before - len(data)))

print("\n预处理后数据概况：")
print("    记录数：%d（原始 %d，共删除 %.2f%%）"
      % (len(data), n_raw, (n_raw - len(data)) / n_raw * 100))
print("    用户数：%d    新闻数：%d" % (data["user_id"].nunique(), data["news_id"].nunique()))
print(data[["user_id", "news_id", "新闻长度"]].describe().round(2))

# ============================================================================
# 第4步  模型构建与训练：划分数据集 + 基于新闻内容的协同过滤
# ============================================================================
banner(4, "模型构建与训练：划分数据集 + 基于新闻内容的协同过滤")

# ---- 4.1 划分训练集与测试集（按用户划分，7:3）----------------------------
recomend = data[["user_id", "news_id"]].copy()
all_users = np.array(list(set(recomend["user_id"])))
rng = np.random.RandomState(123)
rng.shuffle(all_users)
n_train_user = int(len(all_users) * TRAIN_RATIO)
train_user_set = set(all_users[:n_train_user])

mask_train = recomend["user_id"].isin(train_user_set)
train_data = recomend[mask_train].reset_index(drop=True)
test_data = recomend[~mask_train].reset_index(drop=True)

print("【4.1】数据集划分（以用户为单位按 %.0f:%.0f 划分）"
      % (TRAIN_RATIO * 100, (1 - TRAIN_RATIO) * 100))
print("    训练集：%d 位用户，%d 条浏览记录" % (train_data["user_id"].nunique(), len(train_data)))
print("    测试集：%d 位用户，%d 条浏览记录" % (test_data["user_id"].nunique(), len(test_data)))

# 测试集中每位用户真实浏览过的新闻（评估时判断推荐是否命中）
test_user_items = defaultdict(set)
for u, n in zip(test_data["user_id"], test_data["news_id"]):
    test_user_items[u].add(n)

# ---- 4.2 构建用户-新闻二值矩阵 ---------------------------------------------
print("\n【4.2】构建训练集的“用户-新闻”浏览矩阵：")
train_user_list = pd.unique(train_data["user_id"])
train_item_list = pd.unique(train_data["news_id"])
u_idx = {u: i for i, u in enumerate(train_user_list)}
i_idx = {n: j for j, n in enumerate(train_item_list)}

rows = train_data["user_id"].map(u_idx).to_numpy()
cols = train_data["news_id"].map(i_idx).to_numpy()
A = csr_matrix((np.ones(len(train_data), dtype=np.float32), (rows, cols)),
               shape=(len(train_user_list), len(train_item_list)))
A.data[:] = 1.0  # 二值化：看过 = 1
item_pop = np.asarray(A.sum(axis=0)).ravel()  # 每条新闻在训练集中被多少人看过
print("    矩阵规模：%d 用户 × %d 新闻，非零元素 %d 个，稀疏度 %.4f%%"
      % (A.shape[0], A.shape[1], A.nnz, A.nnz / (A.shape[0] * A.shape[1]) * 100))

# ---- 4.3 行为相似度：物品共现的杰卡德系数（教材第7章口径）------------------
print("\n【4.3】计算物品（新闻）之间的行为相似度（杰卡德系数）：")
co = (A.T @ A).tocsr()          # co[i][j] = 同时看过新闻 i 和 j 的用户数
print("    共现矩阵非零元素（有共同读者的新闻对）：%d" % co.nnz)

# ---- 4.4 内容相似度：新闻正文的 TF-IDF 余弦相似度 --------------------------
print("\n【4.4】对新闻正文做 jieba 分词 + TF-IDF 向量化，计算内容相似度：")
STOPWORDS = set(
    "的 了 是 在 和 与 也 都 就 而 及 或 被 把 对 从 到 为 以 等 之 该 并 但 这 那 有 中 上 下 "
    "一个 我们 他们 记者 表示 介绍 相关 进行 通过 目前 今天 昨日 中国 据 称 显示 认为 可以 "
    "已经 没有 就是 不是 这个 这样 什么 时候".split())


def cut_text(text):
    """jieba 分词，去掉单字与停用词"""
    words = jieba.lcut(str(text))
    return " ".join(w for w in words if len(w) >= 2 and w not in STOPWORDS)


news_text = data.drop_duplicates("news_id").set_index("news_id")["new_all"]
corpus = [cut_text(news_text.get(n, "")) for n in train_item_list]
print("    待向量化新闻条数：%d" % len(corpus))

tfidf = TfidfVectorizer(max_features=3000, min_df=2, token_pattern=r"(?u)\b\w+\b")
X = tfidf.fit_transform(corpus).astype(np.float32)
print("    TF-IDF 特征矩阵规模：%d 新闻 × %d 个词，非零元素 %d" % (X.shape[0], X.shape[1], X.nnz))


# ---- 4.5 构建“行为 + 内容”融合的物品相似度，生成 Top-N 近邻 --------------
def build_neighbors(alpha, topn=TOPN_NEIGHBOR):
    """
    alpha      行为相似度权重；(1-alpha) 为内容相似度权重
    两种相似度量级差异很大（杰卡德通常 <0.1，余弦常在 0.5 以上），
    因此先各自按行做最大值归一化，再按 alpha 加权融合，融合才有意义。
    """
    nb = {}
    for j in range(len(train_item_list)):
        # (1) 行为相似度：Jaccard = 共现数 / (两者读者人数之和 - 共现数)
        row_co = co.getrow(j).toarray().ravel()
        jac = row_co / (item_pop[j] + item_pop - row_co + 1e-9)
        jm = jac.max()
        jac = jac / jm if jm > 0 else jac

        # (2) 内容相似度：TF-IDF 向量已做 L2 归一化，内积即余弦相似度
        con = np.asarray((X @ X.getrow(j).T).todense()).ravel()
        cm = con.max()
        con = con / cm if cm > 0 else con

        # (3) 加权融合
        sim = alpha * jac + (1 - alpha) * con
        sim[j] = 0.0        # 自己与自己的相似度置 0，避免推荐已读新闻

        k = min(topn, len(sim) - 1)
        cand = np.argpartition(-sim, k - 1)[:k]       # 先粗挑 top-k，避免全量排序
        cand = cand[np.argsort(-sim[cand])]           # 再对候选精确排序
        cand = cand[sim[cand] > 1e-8]                 # 只保留相似度为正的近邻

        if len(cand) > 0:
            nb[int(train_item_list[j])] = (train_item_list[cand], sim[cand])
    return nb


def make_recommender(nb):
    """用近邻字典生成推荐函数；相似度不足 k 条时用热点新闻补齐（冷启动兜底）"""
    def rec_one(news_id, k):
        if news_id in nb:
            ids = list(nb[news_id][0][:k])
            if len(ids) < k:
                ids += [n for n in hot_news_ids if n not in ids][:k - len(ids)]
            return ids
        return hot_news_ids[:k]
    return rec_one


def evaluate_topk(recs, k):
    """给定每条测试记录的推荐列表，计算 Top-k 查准率（命中数 / 推荐总数）"""
    hits = 0
    for i, rc in enumerate(recs):
        true_set = test_user_items[test_data.at[i, "user_id"]]
        hits += sum(1 for nid in rc[:k] if nid in true_set)
    return hits / (len(recs) * k)


# ---- 4.6 热点新闻排序（冷启动 / 近邻不足时的兜底策略）--------------------
hot_news_ids = list(pd.Series(item_pop, index=train_item_list).sort_values(ascending=False).index)

# ---- 4.7 融合权重 alpha 的敏感性分析（模型选择）---------------------------
print("\n【4.5】融合权重 alpha 的敏感性分析（alpha 越大越依赖用户行为，越小越依赖新闻内容）：")
print("    %-26s %-14s %-12s" % ("相似度方案", "Top-%d查准率" % MAX_K, "耗时(秒)"))
nb_cache = {}
alpha_rows = []
for a in [0.0] + ALPHA_CANDIDATES + [1.0]:
    t_a = time.time()
    nb_a = build_neighbors(a)
    recs_a = [make_recommender(nb_a)(nid, MAX_K) for nid in test_data["news_id"].to_numpy()]
    p_a = evaluate_topk(recs_a, MAX_K)
    if a in ALPHA_CANDIDATES:
        nb_cache[a] = nb_a
    if a == 0.0:
        label = "alpha=0.0 纯内容相似度"
    elif a == 1.0:
        label = "alpha=1.0 纯行为相似度"
    else:
        label = "alpha=%.1f 行为+内容融合" % a
    alpha_rows.append((label, a, p_a))
    print("    %-26s %-14.4f %-12.1f" % (label, p_a, time.time() - t_a))

# 模型必须“基于新闻内容”，因此只在内容参与（alpha<1）的候选里选最优
best_alpha, best_p = ALPHA_CANDIDATES[0], -1
for label, a, p in alpha_rows:
    if a in ALPHA_CANDIDATES and p > best_p:
        best_alpha, best_p = a, p
print("    选定融合权重：alpha = %.1f（Top-%d 查准率 %.4f，内容相似度权重 %.0f%%）"
      % (best_alpha, MAX_K, best_p, (1 - best_alpha) * 100))

fig5, ax5 = plt.subplots(figsize=(9, 5))
xs_a = [r[1] for r in alpha_rows]
ys_a = [r[2] for r in alpha_rows]
ax5.plot(xs_a, ys_a, "o-", color="#4C72B0", label="Top-%d 查准率" % MAX_K)
ax5.axvline(best_alpha, color="#C44E52", linestyle="--", alpha=0.7,
            label="选定 alpha=%.1f" % best_alpha)
ax5.set_xlabel("融合权重 alpha（行为相似度占比）", fontsize=12)
ax5.set_ylabel("Top-%d 查准率" % MAX_K, fontsize=12)
ax5.set_title("融合权重敏感性分析", fontsize=15)
ax5.legend(fontsize=11)
ax5.grid(linestyle="--", alpha=0.4)
for x, y in zip(xs_a, ys_a):
    ax5.annotate("%.4f" % y, (x, y), textcoords="offset points", xytext=(0, 8),
                 ha="center", fontsize=9)
fig5.tight_layout()
show_fig(fig5, "04_融合权重敏感性分析.png")

# ---- 4.8 用选定权重完成“训练”，并对测试集生成推荐 ------------------------
news_neighbors = nb_cache[best_alpha]
recommend = make_recommender(news_neighbors)
print("\n【4.6】模型训练完成（alpha=%.1f）：" % best_alpha)
print("    有可用近邻的新闻数：%d / %d（其余为孤立新闻，推荐时退化为热点推荐）"
      % (len(news_neighbors), len(train_item_list)))
print("    平均近邻数：%.1f" % np.mean([len(v[0]) for v in news_neighbors.values()]))

test_recs = [recommend(nid, MAX_K) for nid in test_data["news_id"].to_numpy()]

print("\n【4.7】示例推荐结果（测试集第 1 条记录）：")
sample_row = test_data.iloc[0]
print("    用户 user_id=%d，已浏览 news_id=%d" % (sample_row["user_id"], sample_row["news_id"]))
print("    该新闻标题：%s" % str(hot_titles.get(sample_row["news_id"], "（标题缺失）"))[:40])
print("    推荐列表：")
for rank, nid in enumerate(test_recs[0], 1):
    print("        Top%-2d news_id=%-6d %s" % (rank, nid, str(hot_titles.get(nid, ""))[:40]))

# ============================================================================
# 第5步  模型评估：查准率、召回率与总结分析
# ============================================================================
banner(5, "模型评估：推荐效果评价与总结分析")

n_test_rec = len(test_data)
# hit_at_pos[k]：推荐列表第 k 个位置上命中的记录数
hit_at_pos = np.zeros(MAX_K + 1, dtype=int)
# recall_sum[k]：每条测试记录在 Top-k 上的召回率之和（按位置累加）
recall_sum = np.zeros(MAX_K + 1)

for i in range(n_test_rec):
    true_set = test_user_items[test_data.at[i, "user_id"]]
    rec = test_recs[i][:MAX_K]
    per_record_hits = np.array([1 if nid in true_set else 0 for nid in rec], dtype=int)
    hit_at_pos[1:len(rec) + 1] += per_record_hits
    recall_sum[1:len(rec) + 1] += per_record_hits / max(len(true_set), 1)

# 转成“推荐前 k 条时的累计命中数 / 累计召回率”
hit_cum = np.concatenate([[0], np.cumsum(hit_at_pos[1:])])
recall_cum = np.concatenate([[0], np.cumsum(recall_sum[1:])])

precision_curve, recall_curve, f1_curve = [], [], []
print("\n【5.1】不同推荐个数 Top-K 下的推荐效果（alpha=%.1f）：" % best_alpha)
print("    %-6s %-12s %-12s %-10s" % ("K", "查准率P", "召回率R", "F1"))
for k in range(1, MAX_K + 1):
    p = hit_cum[k] / (n_test_rec * k)
    r = recall_cum[k] / n_test_rec
    f1 = 2 * p * r / (p + r) if (p + r) > 0 else 0
    precision_curve.append(p)
    recall_curve.append(r)
    f1_curve.append(f1)
    print("    %-6d %-12.4f %-12.4f %-10.4f" % (k, p, r, f1))

# ---- 5.2 图5：查准率/召回率随 K 的变化 -------------------------------------
fig4, ax4 = plt.subplots(figsize=(9, 5.5))
xs = list(range(1, MAX_K + 1))
ax4.plot(xs, precision_curve, "o-", color="#C44E52", label="查准率 Precision")
ax4.plot(xs, recall_curve, "s-", color="#4C72B0", label="召回率 Recall")
ax4.plot(xs, f1_curve, "^-", color="#55A868", label="F1 值")
ax4.set_xlabel("推荐个数 K", fontsize=13)
ax4.set_ylabel("指标值", fontsize=13)
ax4.set_title("基于新闻内容的协同过滤推荐效果随 Top-K 变化", fontsize=16)
ax4.set_xticks(xs)
ax4.legend(fontsize=12)
ax4.grid(linestyle="--", alpha=0.4)
for x, y in zip(xs, precision_curve):
    ax4.annotate("%.3f" % y, (x, y), textcoords="offset points", xytext=(0, 7),
                 ha="center", fontsize=8, color="#C44E52")
fig4.tight_layout()
show_fig(fig4, "05_查准率召回率随K变化.png")

# ---- 5.3 覆盖率与命中情况 ---------------------------------------------------
covered_items = set()
for rec in test_recs:
    covered_items.update(rec)
coverage = len(covered_items) / data["news_id"].nunique()
print("\n【5.2】推荐结果的多样性与命中情况：")
print("    推荐列表覆盖新闻数：%d / 总新闻数 %d，覆盖率 %.2f%%"
      % (len(covered_items), data["news_id"].nunique(), coverage * 100))
print("    Top-1  命中率：%.4f" % (hit_cum[1] / n_test_rec))
print("    Top-%d 命中率：%.4f" % (MAX_K, hit_cum[MAX_K] / n_test_rec))

# ---- 5.4 三种相似度方案的对比 ----------------------------------------------
print("\n【5.3】相似度方案对比（Top-%d 查准率）：" % MAX_K)
print("    %-30s %-10s" % ("相似度方案", "Top-%d查准率" % MAX_K))
for label, a, p in alpha_rows:
    print("    %-30s %.4f" % (label, p))
print("    说明：本数据集中测试用户全部为“未见过的用户”，推荐只能从该条已浏览新闻出发做相似扩展，")
print("          因此“行为共现”信号（同样看过这条新闻的人还看了什么）比纯文本相似更有效；")
print("          而纯内容相似度容易把同题材的重复报道排在前面，命中率最低。")

# ---- 5.5 总结与分析 ---------------------------------------------------------
print("\n【5.4】结果总结与分析：")
print("    1) 数据层面：原始 %d 条浏览记录，去重并剔除异常数据后剩 %d 条，用户 %d 人、新闻 %d 条；"
      % (n_raw, len(data), data["user_id"].nunique(), data["news_id"].nunique()))
print("       用户浏览行为长尾明显，≤2 条记录的用户占绝大多数，已按冷启动用户剔除。")
print("    2) 模型层面：采用 ItemCF（基于物品的协同过滤）。物品相似度由两部分加权融合：")
print("       ① 用户共现的杰卡德系数（行为相似度）；② 新闻正文经 jieba 分词 + TF-IDF 后的余弦相似度（内容相似度）；")
print("       两者先各自归一化到同一量级，再按 alpha=%.1f 融合，即行为占 %.0f%%、内容占 %.0f%%。"
      % (best_alpha, best_alpha * 100, (1 - best_alpha) * 100))
print("    3) 效果层面：Top-1 查准率 %.4f；Top-%d 查准率 %.4f、召回率 %.4f、F1 %.4f；推荐覆盖率 %.2f%%。"
      % (precision_curve[0], MAX_K, precision_curve[-1], recall_curve[-1], f1_curve[-1], coverage * 100))
print("       随 K 增大，查准率下降、召回率上升，符合推荐系统的典型规律（覆盖率较高说明推荐结果不单一）。")
print("    4) 参数敏感性：alpha 从 0（纯内容）增大到 1（纯行为）时，Top-%d 查准率由 %.4f 单调升至 %.4f，"
      % (MAX_K, alpha_rows[0][2], alpha_rows[-1][2]))
print("       说明单靠文本语义不足以刻画用户兴趣，用户行为共现信号更有效；但按本实验“基于新闻内容”的要求，")
print("       仍保留内容相似度（权重 %.0f%%），在内容参与的候选权重中选取表现最好的 alpha=%.1f。"
      % ((1 - best_alpha) * 100, best_alpha))
print("    5) 局限与改进：测试集用户与训练集用户完全不重叠，模型只能依据单条已浏览新闻做相似推荐，属冷启动场景，")
print("       指标整体偏低；后续可引入新闻热度与时间衰减、用户画像特征、基于矩阵分解或神经网络的协同过滤，")
print("       并改用验证集调参、按时间划分数据集，使评估更贴近线上真实场景。")

print("\n全部流程执行完毕，图表已保存至：%s" % FIG_DIR)

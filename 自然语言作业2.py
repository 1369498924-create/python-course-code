import pandas as pd
import matplotlib.pyplot as plt
import jieba
import re

# 解决中文、负号乱码
plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False

# ===================== 加载哈工大停用词表（双层data路径） =====================
def load_stopwords(path):
    sw = set()
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            word = line.strip()
            if word:
                sw.add(word)
    return sw

stopwords_path = r'C:\Users\方越\Desktop\自然语言2\data\data\stopwordsHIT.txt'
stopwords = load_stopwords(stopwords_path)

# ===================== 1、读取数据，查看规模、字段、缺失值 =====================
csv_path = r'C:\Users\方越\Desktop\自然语言2\data\data\BiliBiliComments.csv'
df = pd.read_csv(csv_path, encoding='utf-8')

print("===== 数据规模 =====")
print("样本行数，列数：", df.shape)
print("\n===== 字段名称 =====")
print(df.columns.tolist())
print("\n===== 缺失值统计 =====")
print(df.isnull().sum())

# ---------------------- 文本预处理：分词 + 过滤停用词 + 只保留中文 ----------------------
def cut_clean_text(text):
    words = jieba.cut(str(text))
    res = []
    for w in words:
        chinese = re.findall('[\u4e00-\u9fa5]', w)
        word = ''.join(chinese)
        if len(word) > 1 and word not in stopwords:
            res.append(word)
    return " ".join(res)

df['cut_content'] = df['评论内容'].apply(cut_clean_text)
print("\n===== 分词预处理样例 =====")
print(df[['评论内容', 'cut_content']].head())

# ===================== 2、情感标签统计 + 优化版饼图（标签列名字是【类别】：-1负面、0中性、1正面） =====================
sent_count = df['类别'].value_counts().sort_index()
sent_percent = sent_count / sent_count.sum()
print("\n===== 情感频数 =====")
print(sent_count)
print("\n===== 情感占比 =====")
print(sent_percent.round(4))

plt.figure(figsize=(7,7))
explode = [0.1, 0, 0]
colors = ["#e74c3c", "#f39c12", "#27ae60"]
wedges, texts, autotexts = plt.pie(sent_count,
                                   autopct="%.2f%%",
                                   startangle=90,
                                   explode=explode,
                                   colors=colors,
                                   pctdistance=0.75)
plt.title("天问一号B站评论情感分布饼图")
plt.legend(wedges, ["负面(-1)","中性(0)","正面(1)"], loc="best")
plt.savefig(r'C:\Users\方越\Desktop\自然语言2\情感饼图.png', dpi=300, bbox_inches='tight')
plt.show()

# ===================== 3、评论时间按天聚合，折线图 =====================
df['评论时间'] = pd.to_datetime(df['评论时间'], errors='coerce')
df_time_valid = df.dropna(subset=['评论时间'])
df_time_valid['date'] = df_time_valid['评论时间'].dt.date
day_comment_count = df_time_valid.groupby('date').size()

plt.figure(figsize=(11,4))
day_comment_count.plot(kind='line', color="#2E86AB")
plt.title("评论数量随时间变化趋势")
plt.xlabel("日期")
plt.ylabel("评论数量")
plt.xticks(rotation=45)
plt.tight_layout()
plt.savefig(r'C:\Users\方越\Desktop\自然语言2\时间折线图.png', dpi=300)
plt.show()

# ===================== 4、点赞Top10评论 条形图【样图样式：第1名~第10名】 =====================
top10_comment = df.sort_values("点赞数", ascending=False).head(10).reset_index(drop=True)
x_labels = [f'第{i+1}名' for i in range(10)]

plt.figure(figsize=(10,5))
bars = plt.bar(x_labels, top10_comment['点赞数'], color="#2980b9")
plt.title("评论获赞TOP10点赞数")
plt.ylabel("评论获赞数")

# 在柱子上方标注点赞数值
for bar in bars:
    height = bar.get_height()
    plt.text(bar.get_x() + bar.get_width() / 2., height + 100,
             f'{height}', ha='center', va='bottom')

plt.tight_layout()
plt.savefig(r'C:\Users\方越\Desktop\自然语言2\top10点赞条形图.png', dpi=300)
plt.show()

print("\n===== 获赞前10条评论详情 =====")
for i, row in top10_comment.iterrows():
    print(f'第{i+1}名 | 点赞：{row["点赞数"]} | 内容：{row["评论内容"]}')

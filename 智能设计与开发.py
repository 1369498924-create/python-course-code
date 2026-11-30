import jieba
from collections import Counter
import matplotlib.pyplot as plt

# 解决matplotlib中文乱码
plt.rcParams["font.sans-serif"] = ["SimHei"]
plt.rcParams["axes.unicode_minus"] = False

# 1. 语料路径
file_path = r"C:\Users\方越\PycharmProjects3\琅琊榜.txt"

# 停用词集合
stop_words = {
    "的", "了", "是", "我", "他", "她", "就", "都", "而", "及", "与", "之", "也",
    "不", "在", "有", "将", "又", "这", "那", "来", "去", "要", "可", "却", "还",
    "便", "只", "如", "若", "此", "所以", "因为", "于是", "已经", "只是", "不过",
    "一个", "什么", "没有", "这样", "那样", "话", "人", "看着", "说道", "心里",
    "，", "。", "？", "！", "：", "；", "“", "”", "‘", "’", "（", "）", "\n", "\r", " "
}

# ----------------------（1）读取本地语料 ----------------------
def read_corpus(path):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except UnicodeDecodeError:
        with open(path, encoding="gbk") as f:
            text = f.read()
    return text

# ----------------------（2）查询指定词语词频 ----------------------
def get_word_freq(text, target_word):
    words = jieba.lcut(text)
    count = words.count(target_word)
    return count

# ----------------------（3）查看部分文本 ----------------------
def show_part_text(text, length=500):
    print("\n====《琅琊榜》部分原文（前{}字符）====".format(length))
    print(text[:length])

# ----------------------（4）去停用词，统计高频词 ----------------------
def get_high_freq_words(text, top_n=10):
    words = jieba.lcut(text)
    # 过滤停用词，保留长度>1的词语
    valid_words = [w for w in words if w not in stop_words and len(w) > 1]
    counter = Counter(valid_words)
    top_words = counter.most_common(top_n)
    return top_words

if __name__ == "__main__":
    # 1.读取语料
    corpus_text = read_corpus(file_path)
    print("✅ 语料读取完成，总字符数：", len(corpus_text))

    # 3.查看部分文本
    show_part_text(corpus_text, 500)

    # 2.查询词频（修改引号内文字即可查询其他词）
    search_word = "梅长苏"
    freq = get_word_freq(corpus_text, search_word)
    print(f"\n====词频查询结果====")
    print(f"词语【{search_word}】出现次数：{freq}")

    # 4.去停用词，获取TOP10高频词
    top10 = get_high_freq_words(corpus_text, 10)
    print("\n====去停用词后TOP10高频词====")
    for word, num in top10:
        print(f"{word} : {num}")

    # 绘制条形图
    word_list = [item[0] for item in top10]
    count_list = [item[1] for item in top10]
    plt.figure(figsize=(10,5))
    plt.bar(word_list, count_list, color="#2E86AB")
    plt.title("《琅琊榜》古装语料库 TOP10高频词")
    plt.xlabel("词汇")
    plt.ylabel("出现次数")
    plt.xticks(rotation=25)
    plt.tight_layout()
    plt.show()

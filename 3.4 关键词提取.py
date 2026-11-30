import jieba
import jieba.posseg
import math
import operator

# ====================== 内置停用词（不再依赖stopword.txt） ======================
def stop_words():
    stopword = [
        "的", "了", "是", "在", "和", "有", "就", "都", "而", "及", "与", "也",
        "这", "那", "我们", "他们", "一个", "可以", "将", "对于", "从", "到",
        "不", "为", "以", "被", "此", "将", "中", "哪些", "究竟"
    ]
    return stopword

# 采用jieba进行词性标注，对当前文档过滤词性和停用词
def Filter_word(text):
    filter_word = []
    stopword = stop_words()
    text_seg = jieba.posseg.cut(text)
    for word, flag in text_seg:
        # 只保留名词n开头
        if not flag.startswith('n'):
            continue
        if word not in stopword and len(word) > 1:
            filter_word.append(word)
    return filter_word

# ====================== 内置文档集corpus（不再读取corpus.txt） ======================
def Filter_words():
    corpus_raw = [
        "2009年8月,《2009中国慈善导航行动》第一季正式启动,此档由CCTV-12《大家看法》精心制作的节目将于2009年8月17日至8月23日每晚8点整在中央电视台社会与法频道CCTV-12正式播出。",
        "节目将从100多个“5.12灾后重建资助项目”中挑选出18个优秀服务项目参与电视评估及展示。",
        "18个项目中究竟哪些项目将得到千万基金的支持，慈善项目评估吸引众多企业参与。",
        "5.12地震灾后重建工作持续推进，大量公益资助项目落地四川地区。",
        "CCTV多个频道推出慈善主题节目，宣传公益项目，吸引社会捐赠基金。"
    ]
    document = []
    stopword = stop_words()
    for line in corpus_raw:
        segment = jieba.posseg.cut(line.strip())
        filter_words = []
        for word, flag in segment:
            if flag.startswith('n') is False:
                continue
            if word not in stopword and len(word) > 1:
                filter_words.append(word)
        document.append(filter_words)
    return document


# ============ 待分析新闻文本 ============
text = '''2009年8月,《2009中国慈善导航行动》第一季正式启动,此档由CCTV-12《大家看法》精心制作的节目
将于2009年8月17日至8月23日每晚8点整在中央电视台社会与法频道CCTV-12正式播出。节目将从100多个“5.12灾
后重建资助项目”中挑选出18个优秀服务项目参与电视评估及展示,18个项目中究竟哪些项目将得到千万基金的支持'''

# 代码3-27 统计TF值
tf_dict = {}
filter_word = Filter_word(text)
# ✅ 修正：分母是分词后的词语数量，不是原文字符长度
total_words = len(filter_word)

for word in filter_word:
    if word not in tf_dict:
        tf_dict[word] = 1
    else:
        tf_dict[word] += 1

for word in tf_dict:
    tf_dict[word] = tf_dict[word] / total_words

print("=== TF字典 ===")
print(tf_dict)

# 统计IDF值
idf_dict = {}
document = Filter_words()
doc_total = len(document)
for doc in document:
    for word in set(doc):
        if word not in idf_dict:
            idf_dict[word] = 1
        else:
            idf_dict[word] += 1

for word in idf_dict:
    # PPT公式 log(总文档数 / 包含词的文档数 +1平滑)
    idf_dict[word] = math.log(doc_total / (idf_dict[word] + 1))

# 计算TF-IDF值
tf_idf_dict = {}
for word in filter_word:
    # 如果词不在语料文档中，idf给一个很小的值
    if word not in idf_dict:
        idf_val = math.log(doc_total / (0 + 1))
    else:
        idf_val = idf_dict[word]
    tf_idf_dict[word] = tf_dict[word] * idf_val

print("\n=== TF-IDF字典 ===")
print(tf_idf_dict)

# 提取前5个关键词
keyword_num = 5
print(f'\nTF-IDF模型提取前{keyword_num}个关键词：')
keywords_sorted = sorted(tf_idf_dict.items(), key=operator.itemgetter(1), reverse=True)
result = []
for key, value in keywords_sorted[:keyword_num]:
    result.append(key)
print(" / ".join(result))

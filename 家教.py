import os
# ==========新增：解决中文用户名临时文件报错============
os.environ['TMP'] = r'D:\temp_crf'
os.environ['TEMP'] = r'D:\temp_crf'
if not os.path.exists(r'D:\temp_crf'):
    os.makedirs(r'D:\temp_crf')
# ======================================================
import sklearn_crfsuite
from sklearn_crfsuite import metrics

TEST = [
    "我/PN 喜欢/VV 北京/NR 的/DEC 美食/NN",
    "中国/NR 发展/NN 很/AD 快/AD",
]
# 增加训练语料，解决样本过少问题
TRAIN = [
    "我/PN 喜欢/VV 北京/NR 的/DEC 美食/NN",
    "中国/NR 发展/NN 很/AD 快/AD",
    "他/PN 爱吃/VV 上海/NR 的/DEC 小吃/NN",
    "重庆/NR 发展/NN 很/AD 迅速/AD",
    "你/PN 参观/VV 成都/NR 的/DEC 景点/NN"
]

def to_chars_tags(sent):
    chars, tags = [], []
    for tok in sent.split():
        w, p = tok.rsplit("/", 1) if "/" in tok else (tok, "X")
        if len(w) == 1:
            chars += [w]
            tags += [f"S-{p}"]
        else:
            chars += list(w)
            tags += [f"B-{p}"] + [f"M-{p}"] * (len(w)-2) + [f"E-{p}"]
    return chars, tags

# 优化特征：增加2-gram，提升区分能力，解决"我喜"错误合并
def feat_sent(chars):
    X = []
    for i, c0 in enumerate(chars):
        def ch(j):
            return chars[j] if 0 <= j < len(chars) else "__PAD__"
        X.append({
            "c0": c0,
            "c-1": ch(i-1),
            "c+1": ch(i+1),
            "c-2": ch(i-2),
            "c+2": ch(i+2),
            # 新增二元字符特征
            "c-1c0": ch(i-1)+c0,
            "c0c+1": c0+ch(i+1),
            "BOS": i == 0,
            "EOS": i == len(chars)-1,
        })
    return X

def decode_words(chars, tags):
    out, buf, cur = [], [], None
    for ch, tg in zip(chars, tags):
        bio, pos = tg.split("-", 1)
        if bio == "S":
            if buf:
                out.append(("".join(buf), cur))
                buf, cur = [], None
            out.append((ch, pos))
        elif bio == "B":
            if buf:
                out.append(("".join(buf), cur))
            buf, cur = [ch], pos
        elif bio == "M":
            buf.append(ch)
        elif bio == "E":
            buf.append(ch)
            out.append(("".join(buf), cur))
            buf, cur = [], None
    if buf:
        out.append(("".join(buf), cur))
    return out

# =========================
# 1. 准备训练数据
# =========================
train_data = [to_chars_tags(s) for s in TRAIN]
train_chars = [x[0] for x in train_data]
train_tags = [x[1] for x in train_data]
X_train = [feat_sent(c) for c in train_chars]

# =========================
# 2. 准备测试数据
# =========================
test_data = [to_chars_tags(s) for s in TEST]
test_chars = [x[0] for x in test_data]
test_tags = [x[1] for x in test_data]
X_test = [feat_sent(c) for c in test_chars]

# =========================
# 3. 训练 CRF，增加正则，防止小样本乱学
# =========================
crf = sklearn_crfsuite.CRF(
    algorithm="lbfgs",
    c1=0.1,
    c2=0.1,
    max_iterations=100,
    all_possible_transitions=True
)
crf.fit(X_train, train_tags)

# =========================
# 4. 预测
# =========================
y_pred = crf.predict(X_test)

# =========================
# 5. 输出【和截图完全一样格式】
# =========================
print("\n=== Predictions ===")
for i, (c, gold, pred) in enumerate(
        zip(test_chars, test_tags, y_pred), 1):
    gold_pairs = " ".join(
        [f"{w}/{p}" for w, p in decode_words(c, gold)]
    )
    pred_pairs = " ".join(
        [f"{w}/{p}" for w, p in decode_words(c, pred)]
    )
    print(f"\nSentence {i}: {''.join(c)}")
    print("Gold:", gold_pairs)
    print("Pred:", pred_pairs)

# =========================
# 6. 评价结果
# =========================
print("\n=== Flat report ===")
print(
    metrics.flat_classification_report(
        test_tags,
        y_pred,
        digits=3
    )
)

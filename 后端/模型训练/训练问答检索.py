"""训练校园食堂问答知识检索模型（字符 n-gram TF-IDF）。

不是大模型微调，但它是问答链路里的领域模型：把用户问题映射到最相关的
食堂营养知识条目，再把知识作为事实交给 Qwen2.5-7B，减少胡编。
"""
from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

BACKEND = Path(r"C:\Users\方越\PycharmProjects3\后端")
SRC = BACKEND / "模型训练" / "问答知识库.json"
OUT = Path(r"D:\本地大模型\models\qa")
OUT.mkdir(parents=True, exist_ok=True)


def main():
    docs = json.loads(SRC.read_text(encoding="utf-8"))
    texts = [f"{d['title']} {' '.join(d['keywords'])} {d['content']}" for d in docs]
    vec = TfidfVectorizer(analyzer="char", ngram_range=(1, 3), min_df=1, sublinear_tf=True)
    matrix = vec.fit_transform(texts)

    # 简单自检：每条知识用自己的标题检索，应命中自己
    hit = 0
    for i, d in enumerate(docs):
        sims = cosine_similarity(vec.transform([d["title"]]), matrix)[0]
        hit += int(int(np.argmax(sims)) == i)
    print(f"知识 {len(docs)} 条，特征 {matrix.shape[1]} 维，标题自检 {hit}/{len(docs)}")

    bundle = {"vectorizer": vec, "matrix": matrix, "docs": docs}
    with open(OUT / "qa_retriever.pkl", "wb") as f:
        pickle.dump(bundle, f)
    (OUT / "qa_retriever_metrics.json").write_text(
        json.dumps({"docs": len(docs), "features": int(matrix.shape[1]),
                    "titleSelfHit": f"{hit}/{len(docs)}"}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(f"已保存 {OUT / 'qa_retriever.pkl'}")


if __name__ == "__main__":
    main()

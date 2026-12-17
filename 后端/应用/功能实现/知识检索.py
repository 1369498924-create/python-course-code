"""本地问答知识检索：把问题检索到校园食堂营养知识，作为事实交给 7B。

模型文件由 模型训练/训练问答检索.py 生成。
"""
from __future__ import annotations

import os
import pickle
from pathlib import Path

QA_DIR = Path(os.environ.get("QA_MODEL_DIR", r"D:\本地大模型\models\qa"))
_BUNDLE = None
_ERROR = ""


def _load():
    """加载营养知识库（分块文本 + 向量/关键词索引），只加载一次；依赖缺失时返回 None，检索自动降级。"""
    global _BUNDLE, _ERROR
    if _BUNDLE is None:
        path = QA_DIR / "qa_retriever.pkl"
        if not path.exists():
            _ERROR = "问答检索模型未训练"
            return None
        try:
            with open(path, "rb") as f:
                _BUNDLE = pickle.load(f)
        except Exception as exc:  # noqa: BLE001
            _ERROR = f"问答检索模型加载失败：{exc}"
            return None
    return _BUNDLE


def info() -> dict:
    """知识库概况：文档块数、维度、是否就绪，/api/ai/status 显示用。"""
    b = _load()
    return {"available": b is not None, "docs": len(b["docs"]) if b else 0,
            "provider": "local", "model": "qa-tfidf-retriever", "error": _ERROR}


def search(query: str, top_k: int = 2, min_score: float = 0.18) -> list[dict]:
    """按问题检索最相关的知识片段，按相似度阈值过滤后取 top-k，供问答拼上下文。"""
    # 方法：TF-IDF 检索：sklearn 把问题与知识库都向量化，余弦相似度排序取 top-k。
    b = _load()
    if not b or not query:
        return []
    from sklearn.metrics.pairwise import cosine_similarity
    sims = cosine_similarity(b["vectorizer"].transform([query]), b["matrix"])[0]
    order = sims.argsort()[::-1]
    out = []
    for i in order[:top_k]:
        score = float(sims[int(i)])
        if score < min_score:
            continue
        d = b["docs"][int(i)]
        out.append({"id": d["id"], "title": d["title"], "content": d["content"],
                    "score": round(score, 3)})
    return out


def context(query: str, top_k: int = 2) -> str:
    """把检索到的片段拼成一段可直接塞进提示词的上下文，带上来源标题。"""
    # 方法：上下文拼装：把 top-k 知识条目拼成一段事实文本，交给大模型做依据。
    hits = search(query, top_k=top_k)
    if not hits:
        return ""
    lines = ["【知识库】"]
    for h in hits:
        lines.append(f"- {h['title']}：{h['content']}")
    return "\n".join(lines)

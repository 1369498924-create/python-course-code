"""训练本地营养估算模型。

数据：dishes 表 878 道菜的真实营养值 + 菜名/分类。
模型：菜名和分类的字符 n-gram TF-IDF + 每个营养指标一个 Ridge 回归。
用途：新菜在菜品库里查不到时，先由本地模型估算；本地模型没把握再交给视觉大模型。

产物：D:/本地大模型/models/nutrition_model.pkl
"""
from __future__ import annotations

import json
import os
import pickle
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge
from sklearn.model_selection import KFold
from sklearn.metrics import mean_absolute_error, r2_score

BACKEND = Path(r"C:\Users\方越\PycharmProjects3\后端")
OUT_DIR = Path(r"D:\本地大模型\models\food_classifier")
OUT_DIR.mkdir(parents=True, exist_ok=True)

TARGETS = ["calories", "protein", "carbs", "fat", "fiber", "sodium"]


def load_rows() -> list[dict]:
    import pymysql
    from dotenv import load_dotenv
    load_dotenv(BACKEND / ".env")
    conn = pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"), password=os.getenv("DB_PASSWORD", "root"),
        database=os.getenv("DB_NAME", "canteen"), charset="utf8mb4",
    )
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("""SELECT id, name, category, kind, calories, protein, carbs, fat,
                          fiber, sodium, price FROM `菜品` ORDER BY id""")
    rows = cur.fetchall()
    conn.close()
    return rows


def text_of(row: dict) -> str:
    return f"{row['name']} {row.get('category') or ''} {row.get('kind') or ''}"


def main():
    rows = load_rows()
    texts = [text_of(r) for r in rows]
    y = {t: np.array([float(r.get(t) or 0) for r in rows], dtype=np.float64) for t in TARGETS}
    print(f"样本 {len(rows)} 条", flush=True)

    vec = TfidfVectorizer(analyzer="char", ngram_range=(1, 3), min_df=1, max_features=6000,
                          sublinear_tf=True)
    x = vec.fit_transform(texts)
    print(f"文本特征维度 {x.shape}", flush=True)

    folds = KFold(n_splits=5, shuffle=True, random_state=2026)
    metrics, models = {}, {}
    for target in TARGETS:
        log_target = target in ("calories", "fiber", "sodium")
        yy = np.log1p(y[target]) if log_target else y[target]
        maes, r2s = [], []
        for tr, te in folds.split(x):
            m = Ridge(alpha=1.2)
            m.fit(x[tr], yy[tr])
            pred = m.predict(x[te])
            if log_target:
                pred = np.expm1(pred)
            pred = np.clip(pred, 0, None)
            maes.append(mean_absolute_error(y[target][te], pred))
            r2s.append(r2_score(y[target][te], pred))
        m = Ridge(alpha=1.2)
        m.fit(x, yy)
        models[target] = {"model": m, "log": log_target}
        metrics[target] = {
            "mae": round(float(np.mean(maes)), 2),
            "r2": round(float(np.mean(r2s)), 3),
            "mean": round(float(y[target].mean()), 1),
        }
        print(f"{target:9s} MAE={metrics[target]['mae']:7.2f} R2={metrics[target]['r2']:.3f} "
              f"均值={metrics[target]['mean']}", flush=True)

    known_grams = set()
    for r in rows:
        name = str(r["name"] or "").strip()
        for size in (2, 3):
            for i in range(max(0, len(name) - size + 1)):
                known_grams.add(name[i:i + size])

    bundle = {
        "vectorizer": vec,
        "models": models,
        "targets": TARGETS,
        "metrics": metrics,
        "min_nnz": 3,
        # 判断“陌生菜名”用：库里真实出现过的 2~3 字片段
        "known_grams": sorted(known_grams),
        "bounds": {
            "calories": [20, 1500], "protein": [0, 90], "carbs": [0, 250],
            "fat": [0, 120], "fiber": [0, 30], "sodium": [0, 3500],
        },
    }
    with open(OUT_DIR / "nutrition_model.pkl", "wb") as f:
        pickle.dump(bundle, f)
    (OUT_DIR / "nutrition_metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已保存 {OUT_DIR / 'nutrition_model.pkl'}", flush=True)


if __name__ == "__main__":
    main()

"""本地营养估算：菜名 -> 热量/蛋白质/碳水/脂肪/纤维/钠。

模型文件由 模型训练/训练营养估算.py 生成：
  D:/本地大模型/models/food_classifier/nutrition_model.pkl

只有菜品库里查不到的新菜才会用到；如果本地模型对菜名完全陌生，
会返回 confident=False，交给本地视觉大模型估算。
"""
from __future__ import annotations

import os
import pickle
from pathlib import Path

import numpy as np

MODEL_DIR = Path(os.environ.get("FOOD_CLASSIFIER_DIR", r"D:\本地大模型\models\food_classifier"))
_MODEL = None


def _load():
    """加载本地训练的营养估算模型（按菜名 + 分类回归营养），缺失或依赖不全时返回 None，调用方退回规则估算。"""
    global _MODEL
    if _MODEL is None:
        path = MODEL_DIR / "nutrition_model.pkl"
        if not path.exists():
            return None
        with open(path, "rb") as f:
            _MODEL = pickle.load(f)
    return _MODEL


def estimate(name: str, category: str = "", kind: str = "") -> dict:
    """返回 {calories, protein, carbs, fat, fiber, sodium, confident, nnz}"""
    bundle = _load()
    if not bundle:
        return {"confident": False, "error": "营养模型未训练"}
    text = f"{name} {category or ''} {kind or ''}"
    x = bundle["vectorizer"].transform([text])
    nnz = int((x != 0).sum())
    if nnz < bundle.get("min_nnz", 3):
        return {"confident": False, "nnz": nnz, "error": "菜名在训练集中没有可用特征"}

    pure = "".join(str(name or "").split())
    grams = {pure[i:i + size] for size in (2, 3)
             for i in range(max(0, len(pure) - size + 1))}
    known = bundle.get("known_grams") or []
    known_set = known if isinstance(known, (set, frozenset)) else set(known)
    familiar = (bool(grams & known_set) if len(pure) <= 2
                else any(len(g) == 3 and g in known_set for g in grams))
    if known_set and not familiar:
        return {"confident": False, "nnz": nnz, "error": "菜名与菜品库差异过大，交给视觉大模型"}

    out = {}
    for target, item in bundle["models"].items():
        pred = float(item["model"].predict(x)[0])
        if item["log"]:
            pred = float(np.expm1(pred))
        lo, hi = bundle["bounds"][target]
        pred = max(lo, min(hi, pred))
        out[target] = round(pred, 1)

    macro_cal = out["protein"] * 4 + out["carbs"] * 4 + out["fat"] * 9
    okay = out["calories"] >= 20 and out["calories"] <= 1500
    # 热量和三大营养素对不上时，说明模型对这个菜名没把握
    if out["calories"] > 0 and abs(macro_cal - out["calories"]) / out["calories"] > 0.45:
        okay = False
    out["confident"] = okay
    out["nnz"] = nnz
    return out

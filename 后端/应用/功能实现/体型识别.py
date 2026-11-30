"""体型识别：身高体重 + 体脂率估算体型，可选拍照按动作提示辅助估轮廓比例

说明（也写在接口返回里，前端会展示）：
  真正的人体体脂测量要靠仪器，这里用 Deurenberg 公式由 BMI/年龄/性别估算体脂率，
  照片只做「轮廓宽高比」的辅助判断（肩宽 / 腰宽 / 臀宽），属于粗略估算，
  不是医学诊断，也不替代体脂秤。用户也可以直接手动选自己的身材。
"""
from __future__ import annotations

import os

from ..数据库连接.连接 import execute, one
from . import 豆包视觉
from .营养计算 import metabolism

# 身材形状（照片辅助估算 / 手动选择共用）
SHAPES = [
    {"key": "pear", "label": "梨形", "desc": "下半身比上半身宽，脂肪多在臀腿"},
    {"key": "apple", "label": "苹果形", "desc": "腰腹偏圆，脂肪多在肚子"},
    {"key": "hourglass", "label": "沙漏形", "desc": "肩胯接近，腰明显细"},
    {"key": "rectangle", "label": "矩形", "desc": "肩腰胯宽度接近，线条偏直"},
    {"key": "inverted", "label": "倒三角", "desc": "肩背宽、下半身窄"},
]
SHAPE_LABEL = {s["key"]: s["label"] for s in SHAPES}

TARGETS = [
    {"key": "slimmer", "label": "更瘦一点"},
    {"key": "keep", "label": "保持现状"},
    {"key": "stronger", "label": "更结实"},
    {"key": "leaner", "label": "更有线条"},
    {"key": "bulk", "label": "更壮一些"},
]
TARGET_LABEL = {t["key"]: t["label"] for t in TARGETS}

DIET_STYLES = [
    {"key": "控糖", "label": "控糖", "desc": "少精制碳水、少甜食，血糖更平稳"},
    {"key": "低盐", "label": "低盐", "desc": "少盐少酱，钠每天不超过 1500mg"},
]

CONDITIONS = [
    {"key": "糖尿病", "label": "糖尿病", "desc": "优先低糖低 GI、多纤维，甜口菜排除"},
    {"key": "高血压", "label": "高血压", "desc": "钠 > 800mg 的菜排除，优先清淡"},
    {"key": "高血脂", "label": "高血脂", "desc": "高脂菜降权，优先低脂高纤维"},
    {"key": "痛风", "label": "痛风 / 高尿酸", "desc": "海鲜、内脏、浓肉汤排除"},
    {"key": "脂肪肝", "label": "脂肪肝", "desc": "高脂高糖菜降权，控总热量"},
    {"key": "慢性胃炎", "label": "慢性胃炎", "desc": "辣、油炸、烧烤排除，优先清淡易消化"},
]


def 选项() -> dict:
    return {
        "goals": [
            {"key": "lose", "label": "减脂", "desc": "每天少 15% 热量，优先低卡高纤维"},
            {"key": "maintain", "label": "维持", "desc": "保持当前体重"},
            {"key": "gain", "label": "增肌", "desc": "每天多 10% 热量，优先高蛋白"},
        ],
        "dietStyles": DIET_STYLES,
        "conditions": CONDITIONS,
        "bodyShapes": SHAPES,
        "targetShapes": TARGETS,
    }


def _轮廓比例(path: str) -> dict | None:
    """用最简单的背景差分估人像轮廓，算肩/腰/臀的宽度比（拍得不好就返回 None）"""
    try:
        from PIL import Image
    except Exception:
        return None
    try:
        img = Image.open(path).convert("L")
        img.thumbnail((300, 400))
        w, h = img.size
        px = list(img.getdata())

        # 取四角平均当背景色
        corners = [px[0], px[w - 1], px[(h - 1) * w], px[h * w - 1]]
        bg = sum(corners) / 4
        if bg < 60:
            return None  # 背景很暗，分割不准

        mask = [[abs(px[y * w + x] - bg) > 28 for x in range(w)] for y in range(h)]
        rows_with = [sum(mask[y]) for y in range(h)]
        cols_with = [sum(mask[y][x] for y in range(h)) for x in range(w)]

        top = next((y for y in range(h) if rows_with[y] > w * 0.08), None)
        bottom = next((y for y in range(h - 1, -1, -1) if rows_with[y] > w * 0.08), None)
        left = next((x for x in range(w) if cols_with[x] > h * 0.08), None)
        right = next((x for x in range(w - 1, -1, -1) if cols_with[x] > h * 0.08), None)
        if top is None or bottom is None or left is None or right is None:
            return None
        if bottom - top < h * 0.45 or right - left < w * 0.08:
            return None

        def width_at(ratio: float) -> int:
            y = int(top + (bottom - top) * ratio)
            xs = [x for x in range(w) if mask[y][x]]
            return (max(xs) - min(xs)) if xs else 0

        shoulder = width_at(0.18)
        waist = width_at(0.45)
        hip = width_at(0.72)
        if shoulder < 10 or hip < 10:
            return None
        return {
            "肩宽": shoulder, "腰宽": waist, "臀宽": hip,
            "高宽比": round((bottom - top) / max(max(shoulder, hip), 1), 2),
        }
    except Exception:
        return None


def _形状(比例: dict | None, bmi: float) -> dict:
    """肩腰臀比例 → 身材形状；照片不可用就按 BMI 给个兜底"""
    if not 比例:
        if bmi >= 28:
            return {"key": "apple", "label": "苹果形", "confidence": "低", "source": "bmi"}
        if bmi and bmi < 18.5:
            return {"key": "rectangle", "label": "矩形", "confidence": "低", "source": "bmi"}
        return {"key": "", "label": "未识别", "confidence": "低", "source": "none"}

    s, wa, hp = 比例["肩宽"], 比例["腰宽"], 比例["臀宽"]
    if hp > s * 1.12:
        key = "pear" if wa < hp else "apple"
    elif s > hp * 1.12:
        key = "inverted"
    elif wa < min(s, hp) * 0.85:
        key = "hourglass"
    else:
        key = "rectangle"

    # 三处宽度几乎一样、或者轮廓很扁，说明照片里没框出清晰人形，只当低置信度参考
    差异 = (max(s, wa, hp) - min(s, wa, hp)) / max(max(s, wa, hp), 1)
    置信 = "中" if 差异 >= 0.08 and 1.6 <= 比例["高宽比"] <= 4.5 else "低"
    return {"key": key, "label": SHAPE_LABEL[key], "confidence": 置信, "source": "photo",
            "ratio": 比例}


def _豆包形状(path: str, bmi: float) -> tuple[dict | None, dict]:
    """豆包视觉判体型；返回 (shape, 诊断信息)

    只做穿衣服后的轮廓分类，不判体脂具体数值，也不做医学诊断。
    """
    meta = {"backend": "doubao-vision", "model": 豆包视觉.info().get("model"),
            "providerName": 豆包视觉.provider_name(), "used": False}
    if not 豆包视觉.available():
        meta["error"] = "豆包视觉未配置"
        return None, meta

    try:
        with open(path, "rb") as f:
            image_bytes = f.read()
    except OSError as exc:
        meta["error"] = f"照片读取失败：{exc}"
        return None, meta

    prompt = """只根据照片中穿衣后的视觉轮廓判断体型。不评价美丑，不判断体脂具体数值，不做医学诊断。
只返回一个 JSON 对象：{"usable":true或false,"shapeKey":"pear|apple|hourglass|rectangle|inverted|unknown","shapeLabel":"梨形|苹果形|沙漏形|矩形|倒三角|不确定","confidence":"低|中|高","reason":"一句话依据","suggestion":"一句饮食建议"}
规则：梨形=臀腿明显宽于肩；苹果形=腰腹最宽；沙漏形=肩胯接近且腰明显细；矩形=肩腰胯接近；倒三角=肩背宽于胯。看不清或不是正面全身时 usable=false。"""

    data = None
    for attempt, max_side in enumerate((900, 720)):
        data = 豆包视觉.vision_json(
            image_bytes, prompt, max_tokens=220, system="", max_side=max_side,
        )
        if isinstance(data, dict):
            break
        if attempt == 0:
            print("[VISION] 第一次没返回，缩小图片重试一次", flush=True)
    if not isinstance(data, dict):
        meta["error"] = "豆包视觉没有返回有效结果"
        return None, meta

    meta["used"] = True
    meta["usable"] = bool(data.get("usable"))
    meta["reason"] = str(data.get("reason") or "")[:120]
    meta["suggestion"] = str(data.get("suggestion") or "")[:120]

    key = str(data.get("shapeKey") or "").strip()
    if key not in SHAPE_LABEL:
        label = str(data.get("shapeLabel") or "")
        key = next((k for k, v in SHAPE_LABEL.items() if v == label), "unknown")
    if not meta["usable"] or key == "unknown":
        return None, meta

    conf = str(data.get("confidence") or "中").strip()
    if conf not in ("低", "中", "高"):
        conf = "中"
    shape = {
        "key": key,
        "label": SHAPE_LABEL[key],
        "confidence": conf,
        "source": "doubao-vision",
        "reason": meta["reason"],
        "suggestion": meta["suggestion"],
    }
    return shape, meta


def 识别(user_id: int, 照片路径: list[str] | None = None, 手动身材: str = "") -> dict:
    profile = one("SELECT * FROM user_profiles WHERE user_id = :uid", {"uid": user_id})
    if not profile:
        return {"ready": False, "message": "请先登录并完善身高体重"}

    meta = metabolism(profile)
    if not meta.get("ready"):
        return {"ready": False, "message": meta.get("message")}

    比例 = None
    shape = None
    photo_used = False
    vision = {"backend": "local", "providerName": "本地轮廓估算", "used": False}

    if 照片路径:
        # 1) 有豆包视觉时，优先让大模型看照片判轮廓
        last_vision = None
        for p in 照片路径:
            if not p or not os.path.exists(p):
                continue
            shape, info = _豆包形状(p, meta["bmi"])
            last_vision = info
            if shape:
                photo_used = True
                break
        if last_vision:
            vision = last_vision

        # 2) 豆包不可用（没配 Key / 网络失败）才退回本地背景差分
        if shape is None and not vision.get("used"):
            比例 = None
            for p in 照片路径:
                if p and os.path.exists(p):
                    比例 = _轮廓比例(p)
                    if 比例:
                        break
            shape = _形状(比例, meta["bmi"])
            photo_used = bool(比例)
            if photo_used:
                vision = {"backend": "local", "providerName": "本地轮廓估算", "used": True}
        elif shape is None:
            # 豆包看了照片但判断不可用，不再用本地结果硬猜
            shape = _形状(None, meta["bmi"])
    else:
        shape = _形状(None, meta["bmi"])

    if 手动身材 in SHAPE_LABEL:
        shape = {"key": 手动身材, "label": SHAPE_LABEL[手动身材], "confidence": "手动选择", "source": "manual"}

    saved = {
        "bodyShape": profile.get("body_shape") or "",
        "targetShape": profile.get("target_shape") or "",
    }
    if shape.get("source") == "doubao-vision":
        提示 = ("体型轮廓由豆包视觉根据照片判断，体脂率仍由身高体重 + Deurenberg 公式估算。"
                f"{('模型依据：' + shape['reason']) if shape.get('reason') else ''} "
                "结果仅供饮食和运动参考，不是医学诊断。")
    else:
        提示 = ("体型由身高体重 + Deurenberg 体脂公式估算"
                + ("，照片轮廓比例辅助修正" if 比例 else "（本次没拍到可用的人像轮廓，只用了身高体重）")
                + "。结果仅供饮食参考，不是医学诊断。")
    if not photo_used and vision.get("used") and not vision.get("usable", True):
        提示 += " 豆包视觉认为这张照片不够清晰或不是正面全身照，建议按提示重拍，或直接手动选身材。"
    if shape.get("confidence") == "低":
        提示 += " 这次判断置信度偏低，建议重新拍一张正面全身照，或直接手动选身材。"
    return {
        "ready": True,
        "bmr": meta["bmr"], "tdee": meta["tdee"], "bmi": meta["bmi"],
        "bodyFat": meta["bodyFat"], "bodyType": meta["bodyType"],
        "shape": shape,
        "photoUsed": photo_used,
        "vision": vision,
        "saved": saved,
        "note": 提示,
    }


def 保存(user_id: int, body_shape: str = "", target_shape: str = "") -> dict:
    if body_shape and body_shape not in SHAPE_LABEL:
        return {"ok": False, "message": "身材类型不认识"}
    if target_shape and target_shape not in TARGET_LABEL:
        return {"ok": False, "message": "目标身材不认识"}

    execute("UPDATE user_profiles SET body_shape = :s, target_shape = :t WHERE user_id = :uid",
            {"s": body_shape or None, "t": target_shape or None, "uid": user_id})
    return {
        "ok": True,
        "bodyShape": body_shape, "bodyShapeLabel": SHAPE_LABEL.get(body_shape, ""),
        "targetShape": target_shape, "targetShapeLabel": TARGET_LABEL.get(target_shape, ""),
        "message": "身材已保存，推荐会按这个调整",
    }


def 轮廓调试(path: str) -> dict:
    """给测试用：单独看一张照片估出的比例"""
    return {"ratio": _轮廓比例(path)}

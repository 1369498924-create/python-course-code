"""图像识别：豆包视觉优先，中文 CLIP / MobileNetV3 本地兜底

链路：
  优先级 1：豆包 / 火山方舟视觉（VISION_BACKEND=auto/doubao）
            照片 → 提示词要求从菜品库选菜名+份量 → JSON
            → 与 dishes 表精确/包含/相似度匹配 → 用数据库真实营养值
            → 匹配不到才保留模型估算值，并标记 estimated=true
  优先级 2：豆包超时/未配置 → 中文 CLIP 零样本匹配（OFA-Sys/chinese-clip-vit-base-patch16）
  优先级 3：CLIP 不可用 → torchvision MobileNetV3 + ImageNet 类别映射
  优先级 4：VISION_BACKEND=off → 接口明确报错，不返回编造结果。

为什么保留本地兜底：火山方舟偶发排队/断网时，不能让食堂现场识别直接 500；
本地结果会带 provider=local，前端能看出这次不是大模型给的。
"""
import hashlib
import io
import os
import re
import time

import numpy as np

from ..配置 import VISION_BACKEND, VISION_CONF_TOP, VISION_MODEL
from ..数据库连接.连接 import rows
from ..工具函数 import num
from . import 豆包视觉

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

CLIP_MODEL = os.environ.get("CLIP_MODEL", "OFA-Sys/chinese-clip-vit-base-patch16")

_clip = None          # (model, processor)
_text_cache = None    # {"fingerprint": str, "names": [...], "feats": tensor, "meta": [...]}
_backend = "off"
_error = ""

_mobilenet = None
_mobilenet_labels: list[str] = []

DISH_COLS = """SELECT id, name, category, canteen, calories, protein, carbs, fat, fiber,
                      vitamin_a, vitamin_c, calcium, iron, sodium, cholesterol,
                      potassium, magnesium, zinc, phosphorus, price, kind, nutri_tags
               FROM dishes"""

# ImageNet 兜底方案用到的类别 → 中文关键词
FOOD_KEYWORDS = {
    "corn": ["玉米"], "ear": ["玉米"], "potato": ["土豆", "薯"], "sweet potato": ["红薯", "紫薯"],
    "carrot": ["胡萝卜"], "broccoli": ["西兰花"], "cauliflower": ["菜花"],
    "head cabbage": ["白菜", "包菜"], "cucumber": ["黄瓜"], "mushroom": ["香菇", "菌菇"],
    "bell pepper": ["青椒"], "fried rice": ["炒饭", "米饭"], "rice": ["米饭"],
    "spaghetti": ["面"], "ramen": ["面", "拉面"], "dough": ["包子", "馒头", "饼"],
    "bagel": ["包子", "馒头"], "soup": ["汤", "羹"], "chicken": ["鸡"], "fish": ["鱼"],
    "salmon": ["鱼"], "omelette": ["蛋"], "eggs": ["蛋"], "tofu": ["豆腐"],
    "salad": ["沙拉"], "banana": ["香蕉"], "orange": ["橙"], "strawberry": ["草莓"],
}

CATEGORY_HINTS = {"meat": "肉蛋", "chicken": "肉蛋", "fish": "肉蛋", "vegetable": "蔬果",
                  "fruit": "蔬果", "bread": "面食", "pasta": "面食", "rice": "五谷",
                  "soup": "汤羹", "cake": "零食", "ice": "零食"}


def _dish_rows() -> list[dict]:
    return rows(DISH_COLS)


def _fingerprint(dishes: list[dict]) -> str:
    raw = "|".join(f"{d['id']}:{d['name']}" for d in dishes)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _as_tensor(out):
    """transformers 不同版本里 get_*_features 可能返回 tensor，也可能返回 ModelOutput"""
    import torch
    if torch.is_tensor(out):
        return out
    for attr in ("pooler_output", "image_embeds", "text_embeds", "last_hidden_state"):
        v = getattr(out, attr, None)
        if v is not None:
            return v if torch.is_tensor(v) else v[0]
    return out[0]


def _load_clip() -> bool:
    """加载中文 CLIP，并把菜名预先编码成文本向量（只在第一次识别时做一次）"""
    global _clip, _text_cache, _backend, _error
    if _clip is not None:
        return True

    try:
        import torch
        from transformers import ChineseCLIPModel, ChineseCLIPProcessor
    except Exception as exc:      # noqa: BLE001
        _error = f"缺少 transformers/torch：{exc}"
        return False

    try:
        model = ChineseCLIPModel.from_pretrained(CLIP_MODEL)
        processor = ChineseCLIPProcessor.from_pretrained(CLIP_MODEL)
        model.eval()
        torch.set_num_threads(max(1, (os.cpu_count() or 4) // 2))

        dishes = _dish_rows()
        if not dishes:
            _error = "菜品库为空，无法做零样本匹配"
            return False

        # 每道菜准备几个说法，编码后取平均，匹配更稳
        texts, owner = [], []
        for idx, d in enumerate(dishes):
            for tpl in ("一份{name}", "{name}，食堂里的{cat}", "中式食堂菜品：{name}"):
                texts.append(tpl.format(name=d["name"], cat=d["category"]))
                owner.append(idx)

        with torch.no_grad():
            inputs = processor(text=texts, return_tensors="pt", padding=True, truncation=True)
            text_feats = _as_tensor(model.get_text_features(**inputs))
            text_feats = text_feats / text_feats.norm(dim=-1, keepdim=True)

        # 按菜品求平均，再归一化
        dim = text_feats.shape[-1]
        stacked = torch.zeros((len(dishes), dim))
        for pos, idx in enumerate(owner):
            stacked[idx] += text_feats[pos]
        stacked = stacked / stacked.norm(dim=-1, keepdim=True)

        _clip = (model, processor)
        _text_cache = {"fingerprint": _fingerprint(dishes), "names": [d["name"] for d in dishes],
                       "feats": stacked, "meta": dishes}
        _backend = "chinese-clip-vit-b16"
        _error = ""
        return True
    except Exception as exc:      # noqa: BLE001
        _error = f"中文 CLIP 加载失败：{exc}"
        return False


def _load_mobilenet() -> bool:
    global _mobilenet, _mobilenet_labels, _backend, _error
    if _mobilenet is not None:
        return True
    try:
        import torch
        from torchvision import transforms
        from torchvision.models import mobilenet_v3_large, MobileNet_V3_Large_Weights
    except ImportError as exc:
        _error = f"缺少 torch/torchvision：{exc}"
        return False
    try:
        weights = MobileNet_V3_Large_Weights.IMAGENET1K_V2
        model = mobilenet_v3_large(weights=weights)
        model.eval()
        _mobilenet = (model, transforms.Compose([
            transforms.Resize(256), transforms.CenterCrop(224), transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ]))
        _mobilenet_labels = weights.meta["categories"]
        _backend = "torchvision-mobilenetv3"
        return True
    except Exception as exc:      # noqa: BLE001
        _error = f"MobileNetV3 加载失败：{exc}"
        return False


def _load_model() -> bool:
    if VISION_BACKEND == "off":
        return False
    if VISION_BACKEND in ("auto", "clip") and _load_clip():
        return True
    if VISION_BACKEND in ("auto", "mobilenet"):
        return _load_mobilenet()
    return False


def status() -> dict:
    """优先报告豆包视觉；没配 Key 时才去探测本地模型"""
    if VISION_BACKEND in ("auto", "doubao") and 豆包视觉.available():
        return {
            "available": True,
            "backend": "doubao-vision",
            "model": VISION_MODEL,
            "provider": "doubao",
            "providerName": 豆包视觉.provider_name(),
            "error": "",
        }
    if VISION_BACKEND == "doubao":
        return {"available": False, "backend": "doubao-vision", "model": VISION_MODEL,
                "provider": "doubao", "providerName": 豆包视觉.provider_name(),
                "error": "豆包视觉未配置 LLM_API_KEY / VISION_MODEL"}
    ok = _load_model()
    return {"available": ok, "backend": _backend if ok else "off",
            "model": _backend if ok else None, "error": "" if ok else _error}


def _norm_name(value) -> str:
    """菜名归一化：去括号注释、份量词、标点和空格，方便和菜品库匹配"""
    s = str(value or "").strip()
    s = re.sub(r"（[^）]*）|\([^)]*\)", "", s)
    for word in ("一份", "半份", "小份", "大份", "中份", "套餐", "米饭一碗"):
        s = s.replace(word, "")
    s = re.sub(r"[\s·,，。！!？?:：、/\\\-—_]+", "", s)
    return s


def _match_dish(name: str, dishes: list[dict]) -> tuple[dict | None, float]:
    """把模型输出对到菜品库；只有足够像才算命中，避免把新菜硬套成旧菜。

    返回 (菜品, 匹配分)。匹配分低于 0.78 时视为新菜品，交给大模型估算。
    """
    target = _norm_name(name)
    if not target:
        return None, 0.0

    # 1) 完全相同：最高可信
    for d in dishes:
        if _norm_name(d["name"]) == target:
            return d, 1.0

    # 2) 包含/相似：必须足够接近，避免「鸡胸肉」硬匹配「香煎鸡胸肉」
    import difflib
    best, best_ratio = None, 0.0
    for d in dishes:
        db = _norm_name(d["name"])
        if not db:
            continue
        if len(target) >= 2 and len(db) >= 2 and (target in db or db in target):
            # 长度差距过大时，说明只是局部包含，不作为同一道菜
            if min(len(target), len(db)) / max(len(target), len(db)) < 0.62:
                continue
            ratio = difflib.SequenceMatcher(None, target, db).ratio()
            if ratio > best_ratio:
                best, best_ratio = d, ratio
        elif len(target) >= 3 and len(db) >= 3:
            ratio = difflib.SequenceMatcher(None, target, db).ratio()
            if ratio > best_ratio:
                best, best_ratio = d, ratio

    if best is None or best_ratio < 0.78:
        return None, round(best_ratio, 3)
    return best, round(best_ratio, 3)


def _conf(value, default: float = 70.0) -> float:
    return round(max(0.0, min(100.0, num(value, default))), 1)


def _pick_num(item: dict, *keys: str) -> float:
    """兼容模型返回的 camelCase / snake_case / 中文说明字段"""
    for key in keys:
        if key in item and item.get(key) is not None:
            return num(item.get(key))
    return 0.0


def _pick_bool(item: dict, *keys: str) -> bool:
    for key in keys:
        if key in item:
            value = item.get(key)
            return value is True or str(value).strip().lower() in ("true", "1", "yes", "是")
    return False


def _ai_dish_payload(item: dict, matched: dict | None, scene: str,
                     match_score: float = 0.0) -> dict:
    """豆包返回的营养值：命中菜品库用库值，未命中就是大模型对新菜的估算"""
    name = str(item.get("name") or item.get("dishName") or "").strip()[:40] or "AI 识别菜品"
    confidence = _conf(item.get("confidence"), 70)
    portion = max(0.5, min(3.0, num(item.get("portion"), 1.0) or 1.0))
    reason = str(item.get("reason") or "").strip()
    model_new = _pick_bool(item, "isNewDish", "is_new_dish")
    reason_text = f"豆包视觉识别：{reason}" if reason else "豆包视觉识别"
    if scene:
        reason_text += f"（画面：{scene}）"

    if matched and not model_new:
        payload = _dish_payload(matched, confidence, reason_text + "，营养值取自菜品库")
        payload.update({
            "portion": round(portion, 1),
            "source": "doubao",
            "nutritionSource": "database",
            "estimated": False,
            "matchesDb": True,
            "isNewDish": False,
            "matchScore": round(match_score, 3),
            "price": num(matched.get("price")),
        })
        return payload

    protein = _pick_num(item, "protein", "protein_g")
    carbs = _pick_num(item, "carbs", "carbohydrate", "carbs_g")
    fat = _pick_num(item, "fat", "fat_g")
    calories = _pick_num(item, "calories", "kcal", "totalCalories")
    if not calories:
        # 模型漏填热量时，用三大营养素回算，避免前端显示 0
        calories = protein * 4 + carbs * 4 + fat * 9

    tail = "，菜品库没有完全对应的菜，营养值由大模型依据画面份量估算"
    if item.get("nutritionFailed"):
        tail = "，菜品库没有完全对应的菜，大模型营养估算暂时失败，可重新识别"

    return {
        "id": None,
        "name": name,
        "category": "AI 识别",
        "kind": "其他",
        "calories": round(calories, 1),
        "protein": round(protein, 1),
        "carbs": round(carbs, 1),
        "fat": round(fat, 1),
        "fiber": round(_pick_num(item, "fiber", "fiber_g"), 1),
        "vitaminA": round(_pick_num(item, "vitaminA", "vitamin_a"), 1),
        "vitaminC": round(_pick_num(item, "vitaminC", "vitamin_c"), 1),
        "calcium": round(_pick_num(item, "calcium"), 1),
        "iron": round(_pick_num(item, "iron"), 1),
        "sodium": round(_pick_num(item, "sodium"), 1),
        "cholesterol": round(_pick_num(item, "cholesterol"), 1),
        "potassium": round(_pick_num(item, "potassium"), 1),
        "magnesium": round(_pick_num(item, "magnesium"), 1),
        "zinc": round(_pick_num(item, "zinc"), 1),
        "phosphorus": round(_pick_num(item, "phosphorus"), 1),
        "portion": 1.0,
        "servingGrams": round(_pick_num(item, "servingGrams", "serving_grams", "grams"), 1),
        "confidence": confidence,
        "reason": reason_text + tail,
        "source": "doubao",
        "nutritionSource": "llm",
        "estimated": True,
        "matchesDb": False,
        "isNewDish": True,
        "matchScore": round(match_score, 3),
        "price": 0,
    }


def _estimate_new_dish(item: dict, scene: str) -> dict:
    """新菜只发一次纯文本请求，让大模型按菜名和份量估算整盘营养。"""
    name = str(item.get("name") or "").strip()
    if not name:
        return item
    portion = max(0.5, min(3.0, num(item.get("portion"), 1.0) or 1.0))
    grams = _pick_num(item, "servingGrams", "serving_grams", "grams")
    prompt = f"""请估算一道食堂菜“这一盘”的总营养，不是每 100 克。
菜名：{name}
份量：{portion} 份
画面估算重量：{grams or '未知'} 克
画面描述：{scene or '无'}

只返回一个 JSON，不要 markdown，不要解释：
{{"calories":整数,"protein":数字,"carbs":数字,"fat":数字,"fiber":数字,"sodium":数字,"cholesterol":数字,"potassium":数字,"magnesium":数字,"zinc":数字,"phosphorus":数字,"vitaminA":数字,"vitaminC":数字,"calcium":数字,"iron":数字}}
数字按常见食堂做法和这盘份量估算；没有把握也给合理估值，不要返回空值。"""
    data = 豆包视觉.text_json(prompt, max_tokens=220, temperature=0.0)
    if not isinstance(data, dict):
        failed = dict(item)
        failed["nutritionFailed"] = True
        if not failed.get("reason"):
            failed["reason"] = "新菜营养估算暂时失败"
        return failed
    nutrition = data.get("nutrition") if isinstance(data.get("nutrition"), dict) else data
    if not isinstance(nutrition, dict):
        failed = dict(item)
        failed["nutritionFailed"] = True
        return failed

    merged = dict(item)
    for key in ("calories", "protein", "carbs", "fat", "fiber", "sodium",
                "cholesterol", "potassium", "magnesium", "zinc", "phosphorus",
                "vitaminA", "vitaminC", "calcium", "iron"):
        if key in nutrition and nutrition.get(key) is not None:
            merged[key] = nutrition.get(key)
    if not merged.get("reason"):
        merged["reason"] = "大模型根据菜名和画面份量估算"
    return merged


def _doubao_recognize(image_bytes: bytes) -> dict | None:
    """先让豆包视觉只识别菜名/份量；命中菜品库用库值，新菜再让大模型估算营养"""
    started = time.time()
    dishes = _dish_rows()
    names = "、".join(str(d["name"]) for d in dishes[:90])
    prompt = f"""你是校园食堂的餐盘识别助手。看这张照片，只识别画面里真实可见的食物，不要臆造。
下面只是菜品库参考名，用来判断“这道菜是否已经收录”，不要硬套：
{names}

判断规则：
1. 如果照片里的菜和某个参考菜名是同一道菜（食材和做法一致），isNewDish=false，name 用参考库里的标准菜名。
2. 如果只是名字相似、但做法/食材不同，或者参考库里根本没有这道菜，isNewDish=true，name 用你判断的常见中文菜名，不要硬套。
3. 这一步只识别菜名和份量，不要估算营养，不要输出营养字段。
4. 只返回一个 JSON 对象，不要 markdown，不要解释。

JSON 格式：
{{"dishes":[{{"name":"菜名","isNewDish":false,"confidence":0到100,"portion":0.5到2,"servingGrams":整数,"reason":"一句话依据"}}],"scene":"一句话描述画面"}}"""

    data = 豆包视觉.vision_json(image_bytes, prompt, max_tokens=280, max_side=960)
    if not isinstance(data, dict):
        return None

    raw_items = data.get("dishes") or data.get("items") or []
    if isinstance(raw_items, dict):
        raw_items = [raw_items]
    if not isinstance(raw_items, list):
        raw_items = []

    scene = str(data.get("scene") or "").strip()[:80]
    output = []
    for item in raw_items[:6]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        matched, match_score = _match_dish(name, dishes)
        model_new = _pick_bool(item, "isNewDish", "is_new_dish")
        if matched and not model_new:
            output.append(_ai_dish_payload(item, matched, scene, match_score))
            continue

        # 新菜：再用纯文本大模型估算整盘营养，避免视觉接口一次输出太多而超时
        enriched = _estimate_new_dish(item, scene)
        output.append(_ai_dish_payload(enriched, None, scene, match_score))

    raw = [{"label": x["name"], "prob": x["confidence"]} for x in output]
    total_calories = round(sum(num(x.get("calories")) * num(x.get("portion"), 1) for x in output), 1)
    estimated_count = sum(1 for x in output if x.get("estimated"))
    return {
        "dishes": output,
        "totalCalories": total_calories,
        "estimatedCount": estimated_count,
        "newDishCount": sum(1 for x in output if x.get("isNewDish")),
        "model": "doubao-vision",
        "modelName": VISION_MODEL,
        "backend": "doubao-vision",
        "provider": "doubao",
        "providerName": 豆包视觉.provider_name(),
        "topPredictions": raw[:5],
        "scene": scene,
        "elapsedMs": int((time.time() - started) * 1000),
    }



def _dish_payload(d: dict, confidence: float, reason: str) -> dict:
    return {
        "id": d["id"], "name": d["name"], "category": d["category"], "kind": d.get("kind"),
        "calories": num(d["calories"]), "protein": num(d["protein"]), "carbs": num(d["carbs"]),
        "fat": num(d["fat"]), "fiber": num(d["fiber"]),
        "vitaminA": num(d["vitamin_a"]), "vitaminC": num(d["vitamin_c"]),
        "calcium": num(d["calcium"]), "iron": num(d["iron"]), "sodium": num(d["sodium"]),
        "cholesterol": num(d.get("cholesterol")), "potassium": num(d.get("potassium")),
        "magnesium": num(d.get("magnesium")), "zinc": num(d.get("zinc")),
        "phosphorus": num(d.get("phosphorus")),
        "portion": 1, "confidence": confidence, "reason": reason,
        "source": "database", "nutritionSource": "database",
        "estimated": False, "matchesDb": True, "isNewDish": False,
        "matchScore": 1.0, "price": num(d.get("price")),
    }


def _clip_predict(image_bytes: bytes, top_k: int) -> tuple[list[dict], list[dict]]:
    import torch
    from PIL import Image

    model, processor = _clip

    # 菜品库有改动时重建文本向量
    dishes = _dish_rows()
    if _text_cache is None or _text_cache["fingerprint"] != _fingerprint(dishes):
        _text_cache.clear()
        _load_clip()

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    with torch.no_grad():
        inputs = processor(images=img, return_tensors="pt")
        feat = _as_tensor(model.get_image_features(**inputs))
        feat = feat / feat.norm(dim=-1, keepdim=True)
        # CLIP 标准做法：相似度乘以对数尺度后 softmax
        logits = (100.0 * feat @ _text_cache["feats"].T).squeeze(0)
        probs = logits.softmax(dim=-1)

    top = torch.topk(probs, k=min(top_k, probs.shape[0]))
    picked = []
    for p, i in zip(top.values.tolist(), top.indices.tolist()):
        d = _text_cache["meta"][i]
        sim = float(probs[i]) * 100
        picked.append((d, round(sim, 1)))

    dishes_out = [
        _dish_payload(d, conf, f"零样本图文匹配度 {conf}%，最像「{d['name']}」")
        for d, conf in picked if conf >= 8
    ]
    raw = [{"label": d["name"], "prob": conf} for d, conf in picked]
    return dishes_out, raw


def _mobilenet_predict(image_bytes: bytes, top_k: int = 5) -> list[tuple[str, float]]:
    import torch
    from PIL import Image

    model, preprocess = _mobilenet
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    tensor = preprocess(img).unsqueeze(0)
    with torch.no_grad():
        logits = model(tensor)[0]
        probs = torch.softmax(logits, dim=0)
    top = torch.topk(probs, k=top_k)
    return [(_mobilenet_labels[int(i)], float(p)) for p, i in zip(top.values, top.indices)]


def _mobilenet_fallback(image_bytes: bytes) -> tuple[list[dict], list[dict]]:
    predictions = _mobilenet_predict(image_bytes)
    dishes = _dish_rows()
    hits: dict[int, dict] = {}
    for label, prob in predictions:
        for kw in FOOD_KEYWORDS.get(label.lower().strip(), []):
            for d in dishes:
                if kw and kw in d["name"]:
                    conf = round(prob * 100, 1)
                    if d["id"] not in hits or conf > hits[d["id"]]["conf"]:
                        hits[d["id"]] = {"dish": d, "conf": conf, "label": label, "kw": kw}

    out = [_dish_payload(h["dish"], h["conf"], f"ImageNet 判定为「{h['label']}」，菜名含「{h['kw']}」")
           for h in sorted(hits.values(), key=lambda x: -x["conf"])]

    if len(out) < 2:
        for label, prob in predictions[:2]:
            low = label.lower()
            for hint, kind in CATEGORY_HINTS.items():
                if hint in low:
                    for c in rows("SELECT id, name, category, canteen, calories, protein, carbs, fat, "
                                  "fiber, vitamin_a, vitamin_c, calcium, iron, sodium, kind, nutri_tags "
                                  "FROM dishes WHERE kind = :k ORDER BY recommendation_score DESC LIMIT 2",
                                  {"k": kind}):
                        out.append(_dish_payload(c, round(prob * 50, 1), f"判定为「{kind}」类食物"))
                    break
    raw = [{"label": l, "prob": round(p * 100, 1)} for l, p in predictions]
    return out, raw


def recognize(image_bytes: bytes) -> dict:
    started = time.time()

    # 1) 有豆包 Key 时优先走豆包视觉；失败再按配置决定是否回落本地模型
    if VISION_BACKEND in ("auto", "doubao") and 豆包视觉.available():
        result = _doubao_recognize(image_bytes)
        if result is not None:
            return result
        if VISION_BACKEND == "doubao":
            raise RuntimeError("豆包视觉调用失败，请检查 VISION_MODEL 是否支持图片或网络是否可用")

    if VISION_BACKEND == "off":
        raise RuntimeError("图像识别已关闭（VISION_BACKEND=off）")

    # 2) 本地模型兜底
    if not _load_model():
        raise RuntimeError(_error or "图像识别模型不可用（请先安装 torch 与 transformers）")

    if _clip is not None:
        dishes, raw = _clip_predict(image_bytes, VISION_CONF_TOP + 2)
    else:
        dishes, raw = _mobilenet_fallback(image_bytes)

    total_calories = round(sum(num(x.get("calories")) * num(x.get("portion"), 1) for x in dishes), 1)
    return {
        "dishes": dishes[:VISION_CONF_TOP + 2],
        "totalCalories": total_calories,
        "estimatedCount": 0,
        "newDishCount": 0,
        "model": _backend,
        "backend": _backend,
        "provider": "local",
        "providerName": "本地图像模型",
        "topPredictions": raw[:5],
        "elapsedMs": int((time.time() - started) * 1000),
    }

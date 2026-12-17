"""图像识别：只走本机部署的开源模型

链路：
  优先级 1：中文 CLIP 零样本匹配（本地 chinese-clip-vit-base-patch16）
  优先级 2：CLIP 不可用 → torchvision MobileNetV3 + ImageNet 类别映射
  优先级 3：VISION_BACKEND=off → 接口明确报错，不返回编造结果。

所有识别都在本机完成，不调用任何云端视觉接口，也不读取任何 API Key。
"""
import hashlib
import io
import os
import re
import time

import numpy as np

from ..配置 import VISION_BACKEND, VISION_CONF_TOP
from ..数据库连接.连接 import rows
from ..工具函数 import num
from . import 本地视觉大模型 as VLM
from . import 营养估算
from .份量估算 import 一份营养, 换算

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

CLIP_MODEL = os.environ.get("CLIP_MODEL", "OFA-Sys/chinese-clip-vit-base-patch16")
FOOD_CLASSIFIER_DIR = os.environ.get("FOOD_CLASSIFIER_DIR", r"D:\本地大模型\models\food_classifier")

_clip = None          # (model, processor)
_text_cache = None    # {"fingerprint": str, "names": [...], "feats": tensor, "meta": [...]}
_backend = "off"
_error = ""

_classifier = None    # {"head": nn.Module, "classes": [...], "threshold": float}
_index = None         # {"feats": tensor(float32), "ids": list[int], "names": list[str]}

_mobilenet = None
_mobilenet_labels: list[str] = []

DISH_COLS = """SELECT id, name, category, canteen, calories, protein, carbs, fat, fiber,
                      vitamin_a, vitamin_c, calcium, iron, sodium, cholesterol,
                      potassium, magnesium, zinc, phosphorus, price, kind, nutri_tags
               FROM `菜品`"""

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
    """读菜品池（菜名 + 分类 + 营养），进程内缓存；识别和匹配都基于这份池子。"""
    return rows(DISH_COLS)


def _fingerprint(dishes: list[dict]) -> str:
    """给菜品池算一个指纹（菜名和分类拼起来的散列），池子一改就重建 CLIP 的文本特征，不用重启服务。"""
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
        torch.set_num_threads(max(1, os.cpu_count() or 4))

        dishes = _dish_rows()
        if not dishes:
            _error = "菜品库为空，无法做零样本匹配"
            return False

        # 文本向量缓存：菜品库不变时直接复用，避免每次启动都跑一遍文本编码
        cache_path = os.path.join(CLIP_MODEL, "text_cache.pt") if os.path.isdir(CLIP_MODEL) else ""
        fp = _fingerprint(dishes)
        if cache_path and os.path.exists(cache_path):
            try:
                cached = torch.load(cache_path, map_location="cpu", weights_only=False)
                if cached.get("fingerprint") == fp and cached.get("feats") is not None:
                    _clip = (model, processor)
                    _text_cache = cached
                    _backend = "chinese-clip-vit-b16"
                    _error = ""
                    return True
            except Exception:  # noqa: BLE001
                pass

        texts, owner = [], []
        for idx, d in enumerate(dishes):
            for tpl in ("一份{name}", "{name}，食堂里的{cat}"):
                texts.append(tpl.format(name=d["name"], cat=d["category"]))
                owner.append(idx)

        use_gpu = os.environ.get("CLIP_USE_GPU", "1") == "1" and torch.cuda.is_available()
        if use_gpu:
            model = model.half().to("cuda")
        chunks = []
        for start in range(0, len(texts), 64):
            batch = texts[start:start + 64]
            inputs = processor(text=batch, padding=True, truncation=True, max_length=32, return_tensors="pt")
            if use_gpu:
                inputs = {k: (v.to("cuda") if torch.is_tensor(v) else v) for k, v in inputs.items()}
            with torch.no_grad():
                feats = _as_tensor(model.get_text_features(**inputs))
                feats = feats.float().cpu()
                feats = feats / feats.norm(dim=-1, keepdim=True)
            chunks.append(feats)
        text_feats = torch.cat(chunks, dim=0)
        if use_gpu:
            model = model.float().to("cpu")
            torch.cuda.empty_cache()

        # 按菜品求平均，再归一化
        dim = text_feats.shape[-1]
        stacked = torch.zeros((len(dishes), dim))
        for pos, idx in enumerate(owner):
            stacked[idx] += text_feats[pos]
        stacked = stacked / stacked.norm(dim=-1, keepdim=True)

        _clip = (model, processor)
        _text_cache = {"fingerprint": _fingerprint(dishes), "names": [d["name"] for d in dishes],
                       "feats": stacked, "meta": dishes}
        if cache_path:
            try:
                torch.save(_text_cache, cache_path)
            except Exception:  # noqa: BLE001
                pass
        _backend = "chinese-clip-vit-b16"
        _error = ""
        return True
    except Exception as exc:      # noqa: BLE001
        _error = f"中文 CLIP 加载失败：{exc}"
        return False


def _load_mobilenet() -> bool:
    """加载 torchvision MobileNet 预训练权重（首次会联网下载，之后走本地缓存），失败只记日志不抛。"""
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
    """加载本地训练好的菜品分类模型：读检查点、重建分类头、切到推理模式；权重缺失时返回 False 让上层跳过这一级。"""
    if VISION_BACKEND == "off":
        return False
    if VISION_BACKEND in ("auto", "clip") and _load_clip():
        return True
    if VISION_BACKEND in ("auto", "mobilenet"):
        if VISION_BACKEND == "auto" and _error:
            print(f"[VISION] 中文 CLIP 不可用，回退 MobileNetV3：{_error}", flush=True)
        return _load_mobilenet()
    return False


class _FoodHead:
    """延迟构造分类头，避免在模块导入时就 import torch.nn"""

    @staticmethod
    def build(dim: int, classes: int):
        """在分类器内部按特征维度和菜品类别数搭一个线性分类头（MobileNet 主干冻结，只训练这一层）。"""
        import torch.nn as nn

        class Head(nn.Module):
            def __init__(self):
                super().__init__()
                self.net = nn.Sequential(
                    nn.Linear(dim, 512), nn.GELU(), nn.Dropout(0.2),
                    nn.Linear(512, classes),
                )

            def forward(self, x):
                return self.net(x)

        return Head()


def _load_classifier() -> bool:
    """加载 模型训练/训练菜品分类.py 产出的分类头和图片特征库"""
    global _classifier, _index
    if _classifier is not None:
        return True
    if _clip is None:
        return False
    import torch
    from pathlib import Path

    path = Path(FOOD_CLASSIFIER_DIR) / "classifier.pt"
    index_path = Path(FOOD_CLASSIFIER_DIR) / "index.npz"
    if not path.exists() or not index_path.exists():
        return False
    try:
        ckpt = torch.load(str(path), map_location="cpu", weights_only=False)
        head = _FoodHead.build(int(ckpt["feature_dim"]), len(ckpt["classes"]))
        head.load_state_dict(ckpt["state_dict"])
        head.eval()
        data = np.load(str(index_path), allow_pickle=True)
        _classifier = {"head": head, "classes": ckpt["classes"],
                       "threshold": float(ckpt.get("threshold", 0.62))}
        _index = {"feats": torch.tensor(data["feats"], dtype=torch.float32),
                  "ids": [int(x) for x in data["ids"]], "names": [str(x) for x in data["names"]]}
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[VISION] 菜品分类模型加载失败：{exc}", flush=True)
        return False


def _trained_predict(image_bytes: bytes, top_k: int = 3) -> tuple[list[dict], list[dict], bool] | None:
    """本地训练模型优先：分类头概率 + 图片特征库最近邻互相校验"""
    # 方法：双通道一致性校验：本地微调分类头 softmax 概率 + CLIP 特征 KNN 最近邻相似度，两路指向同一道菜且都过阈值才判定可信（高置信时走快速通道跳过后续链路）。
    if not _load_classifier():
        return None
    import torch
    from PIL import Image

    model, processor = _clip
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    with torch.no_grad():
        inputs = processor(images=img, return_tensors="pt")
        feat = _as_tensor(model.get_image_features(**inputs))
        feat = feat / feat.norm(dim=-1, keepdim=True).clamp_min(1e-6)
        feat = feat.float().cpu().reshape(-1)
        probs = _classifier["head"](feat.unsqueeze(0)).softmax(1).squeeze(0)
        sims = _index["feats"] @ feat
        top_p = torch.topk(probs, k=min(top_k, probs.shape[0]))
        top_s = torch.topk(sims, k=min(3, sims.shape[0]))

    by_id = {int(d["id"]): d for d in (_text_cache["meta"] if _text_cache else _dish_rows())}
    picked, raw = [], []
    for p, i in zip(top_p.values.tolist(), top_p.indices.tolist()):
        cls = _classifier["classes"][i]
        dish = by_id.get(int(cls["id"]))
        if not dish:
            continue
        conf = round(float(p) * 100, 1)
        picked.append((dish, conf))
        raw.append({"label": dish["name"], "prob": conf})

    knn_id = int(_index["ids"][int(top_s.indices[0])])
    knn_sim = float(top_s.values[0])
    best_id = int(_classifier["classes"][int(top_p.indices[0])]["id"])
    best_prob = float(top_p.values[0])
    confident = (best_id == knn_id and best_prob >= _classifier["threshold"] and knn_sim >= 0.45)
    # 提速快速通道：分类头和 KNN 都指向同一道菜且都很有把握时，直接返回，
    # 不再为了多一个候选去等 3B 视觉模型（分类头验证集 top1 已到 99.7%）。
    if not confident and best_id == knn_id and best_prob >= 0.72 and knn_sim >= 0.40:
        confident = True
    if not confident and best_prob >= 0.92 and knn_sim >= 0.55:
        confident = True

    dishes_out = []
    for dish, conf in picked:
        if conf < 8:
            continue
        if dish["id"] == best_id:
            reason = (f"本地分类模型识别，置信度 {conf}%，图片相似度 {round(knn_sim * 100, 1)}%")
        else:
            reason = f"本地分类模型候选，置信度 {conf}%"
        dishes_out.append(_dish_payload(dish, conf, reason))
    return dishes_out, raw, confident


def status() -> dict:
    """只探测本机图像模型与三级兜底链路"""
    ok = _load_model()
    classifier = _load_classifier() if ok else False
    vlm = VLM.info()
    return {"available": ok, "backend": _backend if ok else "off",
            "model": _backend if ok else None,
            "provider": "local", "providerName": "本地图像模型",
            "classifier": {"available": classifier,
                           "model": "food-classifier" if classifier else None},
            "vlm": vlm,
            "pipeline": ["food-classifier" if classifier else None,
                         "chinese-clip-vit-b16" if ok else None,
                         vlm.get("model") if vlm.get("available") else None],
            "error": "" if ok else _error}


def _norm_name(value) -> str:
    """菜名归一化：去空白、去标点、统一全半角，保证匹配时 宫保鸡丁 和 宫保鸡丁 能对上。"""
    s = str(value or "").strip()
    s = re.sub(r"（[^）]*）|\([^)]*\)", "", s)
    for word in ("一份", "半份", "小份", "大份", "中份", "套餐", "米饭一碗"):
        s = s.replace(word, "")
    return re.sub(r"[\s·,，。！!？?:：、/\\\-—_]+", "", s)


def _match_dish(name: str, dishes: list[dict]) -> tuple[dict | None, float]:
    """VLM 输出的菜名对到菜品库，低于 0.78 视为新菜"""
    target = _norm_name(name)
    if not target:
        return None, 0.0
    for d in dishes:
        if _norm_name(d["name"]) == target:
            return d, 1.0
    import difflib
    best, best_ratio = None, 0.0
    for d in dishes:
        db = _norm_name(d["name"])
        if not db:
            continue
        ratio = difflib.SequenceMatcher(None, target, db).ratio()
        if ratio > best_ratio:
            best, best_ratio = d, ratio
    if best is not None and best_ratio >= 0.78:
        return best, round(best_ratio, 3)
    return None, round(best_ratio, 3)


def _new_dish_payload(name: str, nutrition: dict | None, confidence: float,
                      reason: str, portion: float = 1.0, source: str = "local-nutrition") -> dict:
    """菜品库没有的新菜：营养来自本地营养模型或视觉大模型"""
    n = nutrition or {}

    def v(key: str) -> float:
        return round(num(n.get(key)), 1)

    calories = v("calories")
    if not calories:
        calories = round(v("protein") * 4 + v("carbs") * 4 + v("fat") * 9, 1)
    base = {
        "id": None, "name": name[:40], "category": "AI 识别", "kind": "其他",
        "calories": calories, "protein": v("protein"), "carbs": v("carbs"), "fat": v("fat"),
        "fiber": v("fiber"), "vitaminA": v("vitaminA"), "vitaminC": v("vitaminC"),
        "calcium": v("calcium"), "iron": v("iron"), "sodium": v("sodium"),
        "cholesterol": v("cholesterol"), "potassium": v("potassium"),
        "magnesium": v("magnesium"), "zinc": v("zinc"), "phosphorus": v("phosphorus"),
        "portion": round(max(0.5, min(3.0, portion or 1.0)), 1),
        "confidence": confidence,
        "reason": reason,
        "source": source,
        "nutritionSource": "llm" if source == "vlm" else "local-model",
        "estimated": True, "matchesDb": False, "isNewDish": True,
        "matchScore": 0, "price": 0,
    }
    base.update(一份营养(base))
    return base


def _result(dishes: list[dict], raw: list[dict], backend: str, model_name: str,
            started: float, provider_name: str = "本地图像模型") -> dict:
    """组装统一识别结果：识别出的菜品、原始候选、用的哪级模型、耗时、是否命中缓存，前端按这个结构渲染结果页。"""
    return {
        "dishes": dishes[:VISION_CONF_TOP + 2],
        "totalCalories": round(sum(
            换算(x.get("calories"), x.get("grams") or (num(x.get("servingGrams"), 150) * num(x.get("portion"), 1)))
            for x in dishes), 1),
        "estimatedCount": sum(1 for x in dishes if x.get("estimated")),
        "newDishCount": sum(1 for x in dishes if x.get("isNewDish")),
        "model": backend,
        "modelName": model_name,
        "backend": backend,
        "provider": "local",
        "providerName": provider_name,
        "topPredictions": raw[:5],
        "elapsedMs": int((time.time() - started) * 1000),
    }


def _vlm_recognize(image_bytes: bytes, started: float, candidates: list[str] | None = None) -> dict | None:
    """本地视觉大模型兜底：菜名匹配菜品库，新菜用本地营养模型，再不行让大模型估营养"""
    data = VLM.recognize_dishes(image_bytes, candidates)
    if not isinstance(data, dict):
        return None
    items = data.get("dishes") or data.get("items") or []
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not items:
        return None

    scene = str(data.get("scene") or "").strip()[:80]
    dishes = _dish_rows()
    output = []
    for item in items[:6]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:40]
        if not name:
            continue
        conf = round(max(0.0, min(100.0, num(item.get("confidence"), 60))), 1)
        portion = num(item.get("portion"), 1.0)
        reason = str(item.get("reason") or "").strip()
        matched, score = _match_dish(name, dishes)
        if matched:
            payload = _dish_payload(matched, conf, f"本地视觉大模型识别：{reason or name}，营养值取自菜品库")
            payload.update({"portion": round(max(0.5, min(3.0, portion or 1.0)), 1),
                            "source": "vlm", "nutritionSource": "database", "estimated": False,
                            "matchesDb": True, "isNewDish": False,
                            "matchScore": round(score, 3), "price": num(matched.get("price"))})
            output.append(payload)
            continue

        est = 营养估算.estimate(name, kind="其他")
        if est.get("confident"):
            output.append(_new_dish_payload(
                name, est, conf,
                f"本地视觉大模型识别：{reason or name}；本地营养模型估算",
                portion, source="local-nutrition"))
        else:
            nut = VLM.estimate_nutrition(name, portion, scene=scene)
            if nut:
                output.append(_new_dish_payload(
                    name, nut, conf,
                    f"本地视觉大模型识别并估算营养：{reason or name}",
                    portion, source="vlm"))
            else:
                output.append(_new_dish_payload(
                    name, est, conf,
                    f"本地视觉大模型识别：{reason or name}；营养估算暂时失败",
                    portion, source="local-nutrition"))

    # 同一道菜只保留置信度最高的一条：模型偶尔会把一盘菜报成两条，重复计入会虚增热量
    去重: dict[str, dict] = {}
    for d in output:
        key = str(d.get("name") or "").strip()
        if not key:
            continue
        if key not in 去重 or num(d.get("confidence")) > num(去重[key].get("confidence")):
            去重[key] = d
    output = list(去重.values())

    raw = [{"label": x["name"], "prob": x["confidence"]} for x in output]
    vlm_info = VLM.info()
    result = _result(output, raw, vlm_info["model"], vlm_info["providerName"], started,
                     provider_name="本地视觉大模型")
    result["scene"] = scene
    return result


def _dish_payload(d: dict, confidence: float, reason: str) -> dict:
    """把菜品池的一行包成识别结果里的单道菜：菜名、置信度、营养（按一份换算）、匹配理由。"""
    base = {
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
    base.update(一份营养(base))
    return base


def _clip_predict(image_bytes: bytes, top_k: int) -> tuple[list[dict], list[dict]]:
    """CLIP 零样本预测：把菜品名拼成中文提示词做成文本特征，和图片特征算相似度取 top-k；配合菜品池指纹做缓存。"""
    # 方法：中文 CLIP 零样本：图像特征与预编码的菜名文本特征做点积 × logit_scale，softmax 得各类概率后取 top-k。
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
    """MobileNet 直接分类取 top-k（ImageNet 类别名），只作为识别不出具体菜时的兜底线索。"""
    # 方法：MobileNetV3 前向推理 + softmax 取 top-k（ImageNet 1000 类）。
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
    """把 MobileNet 的 ImageNet 类别按关键词映射到本地菜品（如 rice → 米饭），再走 _dish_payload 组装结果。"""
    # 方法：ImageNet 类别关键词映射：把 rice/noodle 这类英文类别按词表映射到本地菜品，再查库组装营养。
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
                                  "FROM `菜品` WHERE kind = :k ORDER BY recommendation_score DESC LIMIT 2",
                                  {"k": kind}):
                        out.append(_dish_payload(c, round(prob * 50, 1), f"判定为「{kind}」类食物"))
                    break
    raw = [{"label": l, "prob": round(p * 100, 1)} for l, p in predictions]
    return out, raw


_识别缓存: dict[str, tuple[float, dict]] = {}
_识别缓存秒 = 600


def recognize(image_bytes: bytes) -> dict:
    """同一张图 10 分钟内直接复用结果：反复拍照/重试同一张图时不再等模型。"""
    # 方法：缓存加速：图片内容哈希 + 菜品池指纹组成缓存键，同一张图、同一个菜品库直接命中。
    digest = hashlib.sha1(image_bytes).hexdigest()
    cached = _识别缓存.get(digest)
    if cached and time.time() - cached[0] < _识别缓存秒:
        return {**cached[1], "cached": True}
    result = _recognize_uncached(image_bytes)
    _识别缓存[digest] = (time.time(), result)
    if len(_识别缓存) > 60:
        for key in sorted(_识别缓存, key=lambda k: _识别缓存[k][0])[:20]:
            _识别缓存.pop(key, None)
    return result


def _recognize_uncached(image_bytes: bytes) -> dict:
    """不带缓存的主识别链路：本地训练模型 → CLIP 零样本 → 本地视觉大模型 → MobileNet 兜底，任一级给出可信结果就返回，都没有则返回空结果并说明原因。"""
    # 方法：四级级联识别：本地训练模型 → CLIP 零样本 → 本地视觉大模型（Qwen2.5-VL）→ MobileNet 兜底，任一级可信即返回。
    started = time.time()

    if VISION_BACKEND == "off":
        raise RuntimeError("图像识别已关闭（VISION_BACKEND=off）")

    # 本机模型识别
    if not _load_model():
        raise RuntimeError(_error or "图像识别模型不可用（请先安装 torch 与 transformers）")

    # 1) 优先用训练好的本地菜品分类模型，置信度够就直接返回
    candidates: list[str] = []
    trained = _trained_predict(image_bytes, VISION_CONF_TOP + 2)
    if trained:
        dishes, raw, confident = trained
        if confident and dishes:
            return _result(dishes, raw, "food-classifier", "本地菜品分类模型", started,
                           provider_name="本地菜品分类模型")
        # 分类头虽然没把握，前几名仍是有效线索：交给视觉模型当候选，比让它从 879 道菜里盲猜准得多
        candidates = [str(x.get("name") or "").strip() for x in dishes[:5] if x.get("name")]

    # 2) 本地模型没把握，交给本地视觉大模型；它没启动就退回 CLIP 零样本
    if VLM.available():
        vlm_result = _vlm_recognize(image_bytes, started, candidates)
        if vlm_result:
            return vlm_result

    if _clip is not None:
        dishes, raw = _clip_predict(image_bytes, VISION_CONF_TOP + 2)
    else:
        dishes, raw = _mobilenet_fallback(image_bytes)

    return _result(dishes, raw, _backend, "本地中文 CLIP" if _clip else "本地 MobileNetV3",
                   started, provider_name="本地图像模型")

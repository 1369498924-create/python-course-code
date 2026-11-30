"""自然语言处理：jieba 分词 + 意图识别 + 菜名实体抽取

支持的说法举例：
  「我今天吃了多少热量」「今天超标了没」「晚饭吃什么」「我缺蛋白质吗」
  「跑了 30 分钟能消耗多少」「麻辣香锅多少卡」
"""
import re

import jieba

from ..数据库连接.连接 import rows

# 意图关键词表（先匹配具体、再匹配宽泛）
INTENT_RULES = [
    ("exercise", ["运动多久", "跑多久", "要跑", "消耗多少", "运动消耗", "怎么减", "减掉", "消耗掉"]),
    ("over_limit", ["超标", "超了", "超没超", "吃多了", "超过"]),
    ("recommend", ["吃什么", "推荐", "晚饭", "午饭", "早餐", "夜宵", "点菜"]),
    ("gap", ["缺", "缺口", "不够", "有没有补够", "补什么"]),
    ("assessment", ["测评", "评测", "打分", "风险"]),
    ("intake", ["吃了多少", "摄入", "热量", "卡路里", "千卡", "蛋白", "脂肪", "碳水", "营养"]),
]

NUTRIENT_WORDS = {
    "热量": "calories", "千卡": "calories", "卡路里": "calories", "能量": "calories",
    "蛋白": "protein", "蛋白质": "protein",
    "碳水": "carbs", "脂肪": "fat", "油": "fat",
    "纤维": "fiber", "膳食纤维": "fiber",
    "维生素c": "vitaminC", "维生素a": "vitaminA",
    "钙": "calcium", "铁": "iron", "钠": "sodium", "盐": "sodium",
}

_dish_names: list[str] | None = None


def dish_names() -> list[str]:
    global _dish_names
    if _dish_names is None:
        _dish_names = [r["name"] for r in rows("SELECT name FROM dishes ORDER BY LENGTH(name) DESC")]
    return _dish_names


def parse(text: str) -> dict:
    text = (text or "").strip()
    tokens = [t for t in jieba.lcut(text) if t.strip()]

    # 菜名实体：去掉标点后按长度从长到短匹配，避免「鱼」抢先命中「鱼香肉丝」
    compact = re.sub(r"[\s，。,.！!？?、]", "", text)
    found = []
    for name in dish_names():
        if name in compact and not any(name in x for x in found):
            found.append(name)

    nutrients = []
    low = text.lower()
    for word, key in NUTRIENT_WORDS.items():
        if word in low or word in text:
            if key not in nutrients:
                nutrients.append(key)

    intents = []
    for intent, keywords in INTENT_RULES:
        if any(k in text for k in keywords):
            intents.append(intent)

    # 数字抽取：识别「30 分钟」「两碗」「500 克」这类量词
    amounts = re.findall(r"(\d+(?:\.\d+)?)\s*(分钟|min|个|组|碗|克|g|千卡|卡)", text)

    # 问某道菜的营养：句子里出现了菜名 + 问营养/热量的说法
    if found and any(k in text for k in ("多少", "卡", "热量", "几卡", "营养", "含量", "蛋白", "脂肪", "钠", "好吃")):
        intents = ["dish_info"] + [x for x in intents if x != "dish_info"]

    if not intents:
        intents = ["chat"]
    if "intake" in intents and "over_limit" in intents:
        intents.remove("intake")
    if "recommend" in intents and "intake" in intents and len(intents) > 2:
        intents.remove("intake")

    return {
        "text": text,
        "tokens": tokens,
        "intents": intents,
        "primaryIntent": intents[0],
        "dishes": found,
        "nutrients": nutrients,
        "amounts": [{"value": float(a[0]), "unit": a[1]} for a in amounts],
    }

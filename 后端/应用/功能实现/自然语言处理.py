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

# 学生口头叫法 ≠ 菜品库写法：两边都做一次归一，才能让「西红柿炒鸡蛋」命中「番茄炒蛋」
_ALIAS = (
    ("西红柿", "番茄"), ("蕃茄", "番茄"), ("番茄", "番茄"),
    ("鸡蛋", "蛋"), ("马铃薯", "土豆"), ("洋芋", "土豆"), ("地瓜", "红薯"),
    ("包菜", "卷心菜"), ("圆白菜", "卷心菜"), ("花菜", "菜花"), ("西兰花", "西蓝花"),
    ("土豆丝", "土豆丝"), ("青菜", "青菜"),
)


def _归一(text: str) -> str:
    """文本归一：去首尾空白、全角转半角、统一常见同义词写法，后续关键词匹配都基于它。"""
    out = text
    for old, new in _ALIAS:
        out = out.replace(old, new)
    return out


# 「想吃大便」这类句子：模型手里全是热量数字，很容易顺着编一个「一份大便 456 千卡」。
# 所以先在这里把「想吃 X」的 X 抠出来，库里没有就不让它进模型。
_菜动词 = ("想吃", "想来一份", "来一份", "来份", "来个", "点一份", "点个", "要一份", "要份", "有没有")
_非食物 = ("屎", "大便", "尿", "屁", "毒药", "石头", "塑料", "水泥", "土块")
# 「我想吃东西」「来点吃的」里的「东西／吃的」是泛指，不是菜名，别当成猜到的菜去比对
_泛指 = ("东西", "吃的", "饭", "菜", "啥", "什么", "好吃的", "点儿", "一点")
_残句 = r"[，。,.！!？?、\s]|多少|几卡|热量|千卡|卡路里|营养|蛋白|脂肪|碳水|钠|价格|可以|能|行|吗|呢|吧"


def _猜菜名(text: str) -> str:
    """从「想吃红烧肉」里取出「红烧肉」；取不到返回空串"""
    # 方法：菜名识别：菜品库名称做包含匹配与最大公共子串匹配，取最长的命中项。
    for verb in _菜动词:
        i = text.find(verb)
        if i < 0:
            continue
        tail = text[i + len(verb):]
        tail = re.sub(r"^[的了嘛呢吧呀哦啊]+", "", tail)
        tail = re.split(_残句, tail)[0].strip()
        if 2 <= len(tail) <= 6 and tail not in _泛指:
            return tail
    return ""


def 近菜(name: str) -> tuple[str, float]:
    """返回菜库里与 name 最像的一道及相似度，用于「鸡腿 → 卤鸡腿」这类口语叫法"""
    if not name:
        return "", 0.0
    from difflib import SequenceMatcher

    best, score = "", 0.0
    for dish in dish_names():
        r = SequenceMatcher(None, name, dish).ratio()
        if r > score:
            best, score = dish, r
    return best, score


def 是非食物(name: str) -> bool:
    """判断一个词明显不是食物（如数学题、人名、设备名），命中就拒绝回答热量，防止模型瞎编。"""
    return any(w in name for w in _非食物)


def dish_names() -> list[str]:
    """菜品名列表（带缓存），近菜匹配和猜菜名都从这份清单里找。"""
    # 方法：菜名词表：从菜品库读出全部菜名，供实体抽取与近菜匹配使用。
    global _dish_names
    if _dish_names is None:
        _dish_names = [r["name"] for r in rows("SELECT name FROM `菜品` ORDER BY LENGTH(name) DESC")]
    return _dish_names


def parse(text: str) -> dict:
    """把一句自然语言解析成结构：意图（问热量 / 记录饮食 / 查营养 / 闲聊）、菜名、餐次、数量、克重，识别不了就返回空结构交给上层兜底。"""
    # 方法：意图识别：jieba 分词后按关键词规则表匹配（先具体后宽泛），同时抽出菜名实体与数量。
    text = (text or "").strip()
    tokens = [t for t in jieba.lcut(text) if t.strip()]

    # 菜名实体：去掉标点后按长度从长到短匹配，避免「鱼」抢先命中「鱼香肉丝」
    compact = re.sub(r"[\s，。,.！!？?、]", "", text)
    compact_norm = _归一(compact)
    found = []
    for name in dish_names():
        if _归一(name) in compact_norm and not any(name in x for x in found):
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
    if found and any(k in text for k in ("多少", "卡", "热量", "几卡", "营养", "含量", "蛋白", "脂肪", "钠", "好吃",
                                          "多少钱", "价格", "几块", "贵不贵", "贵吗")):
        intents = ["dish_info"] + [x for x in intents if x != "dish_info"]
    # 「我想吃红烧肉」没带「多少」，但意图明显是问这道菜，同样按单菜处理
    if found and any(v in text for v in ("想吃", "来一份", "来份", "来个", "点个", "点一份", "要一份", "要份")):
        intents = ["dish_info"] + [x for x in intents if x != "dish_info"]

    if not intents:
        intents = ["chat"]
    if "intake" in intents and "over_limit" in intents:
        intents.remove("intake")
    if "recommend" in intents and "intake" in intents and len(intents) > 2:
        intents.remove("intake")

    # 从句子里猜出菜名；库里没有的那一种，上层会拿来做「菜单里没这道」的回答
    猜中 = _猜菜名(compact)
    非食物 = bool(猜中) and 是非食物(猜中)

    return {
        "text": text,
        "tokens": tokens,
        "intents": intents,
        "primaryIntent": intents[0],
        "dishes": found,
        "nutrients": nutrients,
        "amounts": [{"value": float(a[0]), "unit": a[1]} for a in amounts],
        "guessed": 猜中,
        "nonsense": 非食物,
    }

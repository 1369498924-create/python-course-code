"""份量换算：菜品库里的 calories/蛋白/碳水等营养值统一按每 100 克记录。

用户看到的“一份”“半只”“一只”需要换算成克，再按 100 克基准折算，
避免把“每 100 克 200 千卡”直接当成“一份 200 千卡”。

这里的克重是校园食堂常见份量的估算值，用于展示和记录，不是精确称重。
"""

from __future__ import annotations

from typing import Any

# 按菜品名精确覆盖（克）
名称份量 = {
    "白切鸡": 150,
    "米饭": 200,
    "白米饭": 200,
    "糙米饭": 200,
    "紫米饭": 200,
    "白馒头": 100,
    "馒头": 100,
    "全麦馒头": 100,
    "花卷": 100,
    "鲜肉大包": 100,
    "鲜肉包子": 100,
    "包子": 100,
    "白粥": 300,
    "水煮蛋": 50,
    "茶叶蛋": 50,
    "卤蛋": 50,
    "酸奶": 200,
    "牛奶": 250,
    "豆浆": 350,
    "苹果": 150,
    "香蕉": 120,
    "橘子": 150,
    "橙子": 150,
    "黄焖鸡米饭": 500,
}

# 按菜品类型兜底（克/份）
种类份量 = {
    "面食": 100,
    "五谷": 200,
    "粥类": 300,
    "汤羹": 300,
    "肉蛋": 150,
    "蔬果": 150,
    "水果": 150,
    "零食": 50,
    "甜品": 100,
    "饮品": 400,
    "泥糊": 150,
}

# 整只/半只禽类：按可食部分估算
整禽类 = {"白切鸡", "盐焗鸡", "烤鸡", "烧鸡", "卤鸡", "手撕鸡"}

# 面条、饺子、粉这类一碗的份量比包子大
大份主食关键词 = ("面", "粉", "饺", "馄饨", "抄手")


def 标准份克(name: str = "", kind: str = "") -> int:
    """返回一道菜常见一份的克重估算。"""
    # 方法：份量查表：先按菜名精确覆盖，再按菜品大类取默认克重（汤 300g、面食 100g 等）。
    name = (name or "").strip()
    if name in 名称份量:
        return 名称份量[name]
    if "粥" in name:
        return 300
    if "汤" in name or "羹" in name:
        return 300
    if any(word in name for word in 大份主食关键词):
        return 250
    if "米饭" in name and len(name) <= 5:
        return 200
    return 种类份量.get((kind or "").strip(), 150)


def 是整禽(name: str = "") -> bool:
    """判断菜名是不是整只的鸡、鸭、鱼、肘子这类按只计量的菜，决定用整只克重还是标准份克重。"""
    name = (name or "").strip()
    if name in 整禽类:
        return True
    return any(word in name for word in ("白切鸡", "盐焗鸡", "烤鸡", "烧鸡", "手撕鸡"))


def 份量选项(name: str = "", kind: str = "", calories: float = 0) -> list[dict[str, Any]]:
    """整禽类给“半只/一只”快捷选项；其它菜返回空数组。"""
    if not 是整禽(name):
        return []
    return [
        {"label": "半只", "grams": 500, "calories": 换算(calories, 500)},
        {"label": "一只", "grams": 1000, "calories": 换算(calories, 1000)},
    ]


def 换算(per100: float, grams: float) -> float:
    """把每 100 克营养值换算到指定克重。"""
    # 方法：份数→克重：份数 × 一份克重；整禽类支持“半只/一只”固定克重，普通菜始终跟份数走。
    try:
        return round(float(per100) * float(grams) / 100.0, 1)
    except (TypeError, ValueError):
        return 0.0


def 一份营养(d: dict[str, Any]) -> dict[str, Any]:
    """给菜品对象补齐每 100 克/一份的展示字段。"""
    # 方法：营养折算：菜品库按每 100 克记录，实际营养 = 每 100 克值 × 克重 ÷ 100。
    name = str(d.get("name") or "")
    kind = str(d.get("kind") or "")
    grams = 标准份克(name, kind)
    calories = float(d.get("calories") or 0)
    return {
        "caloriesPer100g": round(calories, 1),
        "servingGrams": grams,
        "servingCalories": 换算(calories, grams),
        "portionOptions": 份量选项(name, kind, calories),
    }

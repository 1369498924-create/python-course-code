"""健康限制字典：疾病 / 饮食限制 / 特殊人群 / 过敏原 → 可执行的菜品过滤规则

设计原则：
1. 字典只写“常见、可解释”的通用口径，不冒充医生诊断；
2. 用户自定义输入先做别名/关键词归一化（如“血糖高”→糖尿病），识别不了也保留，
   只给通用清淡建议，不硬删菜品；
3. 硬过滤只用于明确的禁忌（过敏原、疾病明确禁忌、钠/脂/胆固醇明显超标），
   避免把菜单筛空。
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from ..配置 import DATA_DIR
from ..工具函数 import num, parse_tags

# 名称里带这些词时，说明是“无糖/低糖”而不是高糖菜，不能按甜食排除
_低糖豁免词 = ("无糖", "低糖", "少糖", "0糖", "不加糖")
# “鱼香”是味型，不是鱼；痛风和素食不能因此误杀
_鱼香豁免词 = ("鱼香",)


@lru_cache(maxsize=1)
def 字典() -> dict:
    """把 健康限制.json 里的疾病、过敏原、特殊人群三套口径读进内存并缓存，避免每次评估菜品都读文件。"""
    path = DATA_DIR / "健康选项.json"
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def 选项() -> dict:
    """给前端“我的”页用的预设选项（不含规则细节）"""
    d = 字典()
    return {
        "disclaimer": d.get("disclaimer", ""),
        "diseases": [
            {"key": x["key"], "label": x.get("label", x["key"]), "icon": x.get("icon", ""),
             "note": x.get("note", ""), "aliases": x.get("aliases", [])}
            for x in d.get("diseases", [])
        ],
        "dietStyles": [
            {"key": x["key"], "label": x.get("label", x["key"]), "icon": x.get("icon", ""),
             "desc": x.get("desc", ""), "note": x.get("note", "")}
            for x in d.get("dietStyles", [])
        ],
        "specialGroups": [
            {"key": x["key"], "label": x.get("label", x["key"]), "icon": x.get("icon", ""),
             "note": x.get("note", "")}
            for x in d.get("specialGroups", [])
        ],
        "allergens": [
            {"key": x["key"], "icon": x.get("icon", ""), "note": x.get("note", "")}
            for x in d.get("allergens", [])
        ],
    }


def _列表(kind: str) -> list[dict]:
    """按 kind（疾病 / 过敏原 / 特殊人群）取对应的限制清单。"""
    key = {
        "disease": "diseases",
        "diet": "dietStyles",
        "special": "specialGroups",
        "allergen": "allergens",
    }.get(kind, "")
    return 字典().get(key, []) if key else []


def _别名命中(term: str, item: dict) -> bool:
    """精确匹配优先，其次允许“糖尿病前期”这类包含别名的口语输入"""
    s = (term or "").strip()
    if not s:
        return False
    names = [item.get("key", ""), item.get("label", ""), *(item.get("aliases") or [])]
    names = [n for n in names if n]
    if any(s == n for n in names):
        return True
    return any(len(n) >= 2 and n in s for n in names)


def 归一化(term: str, kind: str) -> dict | None:
    """自由文本 → 字典条目；识别不了返回 None

    先找完全相等的名称，再做包含匹配，并且优先选“命中的名称最长”的条目。
    例：输入“1型糖尿病”必须落到 1型糖尿病，不能因为字典里“糖尿病”排在前面
    就归一到普通糖尿病；输入“我有高血压肾病”则优先落到高血压肾病而不是高血压。
    """
    # 方法：别名归一化：用户自定义输入（如“血糖高”）按别名/关键词映射到标准疾病或限制项，映射不到也保留原文。
    s = (term or "").strip()
    if not s:
        return None
    items = _列表(kind)
    if not items:
        return None

    def 名称列表(item: dict) -> list[str]:
        return [n for n in (item.get("key", ""), item.get("label", ""), *(item.get("aliases") or [])) if n]

    def 标记(item: dict) -> dict:
        # 记录命中的是哪个字典，避免“清真/素食”同时存在于饮食限制和特殊人群时归错类
        return {**item, "_字典类型": kind}

    # 1) 标准 key / label 完全相等优先（避免“缺铁性贫血”被“贫血”的别名先抢走）
    for item in items:
        if s == (item.get("key") or "") or s == (item.get("label") or ""):
            return 标记(item)

    # 2) 别名完全相等
    for item in items:
        if any(s == n for n in (item.get("aliases") or [])):
            return 标记(item)

    # 3) 包含匹配：命中的名称越长越具体
    best, best_len = None, 0
    for item in items:
        for n in 名称列表(item):
            if len(n) >= 2 and n in s and len(n) > best_len:
                best, best_len = item, len(n)
    return 标记(best) if best else None


def 归一化过敏原(term: str) -> str:
    """“鸡蛋/牛奶/小麦”这类说法归到标准过敏原 key；识别不了就原样保留"""
    hit = 归一化(term, "allergen")
    return hit["key"] if hit else (term or "").strip()


def 归一化标签(profile: dict) -> dict:
    """把档案里的自由文本归一化成标准标签，供推荐/菜单共用"""
    d = profile or {}
    styles_raw = parse_tags(d.get("diet_style") or d.get("dietStyle"))
    conds_raw = parse_tags(d.get("conditions"))
    special_raw = parse_tags(d.get("special_groups") or d.get("specialGroups"))
    allergy_raw = parse_tags(d.get("allergies"))

    styles, conditions, special = [], [], []
    unknown = []
    for raw, kind, bucket in (
        (styles_raw, "diet", styles),
        (conds_raw, "disease", conditions),
        (special_raw, "special", special),
    ):
        for term in raw:
            hit = 归一化(term, kind)
            if not hit:
                # 用户可能把“血糖高”写在饮食限制里，也可能把“增肌”写在疾病里：
                # 跨字典再找一遍，尽量让自由文本落到正确的规则上
                for alt in ("disease", "diet", "special"):
                    if alt == kind:
                        continue
                    hit = 归一化(term, alt)
                    if hit:
                        break
            if hit:
                bucket_key = {
                    "disease": "conditions", "diet": "styles", "special": "special"
                }.get(hit.get("_字典类型", ""), "")
                if not bucket_key:
                    # 根据命中的字典反推归类
                    if hit["key"] in {x["key"] for x in _列表("disease")}:
                        bucket_key = "conditions"
                    elif hit["key"] in {x["key"] for x in _列表("diet")}:
                        bucket_key = "styles"
                    else:
                        bucket_key = "special"
                target = {"styles": styles, "conditions": conditions, "special": special}[bucket_key]
                if hit["key"] not in target:
                    target.append(hit["key"])
            elif term and term not in unknown:
                unknown.append(term)

    allergies = []
    for term in allergy_raw:
        key = 归一化过敏原(term)
        if key and key not in allergies:
            allergies.append(key)

    return {
        "styles": styles,
        "conditions": conditions,
        "special": special,
        "allergies": allergies,
        "unknown": unknown,
        "rawStyles": styles_raw,
        "rawConditions": conds_raw,
        "rawSpecial": special_raw,
        "rawAllergies": allergy_raw,
    }


def _规则表(kind: str, keys: list[str]) -> list[dict]:
    """按 kind 和用户选中的若干 key，取出这些限制对应的规则条目（该少吃什么、该多补什么、忌口关键词）。"""
    items = {x["key"]: x for x in _列表(kind)}
    return [items[k] for k in keys if k in items]


def 规则(profile: dict) -> dict:
    """返回可直接用于菜单/推荐的规则上下文"""
    # 方法：规则表：疾病/饮食限制/特殊人群/过敏原到可执行过滤条件的字典，硬过滤只用于明确禁忌，避免把菜单筛空。
    labels = 归一化标签(profile)
    rules: list[dict] = []
    seen: set[str] = set()

    for kind, keys in (
        ("disease", labels["conditions"]),
        ("diet", labels["styles"]),
        ("special", labels["special"]),
    ):
        for rule in _规则表(kind, keys):
            if rule["key"] in seen:
                continue
            seen.add(rule["key"])
            rules.append({**rule, "_kind": kind})

    filters = []
    for r in rules:
        label = r.get("label") or r.get("key")
        note = r.get("note") or ""
        filters.append(f"{label}：{note}" if note else label)
    for term in labels["unknown"]:
        filters.append(f"自定义「{term}」：按少油少盐少糖的通用清淡口径，具体忌口请遵医嘱")

    return {
        **labels,
        "rules": rules,
        "filters": filters,
        "hasRestrictions": bool(rules or labels["allergies"] or labels["unknown"]),
    }


def _名称命中(name: str, words: list[str]) -> str:
    """返回命中的词；处理“无糖/鱼香”等豁免"""
    for w in words or []:
        if not w or w not in name:
            continue
        if w in ("糖", "甜", "蜜", "可乐", "果汁", "豆沙", "蛋糕", "奶茶") and any(x in name for x in _低糖豁免词):
            continue
        if w == "鱼" and any(x in name for x in _鱼香豁免词):
            continue
        if w == "辣" and "微辣" in name:
            continue
        return w
    return ""


def _标签集合(d: dict) -> set[str]:
    """把一道菜的 tags、allergens、special_tags 合成一个集合，后面判断命中用它做交集。"""
    tags = set(parse_tags(d.get("tags")))
    tags |= set(parse_tags(d.get("nutri_tags")))
    tags |= set(parse_tags(d.get("special_tags")))
    return tags


def 评估菜(d: dict, ctx: dict) -> tuple[bool, float, list[str], str]:
    """返回 (是否可吃, 加分, 理由, 排除原因)

    排除原因是空字符串时表示保留；非空时前端/推荐直接屏蔽。
    """
    # 方法：菜品评估：菜品标签与名称命中规则表 → 分为硬过滤（过敏原、明确禁忌）与扣分（钠脂偏高）两档。
    name = d.get("name") or ""
    tags = _标签集合(d)
    allergens = set(parse_tags(d.get("allergens")))
    sodium = num(d.get("sodium"))
    fat = num(d.get("fat"))
    carbs = num(d.get("carbs"))
    cholesterol = num(d.get("cholesterol"))
    fiber = num(d.get("fiber"))

    # 1) 过敏原硬过滤：命中就整道菜不出现
    for a in ctx.get("allergies") or []:
        if a and (a in allergens or a in tags or (len(a) >= 2 and a in name)):
            return False, 0.0, [], f"过敏原：{a}"

    bonus = 0.0
    notes: list[str] = []

    # 2) 疾病 / 饮食限制 / 特殊人群规则
    for r in ctx.get("rules") or []:
        label = r.get("label") or r.get("key")
        hit = _名称命中(name, r.get("avoidName") or [])
        if hit:
            return False, 0.0, [], f"{label}：含「{hit}」"

        avoid_tags = set(r.get("avoidTags") or [])
        hit_tag = next((x for x in avoid_tags if x in tags), "")
        if hit_tag:
            return False, 0.0, [], f"{label}：{hit_tag}"

        if r.get("maxSodium") and sodium > num(r["maxSodium"]):
            return False, 0.0, [], f"{label}：钠 {sodium:.0f}mg 超过 {num(r['maxSodium']):.0f}mg"
        if r.get("maxFat") and fat > num(r["maxFat"]):
            return False, 0.0, [], f"{label}：脂肪 {fat:.0f}g 超过 {num(r['maxFat']):.0f}g"
        if r.get("maxCarbs") and carbs > num(r["maxCarbs"]):
            return False, 0.0, [], f"{label}：碳水 {carbs:.0f}g 超过 {num(r['maxCarbs']):.0f}g"
        if r.get("maxCholesterol") and cholesterol > num(r["maxCholesterol"]):
            return False, 0.0, [], f"{label}：胆固醇 {cholesterol:.0f}mg 超过 {num(r['maxCholesterol']):.0f}mg"

        for t in r.get("bonusTags") or []:
            if t in tags:
                bonus += 3
                if len(notes) < 2:
                    notes.append(f"带「{t}」标签，符合{label}")

        if r.get("minFiber") and fiber < num(r["minFiber"]):
            if len(notes) < 2:
                notes.append(f"纤维偏低，{label}建议再配一份蔬菜")

    return True, bonus, notes, ""


def 适合(d: dict, ctx: dict) -> bool:
    """布尔包装：调 评估菜 判断这道菜该用户能不能吃，菜单硬过滤和推荐过滤都用这一个入口。"""
    return 评估菜(d, ctx)[0]


def 摘要(ctx: dict) -> dict:
    """把当前用户的限制规则汇总成前端提示：有忌口时说明会隐藏哪些菜，没有则提示可开启个性化过滤。"""
    return {
        "dietStyle": ctx.get("styles") or [],
        "conditions": ctx.get("conditions") or [],
        "specialGroups": ctx.get("special") or [],
        "allergies": ctx.get("allergies") or [],
        "unknown": ctx.get("unknown") or [],
        "filters": ctx.get("filters") or [],
        "hasRestrictions": bool(ctx.get("hasRestrictions")),
    }

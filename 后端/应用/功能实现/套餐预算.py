"""饮食预算管理 + 按营养需求生成的套餐

流程：
  1. 用户在「我的」或预算页设置每日餐费预算（user_profiles.meal_budget）；
  2. 预算页按早/午/晚比例给出本餐预算，并从菜品库拼 4 种套餐：
     经济 / 均衡 / 高蛋白 / 清淡，每种都有菜品清单、总价、营养合计；
  3. 用户选一个套餐 → 直接记成这一餐（meal_records.total_price 累计），
     页面同步显示今日已花 / 剩余，超预算的套餐不允许下单。
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import text

from ..数据库连接.连接 import execute, one, rows, transaction
from ..工具函数 import num, parse_tags, today_str
from . import 个性化推荐
from . import 健康限制
from .营养计算 import get_targets
from .份量估算 import 标准份克, 换算

餐次比例 = {"breakfast": 0.25, "lunch": 0.40, "dinner": 0.35, "snack": 0.10}
餐次中文 = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "snack": "加餐"}

套餐样式 = [
    ("economic", "经济套餐", "🪙", "先保证吃饱，价格压到最低"),
    ("balanced", "均衡套餐", "⚖️", "热量、蛋白、纤维按本餐目标配比"),
    ("protein", "高蛋白套餐", "💪", "同样的钱，蛋白质尽量多"),
    ("light", "清淡套餐", "🥗", "低脂低钠，胃炎/三高更友好"),
]


def 确保字段():
    """老库升级：档案加每日 + 早/午/晚独立餐费预算，饮食记录加总价"""
    for 表, 字段, 类型 in [
        ("健康档案", "meal_budget", "DECIMAL(10,2) DEFAULT 0"),
        ("健康档案", "meal_budget_breakfast", "DECIMAL(10,2) DEFAULT 0"),
        ("健康档案", "meal_budget_lunch", "DECIMAL(10,2) DEFAULT 0"),
        ("健康档案", "meal_budget_dinner", "DECIMAL(10,2) DEFAULT 0"),
        ("三餐记录", "total_price", "DECIMAL(10,2) DEFAULT 0"),
    ]:
        col = one(
            "SELECT COUNT(*) AS c FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = :t AND column_name = :c",
            {"t": 表, "c": 字段},
        )
        if not col or col["c"] == 0:
            execute(f"ALTER TABLE `{表}` ADD COLUMN {字段} {类型}")


def _预算详情(user_id: int) -> dict:
    """读该用户的预算行（总预算 + 三餐预算），没设过就给默认结构。"""
    p = one(
        "SELECT meal_budget, meal_budget_breakfast, meal_budget_lunch, meal_budget_dinner "
        "FROM `健康档案` WHERE user_id = :uid",
        {"uid": user_id},
    ) or {}
    total = num(p.get("meal_budget"))
    各餐 = {
        "breakfast": num(p.get("meal_budget_breakfast")),
        "lunch": num(p.get("meal_budget_lunch")),
        "dinner": num(p.get("meal_budget_dinner")),
    }
    已设 = any(v > 0 for v in 各餐.values())
    if not 已设 and total > 0:
        各餐 = {k: round(total * 餐次比例[k], 1) for k in ("breakfast", "lunch", "dinner")}
    elif total <= 0 and 已设:
        total = round(sum(各餐.values()), 1)
    return {"total": total, "meals": 各餐, "explicit": 已设}


def _预算(user_id: int) -> float:
    """取总预算金额，取不到返回 0。"""
    # 方法：预算分配：每日餐费按早/午/晚比例（约 3:4:3）拆成本餐额度。
    return _预算详情(user_id)["total"]


def 设置预算(user_id: int, budget: float | None = 0,
             breakfast: float | None = None, lunch: float | None = None,
             dinner: float | None = None) -> dict:
    """一次保存一天总预算和早/午/晚三档餐费；只改某一餐时其余保留。"""
    old = _预算详情(user_id)
    meals = dict(old["meals"])
    for key, val in (("breakfast", breakfast), ("lunch", lunch), ("dinner", dinner)):
        if val is not None:
            meals[key] = max(0.0, min(round(num(val), 1), 999.0))

    if budget is None:
        budget = 0.0
    total = max(0.0, min(round(num(budget), 1), 999.0))
    # 只改了某一餐：总预算跟着已设各餐之和走，除非用户明确改了总预算
    if budget is None or (total <= 0 and any((breakfast, lunch, dinner))):
        total = round(sum(meals.values()), 1)
    # 只填了总预算：按早 25 / 午 40 / 晚 35 自动拆开，用户之后可以逐餐再改
    if not any((breakfast, lunch, dinner)) and total > 0:
        meals = {k: round(total * 餐次比例[k], 1) for k in ("breakfast", "lunch", "dinner")}

    fields = {
        "meal_budget": total,
        "meal_budget_breakfast": meals.get("breakfast", 0),
        "meal_budget_lunch": meals.get("lunch", 0),
        "meal_budget_dinner": meals.get("dinner", 0),
    }
    if one("SELECT user_id FROM `健康档案` WHERE user_id = :uid", {"uid": user_id}):
        execute(
            "UPDATE `健康档案` SET meal_budget = :meal_budget, "
            "meal_budget_breakfast = :meal_budget_breakfast, "
            "meal_budget_lunch = :meal_budget_lunch, "
            "meal_budget_dinner = :meal_budget_dinner WHERE user_id = :uid",
            {**fields, "uid": user_id},
        )
    else:
        execute(
            "INSERT INTO `健康档案` (user_id, meal_budget, meal_budget_breakfast, "
            "meal_budget_lunch, meal_budget_dinner) VALUES (:uid, :meal_budget, "
            ":meal_budget_breakfast, :meal_budget_lunch, :meal_budget_dinner)",
            {**fields, "uid": user_id},
        )
    return {"ok": True, "message": f"预算已保存：一天 ¥{total:.1f}",
            "budget": total, "mealBudgets": meals}


def 概况(user_id: int, meal_type: str = "lunch") -> dict:
    """某餐的预算概况：本餐预算、今日这餐已花多少、还剩多少、当前可选套餐数量，前端预算卡片直接用。"""
    detail = _预算详情(user_id)
    budget = detail["total"]
    meal_budgets = detail["meals"]
    spent_row = one(
        "SELECT COALESCE(SUM(total_price), 0) AS spent FROM `三餐记录` "
        "WHERE user_id = :uid AND meal_date = :d",
        {"uid": user_id, "d": today_str()},
    ) or {}
    spent = num(spent_row.get("spent"))
    meal_spent_row = one(
        "SELECT COALESCE(SUM(total_price), 0) AS spent FROM `三餐记录` "
        "WHERE user_id = :uid AND meal_date = :d AND meal_type = :type",
        {"uid": user_id, "d": today_str(), "type": meal_type},
    ) or {}
    meal_spent = num(meal_spent_row.get("spent"))
    remaining = max(budget - spent, 0)
    比例 = 餐次比例.get(meal_type, 0.35)
    本餐预算 = meal_budgets.get(meal_type)
    if not 本餐预算:
        本餐预算 = round(min(budget * 比例, remaining), 1) if budget > 0 else 0
    本餐剩余 = max(本餐预算 - meal_spent, 0)
    ready = budget > 0 or any(v > 0 for v in meal_budgets.values())
    return {
        "budget": round(budget, 1),
        "spent": round(spent, 1),
        "remaining": round(remaining, 1),
        "percent": min(round(spent / budget * 100), 100) if budget > 0 else 0,
        "mealType": meal_type,
        "mealTypeText": 餐次中文.get(meal_type, "午餐"),
        "mealBudget": 本餐预算,
        "mealSpent": round(meal_spent, 1),
        "mealRemaining": round(本餐剩余, 1),
        "mealPercent": min(round(meal_spent / 本餐预算 * 100), 100) if 本餐预算 > 0 else 0,
        "mealBudgets": {k: round(v, 1) for k, v in meal_budgets.items()},
        "ready": ready,
        "message": "" if ready else "还没设置餐费预算，先填一天总预算或早/午/晚单餐预算",
    }


def _菜单池(user_id: int):
    """按健康档案硬过滤后的可用菜品池，套餐搭配只在这个池子里挑，保证推荐出来的菜是能吃的。"""
    profile = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id}) or {}
    rules = 个性化推荐._健康规则(profile)
    dishes = []
    for d in rows("""SELECT id, name, category, kind, price, calories, protein, carbs, fat, fiber, sodium, tags, nutri_tags, allergens
                     FROM `菜品`"""):
        tags = parse_tags(d.get("tags")) + parse_tags(d.get("nutri_tags"))
        # 和菜单页、推荐页保持同一口径：过敏原和具体疾病（1型糖尿病/高血压肾病等）先硬过滤
        ok, _, _, 排除 = 健康限制.评估菜(d, rules["healthCtx"])
        if not ok:
            continue
        score, reasons, excluded = 个性化推荐._健康判断(d, tags, rules)
        if excluded:
            continue
        d["category"] = d.get("kind") or d.get("category") or ""
        d["_健康分"] = score
        d["_标签"] = tags
        d["_价格"] = num(d.get("price"))
        d["_份克"] = 标准份克(d["name"], d["category"])
        d["_份热量"] = 换算(num(d["calories"]), d["_份克"])
        d["_份蛋白"] = 换算(num(d["protein"]), d["_份克"])
        d["_份碳水"] = 换算(num(d["carbs"]), d["_份克"])
        d["_份脂肪"] = 换算(num(d["fat"]), d["_份克"])
        d["_份纤维"] = 换算(num(d["fiber"]), d["_份克"])
        d["_份钠"] = 换算(num(d["sodium"]), d["_份克"])
        dishes.append(d)

    def 池(*类别):
        return [d for d in dishes if d["category"] in 类别]

    return {
        "staple": 池("五谷", "面食", "粥类", "泥糊"),
        "protein": 池("肉蛋"),
        "veg": 池("蔬果"),
        "soup": 池("汤羹"),
        "rules": rules,
    }


def _挑(pool: list[dict], 打分) -> dict | None:
    """按打分函数从池子里挑当前最优且本套餐还没用过的菜，挑不到返回 None 让上层放宽条件。"""
    # 方法：预算内组菜：在额度内按价格与营养做贪心挑选，凑够主食 + 蛋白 + 蔬菜。
    最优, 最高 = None, None
    for d in pool:
        s = 打分(d)
        if 最高 is None or s > 最高:
            最优, 最高 = d, s
    return 最优


def _套餐行(style: str, 名: str, 图标: str, 说明: str, 菜: list[dict], targets: dict, 比例: float, 本餐预算: float):
    """把一组菜组装成一条套餐：总价、总热量、蛋白碳水脂肪合计、占本餐目标的比例，外加风格名和一句说明。"""
    菜 = [c for c in 菜 if c]
    合计 = {
        "price": round(sum(c["_价格"] for c in 菜), 1),
        "calories": round(sum(c["_份热量"] for c in 菜)),
        "protein": round(sum(c["_份蛋白"] for c in 菜), 1),
        "carbs": round(sum(c["_份碳水"] for c in 菜), 1),
        "fat": round(sum(c["_份脂肪"] for c in 菜), 1),
        "fiber": round(sum(c["_份纤维"] for c in 菜), 1),
        "sodium": round(sum(c["_份钠"] for c in 菜)),
    }
    蛋白目标 = round(num(targets["protein"]) * 比例)
    热量目标 = round(num(targets["calories"]) * 比例)
    return {
        "style": style, "styleName": 名, "emoji": 图标, "desc": 说明,
        "dishes": [{
            "id": c["id"], "name": c["name"], "category": c["category"],
            "price": round(c["_价格"], 1), "calories": round(num(c["calories"]), 1),
            "protein": round(num(c["protein"]), 1), "carbs": round(num(c["carbs"]), 1),
            "fat": round(num(c["fat"]), 1), "fiber": round(num(c["fiber"]), 1),
            "sodium": round(num(c["sodium"]), 1),
            "servingGrams": c["_份克"], "servingCalories": round(c["_份热量"], 1),
            "servingProtein": round(c["_份蛋白"], 1), "servingCarbs": round(c["_份碳水"], 1),
            "servingFat": round(c["_份脂肪"], 1), "servingFiber": round(c["_份纤维"], 1),
            "servingSodium": round(c["_份钠"], 1),
        } for c in 菜],
        **合计,
        "proteinTarget": 蛋白目标,
        "calorieTarget": 热量目标,
        "fitText": f"热量 {合计['calories']}/{热量目标} 千卡 · 蛋白 {合计['protein']}/{蛋白目标}g",
        "overBudget": 本餐预算 > 0 and 合计["price"] > 本餐预算 + 0.01,
    }


def 套餐(user_id: int, meal_type: str = "lunch") -> dict:
    """生成多种风格的套餐候选（如均衡、高蛋白、低脂、省钱），每种风格按不同打分偏好从池子里挑菜，返回给前端横向对比。"""
    # 方法：四类套餐生成：经济/均衡/高蛋白/清淡各一套，按营养结构筛选后组单。
    概 = 概况(user_id, meal_type)
    if not 概["ready"]:
        return {**概, "packages": [], "filters": []}

    targets = get_targets(user_id)
    比例 = 餐次比例.get(meal_type, 0.35)
    本餐预算 = 概["mealBudget"]
    池 = _菜单池(user_id)
    热量目标 = num(targets["calories"]) * 比例
    蛋白目标 = num(targets["protein"]) * 比例
    纤维目标 = num(targets["fiber"]) * 比例

    def 经济(d):
        return -d["_价格"] * 3 + d["_份蛋白"] * 0.2

    def 均衡(d):
        cat = d["category"]
        if cat in ("五谷", "面食", "粥类", "泥糊"):
            return -abs(d["_份热量"] - 热量目标 * 0.45) / max(热量目标 * 0.45, 1) * 50 + d["_份纤维"] * 2
        if cat == "肉蛋":
            return -abs(d["_份蛋白"] - 蛋白目标 * 0.55) / max(蛋白目标 * 0.55, 1) * 50 + d["_份蛋白"] * 0.2
        return d["_份纤维"] * 4 - d["_份脂肪"] * 0.5

    def 高蛋白(d):
        return d["_份蛋白"] / max(d["_价格"], 1.0) * 10 + d["_份蛋白"] * 0.3 - d["_份脂肪"] * 0.2

    def 清淡(d):
        return -d["_份脂肪"] * 1.2 - d["_份钠"] / 120 + d["_份纤维"] * 2

    套餐列表 = []
    for style, 名, 图标, 说明 in 套餐样式:
        打分 = {"economic": 经济, "balanced": 均衡, "protein": 高蛋白, "light": 清淡}[style]
        主食 = sorted(池["staple"], key=打分, reverse=True)[:6]
        荤菜 = sorted(池["protein"], key=打分, reverse=True)[:6]
        素菜 = sorted(池["veg"], key=打分, reverse=True)[:6]
        # 再补几个最便宜的，避免「本餐预算紧」时高分候选里全是贵的、凑不出预算内组合
        for 目标, 全池 in ((主食, 池["staple"]), (荤菜, 池["protein"]), (素菜, 池["veg"])):
            for d in sorted(全池, key=lambda x: x["_价格"])[:3]:
                if d not in 目标:
                    目标.append(d)

        # 早餐不推米饭：先把饭/盖饭/炒饭/便当从主食池里拿掉，优先粥、面点、包子
        早餐主食池 = 主食
        if meal_type == "breakfast":
            def 是早饭主食(d):
                name = d.get("name") or ""
                if any(w in name for w in ("饭", "盖浇", "盖饭", "便当", "炒饭")) and "粥" not in name:
                    return False
                return True
            早餐主食池 = [d for d in 主食 if 是早饭主食(d)]
            if not 早餐主食池:
                早餐主食池 = [d for d in 池["staple"] if "粥" in (d.get("name") or "")] or 主食
        主食 = 早餐主食池

        def 营养合计(组合):
            return (sum(c["_份热量"] for c in 组合), sum(c["_份蛋白"] for c in 组合),
                    sum(c["_份脂肪"] for c in 组合), sum(c["_份纤维"] for c in 组合),
                    sum(c["_份钠"] for c in 组合), sum(c["_价格"] for c in 组合))

        def 组合分(组合):
            # 方法：组合打分：蛋白质占比、荤素结构、价格贴近度加权，用于在同一类套餐里选更优的一组。
            cal, pro, fat, fiber, na, price = 营养合计(组合)
            if style == "economic":
                return cal / max(price, 0.1) * 4 - price * 3
            if style == "protein":
                return pro / max(price, 0.1) * 10 + pro * 0.5
            if style == "light":
                return -fat * 2 - na / 120 + fiber * 3
            return (-abs(cal - 热量目标) / max(热量目标, 1) * 50
                    - abs(pro - 蛋白目标) / max(蛋白目标, 1) * 50
                    + fiber * 2 - price * 0.3)

        最优, 最优分, 最便宜, 最便宜价 = None, None, None, None
        for s in 主食:
            for p in 荤菜:
                for v in 素菜:
                    组合 = [s, p, v]
                    price = sum(c["_价格"] for c in 组合)
                    if 最便宜 is None or price < 最便宜价:
                        最便宜, 最便宜价 = 组合, price
                    if 本餐预算 > 0 and price > 本餐预算 + 0.01:
                        continue
                    sc = 组合分(组合)
                    if 最优分 is None or sc > 最优分:
                        最优, 最优分 = 组合, sc
        选 = 最优 or 最便宜
        if 选 is None:
            选 = [min(池["staple"], key=lambda x: x["_价格"], default=None),
                  min(池["protein"], key=lambda x: x["_价格"], default=None),
                  min(池["veg"], key=lambda x: x["_价格"], default=None)]
        套餐列表.append(_套餐行(style, 名, 图标, 说明, 选, targets, 比例, 本餐预算))

    # 套餐之间菜品可能重复（同一个池里每类只挑一道），价格从低到高排一下更好选
    套餐列表.sort(key=lambda x: x["price"])
    return {**概, "packages": 套餐列表,
            "filters": 池["rules"]["filters"],
            "note": "套餐按你设置的这一餐预算和目标配比挑菜；没有单独设置时会按早 25% / 午 40% / 晚 35% 从总预算拆。"
                    "超出本餐预算的会标出来，也不会让你下单超过今日剩余预算。"}


def 应用套餐(user_id: int, meal_type: str, style: str) -> dict:
    """用户选中某个风格后，把那一套菜按当前克重写入 三餐记录 和 餐次明细，并返回更新后的预算概况。"""
    结果 = 套餐(user_id, meal_type)
    if not 结果.get("ready"):
        return {"ok": False, "message": 结果.get("message") or "先设置每日餐费预算"}
    选中 = next((p for p in 结果["packages"] if p["style"] == style), None)
    if not 选中:
        return {"ok": False, "message": "这个套餐不存在，刷新后重试"}
    本餐剩余 = 结果.get("mealRemaining", 结果["remaining"])
    if 选中["price"] > 结果["remaining"] + 0.01 or 选中["price"] > 本餐剩余 + 0.01:
        return {"ok": False, "message": f"这个套餐 {选中['price']:.1f} 元，超过{结果['mealTypeText']}剩余 ¥{本餐剩余:.1f} 或今日剩余 ¥{结果['remaining']:.1f}，换一个便宜点的吧"}

    菜 = 选中["dishes"]
    totals = {
        "cal": sum(num(c.get("servingCalories")) for c in 菜),
        "pro": sum(num(c.get("servingProtein")) for c in 菜),
        "carb": sum(num(c.get("servingCarbs")) for c in 菜),
        "fat": sum(num(c.get("servingFat")) for c in 菜),
        "fiber": sum(num(c.get("servingFiber")) for c in 菜),
        "na": sum(num(c.get("servingSodium")) for c in 菜),
    }
    try:
        def 写(conn):
            rid = conn.execute(text("""
                INSERT INTO `三餐记录`
                (user_id, meal_type, meal_date, total_calories, total_protein, total_carbs, total_fat,
                 total_fiber, total_sodium, total_price, note)
                VALUES (:uid, :type, :d, :cal, :pro, :carb, :fat, :fiber, :na, :price, :note)
            """), {
                "uid": user_id, "type": meal_type, "d": today_str(),
                "cal": round(totals["cal"]), "pro": round(totals["pro"], 1),
                "carb": round(totals["carb"], 1), "fat": round(totals["fat"], 1),
                "fiber": round(totals["fiber"], 1), "na": round(totals["na"], 1),
                "price": 选中["price"], "note": f"预算套餐·{选中['styleName']}",
            }).lastrowid
            for c in 菜:
                conn.execute(text("""
                    INSERT INTO `餐次明细`
                    (meal_record_id, dish_name, portion, calories, protein, carbs, fat, fiber,
                     vitamin_a, vitamin_c, calcium, iron, sodium)
                    VALUES (:rid, :name, 1, :cal, :pro, :carb, :fat, :fiber, 0, 0, 0, 0, :na)
                """), {
                    "rid": rid, "name": c["name"],
                    "cal": round(num(c.get("servingCalories"))),
                    "pro": round(num(c.get("servingProtein")), 1),
                    "carb": round(num(c.get("servingCarbs")), 1),
                    "fat": round(num(c.get("servingFat")), 1),
                    "fiber": round(num(c.get("servingFiber")), 1),
                    "na": round(num(c.get("servingSodium")), 1),
                })
            return rid

        with transaction() as conn:
            rid = 写(conn)
    except Exception as exc:
        return {"ok": False, "message": f"记入失败：{exc}"}

    return {"ok": True, "message": f"已记入{结果['mealTypeText']}：{选中['styleName']} ¥{选中['price']:.1f}",
            "recordId": rid, "package": 选中, "summary": 概况(user_id, meal_type)}

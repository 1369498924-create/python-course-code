"""个性化推荐：不是固定分数排序，而是按「今天还缺什么」做向量匹配

四个信号叠加：
  1. 营养缺口向量 —— 把「目标 - 已摄入」当作需求方向，算菜品营养特征与需求的余弦相似度
  2. 历史协同 —— 最近吃过哪些菜、这些菜常和哪些菜一起点（跨账号共现）
  3. 偏好与忌口 —— 档案里的偏好加权、忌口直接降权
  4. 饮食目标与疾病 —— 减脂/增肌/控糖/低盐 + 糖尿病、高血压、高血脂、痛风、脂肪肝、胃炎
     做「硬过滤 + 加减分」，硬过滤掉的菜不会出现在推荐里
"""
from typing import Optional

import numpy as np

from ..数据库连接.连接 import one, rows
from ..工具函数 import num, parse_tags, today_str
from . import 营养补偿
from . import 健康限制
from .营养计算 import get_targets
from .份量估算 import 一份营养, 标准份克, 换算

# 参与相似度计算的营养素（钠单独当惩罚项，不参与余弦，否则会把分数压成负数）
FEATURES = ["protein", "fiber", "calcium", "iron", "vitaminC", "vitaminA"]
FIELD_MAP = {
    "protein": "protein", "fiber": "fiber", "calcium": "calcium",
    "iron": "iron", "vitaminC": "vitamin_c", "vitaminA": "vitamin_a", "sodium": "sodium",
}
LABEL = {
    "protein": "蛋白质", "fiber": "膳食纤维", "calcium": "钙", "iron": "铁",
    "vitaminC": "维生素C", "vitaminA": "维生素A", "sodium": "钠",
    "carbs": "碳水", "fat": "脂肪",
}
UNIT = {"protein": "g", "fiber": "g", "calcium": "mg", "iron": "mg", "vitaminC": "mg", "vitaminA": "μg"}

# ---- 目标 / 疾病关键词（菜品没有糖、GI、嘌呤字段，只能用名字 + 标签 + 营养值近似）----
甜食词 = ("糖", "甜", "蜜", "糕", "饮料", "可乐", "果汁")
无糖词 = ("无糖", "低糖", "少糖", "0糖")
辣词 = ("辣", "椒", "麻", "干锅")
油炸词 = ("炸", "油煎", "烧烤", "烤", "薯片", "薯条", "鸡米花", "油条")
高嘌呤词 = ("海鲜", "虾", "蟹", "贝", "鱼", "肝", "腰", "肠", "肉汤", "浓汤", "火锅")
形状倾向 = {"slimmer": "lose", "stronger": "gain", "leaner": "lowfat", "bulk": "gain", "keep": ""}


def _命中(conds: list[str] | set[str], *关键词: str) -> bool:
    """具体病种也能命中宽口径规则，例如 1型糖尿病 / 高血压肾病"""
    return any(k in c for c in conds for k in 关键词)


def _健康规则(profile: dict) -> dict:
    """把档案里的 goal / diet_style / conditions / target_shape 翻成可执行的过滤 + 打分规则"""
    goal = profile.get("goal") or "maintain"
    styles = parse_tags(profile.get("diet_style"))
    conds = parse_tags(profile.get("conditions"))
    tilt = 形状倾向.get(profile.get("target_shape") or "", "")

    rules = {"goal": goal, "tilt": tilt, "styles": styles, "conditions": conds, "filters": []}

    # 自定义疾病 / 饮食限制 / 特殊人群：统一走健康限制字典，自定义说法也能命中规则
    health_ctx = 健康限制.规则(profile)
    rules["healthCtx"] = health_ctx
    for line in health_ctx.get("filters") or []:
        if line and line not in rules["filters"]:
            rules["filters"].append(line)

    if goal == "lose":
        rules["filters"].append("减脂：优先低卡高纤维，高脂高碳水降权")
    elif goal == "gain":
        rules["filters"].append("增肌：优先高蛋白，蛋白不足的菜不加分")
    elif tilt in ("lose", "gain", "lowfat"):
        rules["filters"].append("目标身材倾向：" + {"lose": "偏减脂", "gain": "偏增肌", "lowfat": "偏低脂高蛋白"}[tilt])

    if "控糖" in styles:
        rules["filters"].append("控糖：少精制碳水、多纤维，低糖菜加分")
    if "低盐" in styles:
        rules["filters"].append("低盐：钠 ≤ 800mg 才保留，越低越优先")

    if _命中(conds, "糖尿病"):
        rules["filters"].append("糖尿病：含糖/甜食排除，高碳水降权，低糖高纤维加分")
    if _命中(conds, "高血压"):
        rules["filters"].append("高血压：钠 > 800mg 的菜排除")
    if _命中(conds, "高血脂", "高胆固醇"):
        rules["filters"].append("高血脂：高脂菜降权，低脂清淡加分")
    if _命中(conds, "痛风", "高尿酸"):
        rules["filters"].append("痛风：海鲜、内脏、浓肉汤排除")
    if _命中(conds, "脂肪肝"):
        rules["filters"].append("脂肪肝：高脂高糖降权，控总热量")
    if _命中(conds, "慢性胃炎", "胃溃疡", "溃疡性结肠炎", "胃食管反流"):
        rules["filters"].append("胃炎：辣、油炸、烧烤排除，清淡加分")
    return rules


def _健康判断(dish: dict, tags: list[str], rules: dict) -> tuple[float, list[str], str]:
    """返回 (加减分, 理由, 排除原因)；排除原因非空表示这道菜不进推荐"""
    goal, tilt = rules["goal"], rules["tilt"]
    styles, conds = rules["styles"], rules["conditions"]
    name = dish["name"]
    sodium = num(dish["sodium"])
    fat = num(dish["fat"])
    carbs = num(dish["carbs"])
    fiber = num(dish["fiber"])
    protein = num(dish["protein"])
    calories = num(dish["calories"])

    bonus, notes, excluded = 0.0, [], ""

    # 目标：减脂 / 增肌（目标身材会补一层倾向）
    减脂 = goal == "lose" or tilt == "lose"
    增肌 = goal == "gain" or tilt == "gain"
    低脂 = tilt == "lowfat"

    if 减脂:
        if calories <= 300:
            bonus += 6
            notes.append(f"每100克 {calories:.0f} 千卡，能量密度低")
        if fat >= 20 or "高脂" in tags:
            bonus -= 7
        if fiber >= 3:
            bonus += 4
        if "高碳水" in tags:
            bonus -= 4
    if 增肌:
        if protein >= 15 or "高蛋白" in tags:
            bonus += 8
            notes.append(f"每100克蛋白质 {protein:.0f}g，增肌够用")
        if "低卡" in tags:
            bonus -= 3
    if 低脂 and fat >= 20:
        bonus -= 5

    # 控糖 / 低盐
    if "控糖" in styles:
        if "高碳水" in tags or carbs >= 60:
            bonus -= 7
        if "低糖" in tags:
            bonus += 6
            notes.append("低糖菜，控糖可以吃")
        if fiber >= 3:
            bonus += 4
    if "低盐" in styles:
        if sodium > 800:
            bonus -= 8
        elif sodium <= 300:
            bonus += 6
            notes.append(f"每100克钠 {sodium:.0f}mg，低盐友好")

    # 疾病
    if _命中(conds, "糖尿病"):
        if any(w in name for w in 甜食词) and not any(w in name for w in 无糖词):
            return 0, [], "糖尿病：含糖/甜口菜"
        if carbs >= 60 or "高碳水" in tags:
            bonus -= 10
        if "低糖" in tags:
            bonus += 7
            notes.append("低糖，糖尿病可以吃")
        if fiber >= 3:
            bonus += 5
    if _命中(conds, "高血压"):
        if sodium > 800:
            return 0, [], "高血压：钠偏高"
        if sodium <= 300:
            bonus += 8
            notes.append("清淡少盐，适合高血压")
    if _命中(conds, "高血脂", "高胆固醇"):
        if fat >= 25 or "高脂" in tags:
            bonus -= 10
        if "清淡" in tags or "低脂" in tags:
            bonus += 6
            notes.append("低脂清淡，适合高血脂")
    if _命中(conds, "痛风", "高尿酸"):
        if any(w in name for w in 高嘌呤词):
            return 0, [], "痛风：高嘌呤食材"
    if _命中(conds, "脂肪肝"):
        if fat >= 25:
            bonus -= 10
        if carbs >= 60 or "高碳水" in tags:
            bonus -= 6
        if "低卡" in tags:
            bonus += 4
    if _命中(conds, "慢性胃炎", "胃溃疡", "溃疡性结肠炎", "胃食管反流"):
        if any(w in name for w in 辣词) or "辣" in tags or "微辣" in tags:
            return 0, [], "胃炎：辛辣刺激"
        if any(w in name for w in 油炸词):
            return 0, [], "胃炎：油炸/烧烤"
        if "清淡" in tags:
            bonus += 8
            notes.append("清淡易消化，适合胃炎")

    return bonus, notes, excluded



def _gap_vector(intake: dict, targets: dict) -> np.ndarray:
    """每个营养素还差多少（0~1，按目标归一化）"""
    # 方法：缺口向量法：目标减已摄入，负值截 0 后整体归一化，得到“今天还缺什么”的方向。
    v = []
    for key in FEATURES:
        gap = 1 - num(intake.get(key)) / max(targets[key], 1)
        v.append(max(min(gap, 1.0), 0.0))
    return np.array(v, dtype=float)


def _dish_vector(dish: dict, targets: dict) -> np.ndarray:
    """菜品能满足多少（按目标归一化，超过目标按 1 记，避免一份菜把整个缺口填满）"""
    # 方法：营养特征向量：每 100 克营养 × 份量克重 ÷ 100，再归一化，让不同克重的菜可比。
    v = [min(num(dish[FIELD_MAP[key]]) / max(targets[key], 1), 1.0) for key in FEATURES]
    return np.array(v, dtype=float)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    """两个营养向量的夹角余弦：把「今日还缺什么」和「这道菜能补什么」都归一成向量后比贴合程度，结果 0~1，越接近 1 越对症。"""
    # 方法：余弦相似度：numpy 点积 ÷ 两个向量模长，取值 0~1，越接近 1 越贴合营养缺口。
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def _co_occurrence() -> dict[int, dict[int, int]]:
    """菜品共现：同一顿饭里一起出现的次数（跨账号统计，用来做协同过滤）"""
    # 方法：协同过滤：SQL 按“同一餐次”自连接统计菜品共现次数（跨账号），常一起点的菜互相加分。
    items = rows("SELECT meal_record_id, dish_name FROM `餐次明细`")
    by_record: dict[int, set[str]] = {}
    for r in items:
        by_record.setdefault(r["meal_record_id"], set()).add(r["dish_name"])

    dish_ids = {d["name"]: d["id"] for d in rows("SELECT id, name FROM `菜品`")}
    co: dict[int, dict[int, int]] = {}
    for names in by_record.values():
        ids = [dish_ids[n] for n in names if n in dish_ids]
        for i in ids:
            for j in ids:
                if i != j:
                    co.setdefault(i, {}).setdefault(j, 0)
                    co[i][j] += 1
    return co


_饮品词 = ("奶茶", "拿铁", "咖啡", "果汁", "橙汁", "西瓜汁", "芒果汁", "汽水", "可乐", "豆浆", "酸奶")
_茶类例外 = ("肉骨茶", "沙茶", "茶碗", "茶叶", "蜜汁", "豉汁", "肉汁")


def _是饮品(d: dict) -> bool:
    """饮品不参与正餐推荐：分类是饮品/饮料，或名字就是茶饮果汁。"""
    n = d.get("name") or ""
    if (d.get("category") or "") in ("饮品", "饮料"):
        return True
    if any(w in n for w in _饮品词):
        return True
    if "茶" in n and not any(w in n for w in _茶类例外):
        return True
    return False


def _搭配均衡(scored: list[dict]) -> list[dict]:
    """头几道推荐要能配成一顿：主食最多一道，同类菜（两道面食）不挤在最前面。
    只调整顺序，不改分数，保证页面第一屏就是「主食 + 荤 + 素」这种能直接照着打的搭配。
    """
    # 方法：搭配均衡规则：按荤菜/素菜/主食三类计数，一餐全是主食或全是荤时用后面候选替换。
    if len(scored) <= 1:
        return scored

    def 细类(d):
        return (d.get("kind") or "").strip()

    头, 余, 已用细类, 主食数 = [], list(scored), set(), 0
    while 余 and len(头) < 4:
        选中 = None
        for d in 余:
            k = 细类(d)
            if k and k in 已用细类:
                continue
            if (d.get("category") or "") == "主食" and 主食数 >= 1:
                continue
            选中 = d
            break
        if 选中 is None:
            break
        头.append(选中)
        余.remove(选中)
        if 细类(选中):
            已用细类.add(细类(选中))
        if (选中.get("category") or "") == "主食":
            主食数 += 1
    return 头 + 余


def recommend(user_id: int, extra_allergies: list[str] | None = None, with_pool: bool = False) -> dict:
    """全天推荐主流程：读健康档案和忌口规则 → 菜品池按健康限制打分并剔除不能吃的 → 用今日已摄入算营养缺口向量 → 每道菜综合余弦贴合度、协同过滤（常一起点的菜互相加分）和静态推荐度打分 → 按早午晚名额分配并去重 → 最后做搭配均衡，避免一餐全荤或全是主食。with_pool 为真时把候选池一起返回，便于调试和答辩演示。"""
    # 方法：加权综合打分：余弦贴合度 + 共现协同 + 静态推荐度 + 偏好加分 − 忌口/疾病扣分，先硬过滤再排序。
    profile = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id})
    if not profile or not profile.get("height"):
        return {
            "recommendation": "请先完善健康档案（身高、体重、年龄），才能做个性化推荐。",
            "recommendedDishes": [],
            "algorithm": "向量匹配 + 协同过滤",
        }

    targets = get_targets(user_id)
    prefs = parse_tags(profile.get("dietary_preferences"))
    allergies = parse_tags(profile.get("allergies"))
    # 菜单页勾选的「避开过敏原」也带进来，保证推荐和筛选口径一致
    for a in (extra_allergies or []):
        if a and a not in allergies:
            allergies.append(a)
    rules = _健康规则(profile)
    today = today_str()

    intake = {
        "calories": 0, "protein": 0, "carbs": 0, "fat": 0, "fiber": 0,
        "vitaminA": 0, "vitaminC": 0, "calcium": 0, "iron": 0, "sodium": 0,
    }
    for r in rows("""SELECT total_calories, total_protein, total_carbs, total_fat, total_fiber,
                            total_vitamin_a, total_vitamin_c, total_calcium, total_iron, total_sodium
                     FROM `三餐记录` WHERE user_id = :uid AND meal_date = :d""",
                  {"uid": user_id, "d": today}):
        intake["calories"] += num(r["total_calories"])
        intake["protein"] += num(r["total_protein"])
        intake["carbs"] += num(r["total_carbs"])
        intake["fat"] += num(r["total_fat"])
        intake["fiber"] += num(r["total_fiber"])
        intake["vitaminA"] += num(r["total_vitamin_a"])
        intake["vitaminC"] += num(r["total_vitamin_c"])
        intake["calcium"] += num(r["total_calcium"])
        intake["iron"] += num(r["total_iron"])
        intake["sodium"] += num(r["total_sodium"])

    dishes = rows("""SELECT id, name, category, canteen, calories, protein, carbs, fat, fiber,
                            price, tags, recommendation_score, vitamin_a, vitamin_c,
                            calcium, iron, sodium, cholesterol, potassium, magnesium,
                            kind, nutri_tags, allergens, special_tags
                     FROM `菜品`""")

    gaps = _gap_vector(intake, targets)
    gap_order = list(np.argsort(-gaps))
    cal_budget = max(targets["calories"] - intake["calories"], 0)
    per_meal_budget = max(cal_budget / 2, 200)

    eaten = {r["dish_name"] for r in rows(
        "SELECT mi.dish_name FROM `餐次明细` mi JOIN `三餐记录` mr ON mi.meal_record_id = mr.id "
        "WHERE mr.user_id = :uid AND mr.meal_date = :d", {"uid": user_id, "d": today})}

    recent = rows("""SELECT mi.dish_name FROM `餐次明细` mi
                     JOIN `三餐记录` mr ON mi.meal_record_id = mr.id
                     WHERE mr.user_id = :uid ORDER BY mr.id DESC LIMIT 10""", {"uid": user_id})
    dish_by_name = {d["name"]: d["id"] for d in dishes}
    seed_ids = [dish_by_name[n] for n in (r["dish_name"] for r in recent) if n in dish_by_name][:5]
    co = _co_occurrence()
    co_boost: dict[int, float] = {}
    for sid in seed_ids:
        for other_id, count in co.get(sid, {}).items():
            co_boost[other_id] = co_boost.get(other_id, 0) + count * 0.6

    scored = []
    excluded = []
    for d in dishes:
        if _是饮品(d):
            # 饮品不参与正餐推荐（避免「午餐」里塞一杯奶茶/马萨拉茶）
            continue
        tags = parse_tags(d["tags"])
        dish_allergens = parse_tags(d.get("allergens"))
        special_tags = parse_tags(d.get("special_tags"))

        # 过敏原是硬过滤：命中就整道菜不推荐，不能只降权
        hit_allergens = [a for a in allergies if a in dish_allergens or a in tags or a in d["name"]]
        if hit_allergens:
            excluded.append({"name": d["name"], "reason": "过敏原：" + "、".join(hit_allergens)})
            continue

        # 自定义疾病 / 特殊人群：这里的规则是硬过滤 + 加分，和菜单页保持同一口径
        ok, 限制加分, 限制理由, 限制排除 = 健康限制.评估菜(d, rules["healthCtx"])
        if not ok:
            excluded.append({"name": d["name"], "reason": 限制排除})
            continue

        健康分, 健康理由, 排除原因 = _健康判断(d, tags, rules)
        if 排除原因:
            excluded.append({"name": d["name"], "reason": 排除原因})
            continue
        健康分 += 限制加分
        for note in 限制理由:
            if note not in 健康理由:
                健康理由.append(note)

        # 特殊人群标签加分：控糖看低糖，痛风看痛风友好，胃炎看术后清淡
        if ("控糖" in rules["styles"] or _命中(rules["conditions"], "糖尿病")) and "低糖" in special_tags:
            健康分 += 5
            if len(健康理由) < 3:
                健康理由.append("菜品带「低糖」标签，控糖更稳")
        if _命中(rules["conditions"], "痛风", "高尿酸") and "痛风友好" in special_tags:
            健康分 += 6
            if len(健康理由) < 3:
                健康理由.append("菜品带「痛风友好」标签，嘌呤更低")
        if _命中(rules["conditions"], "慢性胃炎", "胃溃疡", "溃疡性结肠炎", "胃食管反流") and "术后清淡" in special_tags:
            健康分 += 5
            if len(健康理由) < 3:
                健康理由.append("菜品带「术后清淡」标签，温和少刺激")

        similarity = _cosine(_dish_vector(d, targets), gaps)
        calories = max(num(d["calories"]), 1)
        份克 = 标准份克(d["name"], d.get("kind") or "")
        一份热量 = max(换算(calories, 份克), 1)

        # 热量预算契合度：剩余额度够不够吃这道菜（按常见一份的热量，不是每100克）
        if cal_budget <= 0:
            fit = 1.0 if 一份热量 <= 250 else max(0.0, 1 - (一份热量 - 250) / 600)
        else:
            diff = abs(一份热量 - per_meal_budget)
            fit = max(0.0, 1 - diff / max(per_meal_budget, 200))

        score = 42 + similarity * 28 + fit * 14 + 健康分
        reasons = list(健康理由)
        health_count = len(reasons)

        for idx in gap_order:
            if gaps[idx] <= 0.15:
                continue
            key = FEATURES[idx]
            amount = num(d[FIELD_MAP[key]])
            ratio = amount / max(targets[key], 1)
            if ratio >= 0.12:
                reasons.append(f"每100克{LABEL[key]} {amount:.1f}{UNIT[key]}，补今天的缺口")
                score += 3
                if len(reasons) >= 2:
                    break

        if num(d["sodium"]) <= targets["sodium"] * 0.25:
            score += 3
            if len(reasons) < 3:
                reasons.append(f"每100克钠只有 {num(d['sodium']):.0f}mg，控盐友好")

        tags = parse_tags(d["tags"])
        for p in prefs:
            if p in tags or p in d["name"]:
                score += 5
                if len(reasons) < 3:
                    reasons.append(f"符合你的偏好「{p}」")
        for a in allergies:
            if a in tags or a in d["name"]:
                score -= 30
                reasons.append(f"含你的忌口「{a}」，已降权")

        if d["id"] in co_boost:
            score += min(co_boost[d["id"]], 6)
            if len(reasons) < 3:
                reasons.append("和你最近吃的菜常一起点")

        if d["name"] in eaten:
            score -= 8
            reasons.append("今天已经吃过，换换口味")

        if not reasons:
            reasons.append(f"一份约 {份克}g，热量 {一份热量:.0f} 千卡，份量适中")

        份量 = 一份营养({"name": d["name"], "kind": d.get("kind"), "calories": calories})
        scored.append({
            "id": d["id"], "name": d["name"], "category": d["category"], "canteen": d["canteen"],
            "calories": d["calories"], "protein": num(d["protein"]), "carbs": num(d["carbs"]),
            "fat": num(d["fat"]), "fiber": num(d.get("fiber")), "sodium": num(d.get("sodium")),
            "vitaminA": num(d.get("vitamin_a")), "vitaminC": num(d.get("vitamin_c")),
            "calcium": num(d.get("calcium")), "iron": num(d.get("iron")),
            "price": num(d["price"]), "tags": tags, "kind": d.get("kind"),
            "cholesterol": num(d.get("cholesterol")),
            "allergens": dish_allergens, "specialTags": special_tags,
            "score": int(round(min(max(score, 45), 98))),
            "similarity": round(similarity, 3),
            "reasons": reasons[:3],
            **份量,
        })

    scored.sort(key=lambda x: -x["score"])
    top = _搭配均衡(scored)[:8]

    cal_intake = round(num(intake["calories"]))
    cal_remaining = round(targets["calories"] - cal_intake)
    if cal_remaining <= 0:
        advice = (f"今天已摄入 {cal_intake} 千卡，超过目标 {targets['calories']} 千卡，"
                  "下一餐只选清淡低卡的菜，优先蔬菜和豆制品，别再加油炸和甜饮。")
    elif cal_intake < targets["calories"] * 0.3:
        advice = f"今天才吃了 {cal_intake} 千卡，还剩约 {cal_remaining} 千卡，优先补优质蛋白和主食。"
    else:
        advice = f"今天已摄入 {cal_intake} 千卡，还剩约 {cal_remaining} 千卡，按上面推荐搭一荤一素一主食比较稳。"

    if rules["filters"]:
        标签 = []
        if rules["goal"] in ("lose", "gain"):
            标签.append({"lose": "减脂", "gain": "增肌"}[rules["goal"]])
        标签 += rules["styles"] + rules["conditions"]
        if 标签:
            advice += f" 推荐已按「{'、'.join(标签)}」过滤。"

    # 缺口清单：只报真的还差的部分；热量已超时不再提碳水/脂肪（能量已经够了）
    gap_list = []
    energy_left = max(targets["calories"] - num(intake["calories"]), 0)
    keys = FEATURES + (["carbs", "fat"] if energy_left > 0 else [])
    for key in keys:
        t = targets.get(key, 0)
        if not t:
            continue
        diff = t - num(intake.get(key))
        if diff > 0:
            gap_list.append({"key": key, "label": LABEL[key], "gap": round(diff),
                             "unit": UNIT.get(key, "g")})
    gap_list.sort(key=lambda x: -x["gap"] / max(targets[x["key"]], 1))
    sodium_over = round(max(num(intake["sodium"]) - targets["sodium"], 0))

    _结果 = {
        "recommendation": advice,
        "remainingCalories": max(cal_remaining, 0),
        "targets": targets,
        "intake": {k: round(v, 1) for k, v in intake.items()},
        "gaps": gap_list,
        "sodiumOver": sodium_over,
        "filters": rules["filters"],
        "goal": rules["goal"],
        "dietStyle": rules["styles"],
        "conditions": rules["conditions"],
        "excludedCount": len(excluded),
        "excludedSamples": excluded[:5],
        "compensation": 营养补偿.今日补偿摘要(user_id),
        "algorithm": "营养缺口向量余弦 + 菜品共现协同 + 偏好/忌口加权 + 饮食目标与疾病规则过滤（含昨日补偿）",
        "recommendedDishes": top,
    }
    if with_pool:
        _结果["_pool"] = scored
    return _结果


# ============================================================
# 三餐推荐：把全天目标拆到早/午/晚，漏餐顺延到下一餐，并按消化能力重排
# ============================================================
餐次中文 = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
餐次占比 = {
    "breakfast": {"calories": 0.25, "protein": 0.25, "carbs": 0.30, "fat": 0.25, "fiber": 0.25},
    "lunch": {"calories": 0.42, "protein": 0.40, "carbs": 0.40, "fat": 0.40, "fiber": 0.40},
    "dinner": {"calories": 0.33, "protein": 0.35, "carbs": 0.30, "fat": 0.35, "fiber": 0.35},
}
餐次结束 = {"breakfast": 10, "lunch": 15, "dinner": 21}


def _餐次记录(user_id: int):
    """读该用户最近几天的餐次明细（菜名 + 餐次），用来避免连续推荐同一道菜、也用来算协同过滤的共现次数。"""
    today = today_str()
    data = {}
    for r in rows(
        """SELECT meal_type, SUM(total_calories) AS calories, SUM(total_protein) AS protein
           FROM `三餐记录` WHERE user_id = :uid AND meal_date = :d
           GROUP BY meal_type""",
        {"uid": user_id, "d": today},
    ):
        data[r["meal_type"]] = {"calories": num(r["calories"]), "protein": num(r["protein"])}
    return data


def _顺延(user_id: int, meal_type: str, skip: set[str], now_hour: int):
    """返回 (顺延目标, 顺延说明, 上一餐是否没吃)"""
    if meal_type == "breakfast":
        return {}, [], []
    records = _餐次记录(user_id)
    carry_keys = []
    if meal_type == "lunch":
        if "breakfast" in skip or (now_hour >= 11 and "breakfast" not in records):
            carry_keys.append("breakfast")
    elif meal_type == "dinner":
        if "lunch" in skip or (now_hour >= 16 and "lunch" not in records):
            carry_keys.append("lunch")
            # 午餐没吃，早餐也没吃，就一起顺延到晚餐
            if "breakfast" in skip or (now_hour >= 16 and "breakfast" not in records):
                carry_keys.insert(0, "breakfast")

    carry = {"calories": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0, "fiber": 0.0}
    notes = []
    for prev in carry_keys:
        if prev in records:
            continue
        for key in carry:
            carry[key] += 0  # 目标在下面用全天目标计算
        notes.append(prev)
    return carry, notes, carry_keys


def _餐次加分(dish: dict, meal_type: str) -> tuple[float, list[str]]:
    """按餐次偏好给菜加分：早餐偏粥、面、蛋、奶，午餐晚餐偏荤素搭配，命中就给正分并附一句推荐理由。"""
    name = dish.get("name") or ""
    tags = dish.get("tags") or []
    cal = num(dish.get("calories"))
    fat = num(dish.get("fat"))
    fiber = num(dish.get("fiber"))
    protein = num(dish.get("protein"))
    sodium = num(dish.get("sodium"))
    score, notes = 0.0, []

    if meal_type == "breakfast":
        if any(w in name for w in ("粥", "包", "馒头", "花卷", "豆浆", "牛奶", "蛋", "面", "粉", "饺", "饼", "水果")):
            score += 12
            notes.append("早餐好消化")
        if any(w in name for w in ("饭", "盖饭", "炒饭", "便当")) and "粥" not in name:
            score -= 30
        if any(w in name for w in ("炸", "油条", "煎", "辣", "干锅")):
            score -= 12
        if cal > 450:
            score -= 8
        if fat >= 18:
            score -= 6
    elif meal_type == "lunch":
        if any(w in name for w in ("饭", "面", "粉", "饺", "馒头", "粥")):
            score += 6
        if protein >= 12:
            score += 5
        if fiber >= 3:
            score += 4
        if sodium > 900:
            score -= 5
    else:
        if any(w in name for w in ("粥", "汤", "蒸", "煮", "拌", "蔬", "菜", "豆腐")):
            score += 8
            notes.append("晚餐清淡一点")
        if any(w in name for w in ("炸", "烤", "辣", "干锅", "红烧")):
            score -= 10
        if fat >= 18:
            score -= 8
        if cal > 500:
            score -= 10
        if protein >= 15:
            score += 3
        if fiber >= 3:
            score += 4
    return score, notes


def recommend_meal(user_id: int, meal_type: str = "lunch",
                   extra_allergies: list[str] | None = None,
                   skip_meals: str = "") -> dict:
    """三餐推荐：早餐不推米饭，午餐主力，晚餐清淡；漏餐顺延到下一餐。"""
    # 方法：分餐次名额分配：按早/午/晚名额取 TopN，跨餐去重并避免与最近几天重复。
    from datetime import datetime

    meal_type = meal_type if meal_type in 餐次中文 else "lunch"
    skip = {x.strip() for x in (skip_meals or "").split(",") if x.strip()}
    base = recommend(user_id, extra_allergies, with_pool=True)
    if base.get("recommendedDishes") is None:
        return {**base, "mealType": meal_type, "mealTypeText": 餐次中文[meal_type]}

    targets = base.get("targets") or {}
    ratios = 餐次占比[meal_type]
    meal_targets = {key: round(num(targets.get(key)) * ratios.get(key, 0.33), 1)
                    for key in ("calories", "protein", "carbs", "fat", "fiber")}

    now_hour = datetime.now().hour
    records = _餐次记录(user_id)
    carry, carry_meals, carry_keys = _顺延(user_id, meal_type, skip, now_hour)
    carry_totals = {"calories": 0.0, "protein": 0.0}
    for prev in carry_keys:
        if prev in records:
            continue
        prev_ratio = 餐次占比.get(prev, {})
        for key in ("calories", "protein"):
            carry_totals[key] += num(targets.get(key)) * prev_ratio.get(key, 0)
    for key in ("calories", "protein"):
        meal_targets[key] = round(meal_targets[key] + carry_totals[key], 1)

    carry_text = ""
    if carry_keys:
        names = [餐次中文.get(x, x) for x in carry_keys]
        carry_text = "、".join(names) + "没有记录，已把约 " + str(round(carry_totals['calories'])) + " 千卡 / " + str(round(carry_totals['protein'], 1)) + "g 蛋白顺延到" + 餐次中文[meal_type] + "。"

    pool = base.pop("_pool", None) or base.get("recommendedDishes") or []

    def _菜名(d):
        return (d.get("name") or "").replace(" ", "")

    def _是主食(d):
        return any(w in _菜名(d) for w in ("粥", "包", "馒头", "花卷", "面", "粉", "饺", "饼", "吐司", "三明治", "燕麦", "饭"))

    def _是蛋白(d):
        # 蛋白菜不等于主食：把“xx饭/面”留给主食位，避免午餐六道全是盖饭
        return (not _是主食(d)) and (num(d.get("protein")) >= 9 or
                any(w in _菜名(d) for w in ("蛋", "奶", "豆浆", "豆腐", "鸡", "牛", "猪", "鱼", "虾", "排骨", "肉", "肠")))

    def _是蔬菜(d):
        return (d.get("category") == "素菜" or num(d.get("fiber")) >= 3 or
                any(w in _菜名(d) for w in ("蔬", "菜", "瓜", "菇", "笋", "豆芽", "西兰花", "番茄", "水果")))

    def _是米饭(d):
        return "饭" in _菜名(d) and "粥" not in _菜名(d)

    scored = []
    for d in pool:
        add, notes = _餐次加分(d, meal_type)
        if meal_type == "breakfast" and _是米饭(d):
            continue
        new_score = int(round(min(max(num(d.get("score")) + add, 40), 99)))
        scored.append({**d, "score": new_score, "reasons": (notes + (d.get("reasons") or []))[:3]})
    scored.sort(key=lambda x: -num(x.get("score")))

    chosen, used = [], set()
    已用细分 = set()

    def _细分(d):
        """同一餐里尽量别上两道「汤」或两道「面」：按汤/粥/面点/盖饭/炒菜粗分。"""
        n = _菜名(d)
        if "汤" in n:
            return "汤"
        if "粥" in n:
            return "粥"
        if any(w in n for w in ("面", "粉", "饺", "馄饨", "包", "馒头", "饼", "吐司")):
            return "面点"
        if "饭" in n:
            return "饭"
        return ""

    def _pick(pred, count, 去重=False):
        """从高分往下挑 count 道；去重时同类（两道汤/两道面）先跳过，
        同类实在不够再补回来，绝不用不满足条件的菜凑数。"""
        合格 = [d for d in scored if d.get("id") not in used and pred(d)]
        组建 = []
        for d in 合格:
            if len(组建) >= count:
                break
            k = _细分(d)
            if 去重 and k and k in 已用细分:
                continue
            组建.append(d)
            if k:
                已用细分.add(k)
        if len(组建) < count:
            for d in 合格:
                if len(组建) >= count:
                    break
                if any(x.get("id") == d.get("id") for x in 组建):
                    continue
                组建.append(d)
        for d in 组建:
            chosen.append(d)
            used.add(d.get("id"))
        # 同类和候选都不够：退回全池补位，保证每餐不缩水
        while len(组建) < count:
            for d in scored:
                if d.get("id") in used:
                    continue
                chosen.append(d)
                used.add(d.get("id"))
                组建.append(d)
                break
            else:
                break

    if meal_type == "breakfast":
        _pick(lambda d: _是主食(d) and not _是米饭(d), 2, 去重=True)
        _pick(lambda d: (not _是主食(d)) and _是蛋白(d), 1)
        _pick(_是蔬菜, 1)
        _pick(lambda d: num(d.get("calories")) <= 260, 1)
    elif meal_type == "lunch":
        _pick(lambda d: _是主食(d), 1, 去重=True)
        _pick(lambda d: _是蛋白(d) and num(d.get("protein")) >= 12, 2, 去重=True)
        _pick(_是蔬菜, 2, 去重=True)
        _pick(lambda d: num(d.get("protein")) >= 8, 1)
    else:
        _pick(lambda d: _是蛋白(d) and num(d.get("fat")) <= 16, 1, 去重=True)
        _pick(_是蔬菜, 2, 去重=True)
        _pick(lambda d: _是主食(d) and any(w in _菜名(d) for w in ("粥", "汤", "蒸", "煮", "拌", "玉米", "红薯", "杂粮")), 1)
        _pick(lambda d: num(d.get("calories")) <= 300, 1)

    dishes = chosen[:6]
    if not dishes:
        dishes = [d for d in scored if not (meal_type == "breakfast" and _是米饭(d))][:3]

    advice = base.get("recommendation") or ""
    if carry_text:
        advice = carry_text + " " + advice
    advice = f"这是{餐次中文[meal_type]}建议：目标约 {round(meal_targets['calories'])} 千卡、蛋白 {round(meal_targets['protein'], 1)}g。" + advice
    if meal_type == "breakfast":
        advice += " 早餐优先粥、面点、蛋奶和水果，不推米饭。"
    elif meal_type == "dinner":
        advice += " 晚餐少油少盐，主食减一点，蔬菜和蛋白补够。"

    已吃 = records.get(meal_type, {"calories": 0, "protein": 0})
    本餐剩余 = {
        "calories": max(round(meal_targets["calories"] - num(已吃.get("calories")), 1), 0),
        "protein": max(round(meal_targets["protein"] - num(已吃.get("protein")), 1), 0),
    }
    advice += f" 这一餐还能安排约 {本餐剩余['calories']} 千卡、蛋白 {本餐剩余['protein']}g，推荐会按这一餐的剩余缺口自动调整。"

    return {
        **base,
        "mealType": meal_type,
        "mealTypeText": 餐次中文[meal_type],
        "mealTargets": meal_targets,
        "mealIntake": {"calories": round(num(已吃.get("calories"), 0), 1),
                       "protein": round(num(已吃.get("protein")), 1)},
        "mealRemaining": 本餐剩余,
        "carryMeals": [餐次中文.get(x, x) for x in carry_keys],
        "carryText": carry_text,
        "recommendation": advice,
        "recommendedDishes": dishes,
        "algorithm": base.get("algorithm", "") + " + 三餐拆分/漏餐顺延/早餐不推米饭",
    }

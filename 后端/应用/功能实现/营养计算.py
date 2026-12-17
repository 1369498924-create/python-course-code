"""营养目标计算：BMR × 活动系数 × 体重目标，微量营养素用居民膳食参考摄入量

另外提供 BMR / TDEE / 体脂率 / 体型分类，供「我的」页和身材识别共用。
"""
from ..数据库连接.连接 import one
from ..工具函数 import num, parse_tags

MICRO_TARGETS = {
    "fiber": 25,       # g
    "vitaminA": 800,   # μg
    "vitaminC": 100,   # mg
    "calcium": 800,    # mg
    "iron": 12,        # mg
    "sodium": 2000,    # mg（建议不超过）
    "potassium": 2000, # mg
    "magnesium": 330,  # mg
    "cholesterol": 300, # mg（每日建议上限）
}

ACTIVITY_FACTOR = {"sedentary": 1.2, "light": 1.375, "moderate": 1.55, "active": 1.725}
ACTIVITY_LABEL = {"sedentary": "久坐", "light": "轻度活动", "moderate": "中度活动", "active": "高度活动"}
GOAL_FACTOR = {"lose": 0.85, "maintain": 1.0, "gain": 1.1}
GOAL_LABEL = {"lose": "减脂", "maintain": "维持", "gain": "增肌"}


def bmr_of(weight: float, height: float, age: float, gender: str = "male") -> float:
    """Mifflin-St Jeor 基础代谢公式"""
    # 方法：基础代谢用 Mifflin-St Jeor 公式（10×体重 + 6.25×身高 − 5×年龄 + 性别常数）。
    base = 10 * weight + 6.25 * height - 5 * age
    return base + (-161 if gender == "female" else 5)


def tdee_of(bmr: float, activity_level: str = "light", goal: str = "maintain") -> float:
    """每日总消耗 = BMR × 活动系数 × 体重目标系数"""
    # 方法：每日总消耗 = BMR × 活动系数（久坐 1.2 到高强度 1.9 分档）。
    return bmr * ACTIVITY_FACTOR.get(activity_level, 1.375) * GOAL_FACTOR.get(goal, 1.0)


def bmi_of(weight: float, height_cm: float) -> float:
    """BMI = 体重(kg) ÷ 身高(m)²，身高非法时返回 0，避免除零。"""
    # 方法：BMI = 体重(kg) ÷ 身高(m)²。
    if not weight or not height_cm:
        return 0.0
    h = height_cm / 100
    return round(weight / (h * h), 1)


def body_fat_of(bmi: float, age: float, gender: str = "male") -> float:
    """Deurenberg 体脂率估算：1.1×BMI + 0.3×年龄 − 5.4×性别 − 6.2（男=1，女=0）"""
    # 方法：体脂率用 Deurenberg 公式（由 BMI、年龄、性别估算），不是仪器测量值。
    sex = 0 if gender == "female" else 1
    return round(1.1 * bmi + 0.3 * age - 5.4 * sex - 6.2, 1)


def body_type_of(body_fat: float, gender: str = "male") -> dict:
    """按体脂率给体型分类（男/女标准不同）"""
    # 方法：体型分类：BMI 与体脂率双指标分档（偏瘦/标准/偏胖/肥胖）。
    if gender == "female":
        分级 = [(20, "slim", "偏瘦"), (28, "fit", "匀称"), (33, "strong", "结实"), (38, "plump", "偏胖")]
    else:
        分级 = [(12, "slim", "偏瘦"), (20, "fit", "匀称"), (25, "strong", "结实"), (30, "plump", "偏胖")]

    for limit, key, label in 分级:
        if body_fat < limit:
            return {"key": key, "label": label}
    return {"key": "obese", "label": "肥胖"}


def _任一包含(conds: set[str], 关键词: tuple[str, ...]) -> bool:
    """具体病种也要能命中宽口径规则，例如 1型糖尿病 / 妊娠糖尿病 / 高血压肾病"""
    return any(k in c for c in conds for k in 关键词)


def apply_health_rules(targets: dict, diet_style: list[str], conditions: list[str]) -> dict:
    """控糖 / 低盐 / 疾病会改写每日目标（钠、碳水、蛋白、纤维、胆固醇）"""
    # 方法：疾病与饮食限制规则：按规则表调低钠/脂/糖目标或改蛋白质来源，只做可解释的加减。
    t = dict(targets)
    styles = set(diet_style or [])
    conds = set(conditions or [])

    # 低盐 / 高血压 / 心肾相关：钠上限收紧到 1500mg
    if styles & {"低盐", "低钠", "清淡"} or _任一包含(
        conds, ("高血压", "肾病", "心衰", "肝硬化", "脑卒中", "透析")
    ):
        t["sodium"] = 1500

    # 控糖 / 糖尿病：碳水比例下调、纤维上调、蛋白略增
    if styles & {"控糖", "低糖", "少糖"} or _任一包含(conds, ("糖尿病",)):
        calories = t["calories"]
        t["carbs"] = round(calories * 0.42 / 4)
        t["protein"] = round(calories * 0.27 / 4)
        t["fiber"] = 30

    # 高血脂 / 脂肪肝 / 低脂 / 低胆固醇：脂肪比例下调，胆固醇目标收紧
    if styles & {"低脂", "低胆固醇"} or _任一包含(
        conds, ("高血脂", "高胆固醇", "脂肪肝", "冠心病", "胆囊炎", "胰腺炎")
    ):
        t["fat"] = round(t["calories"] * 0.2 / 9)
        t["fiber"] = max(t["fiber"], 28)
        t["cholesterol"] = 200

    # 高纤维 / 便秘：纤维目标上调
    if styles & {"高纤维"} or _任一包含(conds, ("便秘",)):
        t["fiber"] = max(t["fiber"], 30)

    # 增肌 / 高蛋白：蛋白比例上调（特殊人群里的“健身增肌”也走这条）
    if styles & {"高蛋白", "增肌"} or _任一包含(conds, ("增肌", "健身增肌")):
        t["protein"] = max(t["protein"], round(t["calories"] * 0.3 / 4))

    return t


def metabolism(profile: dict) -> dict:
    """BMR / TDEE / BMI / 体脂率 / 体型，一次性算给前端展示"""
    # 方法：汇总视图：一次算出 BMI、BMR、TDEE、体脂率、体型与每日目标，供“我的”页与身材识别共用。
    if not profile or not profile.get("height") or not profile.get("weight") or not profile.get("age"):
        return {"ready": False, "message": "身高、体重、年龄填全后自动算 BMR 和 TDEE"}

    weight = num(profile["weight"])
    height = num(profile["height"])
    age = num(profile["age"])
    gender = profile.get("gender") or "male"
    activity = profile.get("activity_level") or profile.get("activityLevel") or "light"
    goal = profile.get("goal") or "maintain"

    bmr = bmr_of(weight, height, age, gender)
    tdee = tdee_of(bmr, activity, goal)
    bmi = bmi_of(weight, height)
    body_fat = body_fat_of(bmi, age, gender)
    body_type = body_type_of(body_fat, gender)

    return {
        "ready": True,
        "bmr": round(bmr),
        "tdee": round(tdee),
        "bmi": bmi,
        "bodyFat": body_fat,
        "bodyType": body_type,
        "activityLabel": ACTIVITY_LABEL.get(activity, "轻度活动"),
        "goalLabel": GOAL_LABEL.get(goal, "维持"),
        "formula": "BMR 用 Mifflin-St Jeor 公式；TDEE = BMR × 活动系数 × 体重目标系数；体脂率用 Deurenberg 公式估算",
    }


def apply_compensation(targets: dict, items: list[dict] | None) -> dict:
    """把「昨日营养补偿」叠到今日目标上（items 里 delta 带正负号）"""
    t = dict(targets)
    for it in items or []:
        key = it.get("key")
        if key not in t:
            continue
        try:
            delta = float(it.get("delta") or 0)
        except (TypeError, ValueError):
            continue
        t[key] = max(int(round(t[key] + delta)), 0)
    return t


def get_targets(user_id: int) -> dict:
    """用户的每日营养目标：档案算 BMR → 乘活动系数得 TDEE → 按增肌/减脂目标调整 → 套饮食风格和疾病规则（如高血压限钠、糖尿病控碳水）→ 叠加前一天的营养补偿 → 返回十个目标值。"""
    # 方法：每日营养目标：TDEE × 目标系数（减脂 0.8、增肌 1.1 等）定热量，蛋白质按体重系数，微量为居民膳食参考摄入量。
    fallback = {"calories": 2000, "protein": 60, "carbs": 250, "fat": 65, **MICRO_TARGETS}
    p = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id})
    if not p or not p.get("height") or not p.get("weight") or not p.get("age"):
        return fallback

    weight = num(p["weight"])
    height = num(p["height"])
    age = num(p["age"])
    bmr = bmr_of(weight, height, age, p.get("gender") or "male")
    tdee = tdee_of(bmr, p.get("activity_level") or "light", p.get("goal") or "maintain")

    base = {
        "calories": round(tdee),
        "protein": round(tdee * 0.25 / 4),
        "carbs": round(tdee * 0.5 / 4),
        "fat": round(tdee * 0.25 / 9),
        **MICRO_TARGETS,
    }
    # 控糖 / 低盐 / 疾病会改写目标（自定义说法先归一化）
    from .健康限制 import 归一化标签
    标签 = 归一化标签(p)
    base = apply_health_rules(base, 标签["styles"], 标签["conditions"] + 标签["special"])

    # 今天如果接受了「昨日补偿」，把差额叠上去（只影响当天）
    try:
        import json

        plan = one(
            "SELECT accepted, items FROM `营养补偿计划` WHERE user_id = :uid AND plan_date = CURDATE()",
            {"uid": user_id},
        )
        if plan and plan.get("accepted"):
            base = apply_compensation(base, json.loads(plan.get("items") or "[]"))
    except Exception:
        # 表还没建 / 内容异常时不阻断目标计算
        pass
    return base


def get_weight(user_id: int) -> float:
    """取当前体重，档案里没填就返回默认 60kg，保证后续换算不会崩。"""
    p = one("SELECT weight FROM `健康档案` WHERE user_id = :uid", {"uid": user_id})
    w = num((p or {}).get("weight"))
    return w if w > 0 else 65.0

"""运动消耗：配置驱动的 11 种运动 + MET 换算，逻辑与小程序端一致"""
import json
from typing import Any

from ..配置 import DATA_DIR
from ..数据库连接.连接 import one, rows, execute
from ..工具函数 import date_of, num, today_str
from .营养计算 import get_weight

with open(DATA_DIR / "运动类型.json", encoding="utf-8") as f:
    EXERCISE_TYPES: list[dict] = json.load(f)

TYPE_MAP = {t["key"]: t for t in EXERCISE_TYPES}

# 每个强度字段在数据库里的列名
DB_COLUMN = {
    "runPace": "run_pace",
    "jumpRopeRpm": "jump_rope_rpm",
    "fastWalkSpeed": "fast_walk_speed",
    "walkSpeed": "walk_speed",
    "stairsFloors": "stairs_floors_per_min",
    "pushupRpm": "pushup_rpm",
    "situpRpm": "situp_rpm",
    "pullupRpm": "pullup_rpm",
    "frogJumpRpm": "frog_jump_rpm",
    "deadliftWeight": "deadlift_weight",
    "deadliftReps": "deadlift_reps",
    "deadliftSets": "deadlift_sets",
    "dumbbellWeight": "dumbbell_weight",
    "dumbbellReps": "dumbbell_reps",
    "dumbbellSets": "dumbbell_sets",
}

DEFAULTS = {
    "runPace": 6, "jumpRopeRpm": 110, "fastWalkSpeed": 6, "walkSpeed": 4, "stairsFloors": 3,
    "pushupRpm": 20, "situpRpm": 20, "pullupRpm": 8, "frogJumpRpm": 20,
    "deadliftWeight": 60, "deadliftReps": 5, "deadliftSets": 5,
    "dumbbellWeight": 8, "dumbbellReps": 12, "dumbbellSets": 4,
}


def intensity_fields() -> list[dict]:
    """把所有运动的强度字段摊平成一份清单（保存参数时按它逐项校验）"""
    seen, out = set(), []
    for t in EXERCISE_TYPES:
        fields = t.get("intensity") or []
        if isinstance(fields, dict):
            fields = [fields]
        for f in fields:
            if f["field"] not in seen:
                seen.add(f["field"])
                out.append(f)
    return out


INTENSITY_FIELDS = intensity_fields()


# ---------------- 强度 → MET ----------------
def run_met(pace_min_per_km: float) -> float:
    """跑步配速转 MET：先把配速换算成时速，再按 ACSM 跑步代谢当量分段表（8.3~14.0）取对应强度。"""
    # 方法：配速转 MET：先把配速换算成时速，再查 ACSM 跑步代谢当量分段表（8.3~14.0）。
    speed = 60 / max(pace_min_per_km, 0.1)
    if speed <= 8:
        return 8.3
    if speed <= 9.7:
        return 9.0
    if speed <= 11.3:
        return 9.8
    if speed <= 12.9:
        return 10.5
    if speed <= 14.5:
        return 11.8
    if speed <= 16:
        return 12.8
    return 14.0


MET_RULES = {
    "jumpRope": lambda rpm: 8.8 if rpm < 90 else (11.8 if rpm < 140 else (12.8 if rpm < 180 else 13.5)),
    "fastWalk": lambda kmh: 3.5 if kmh <= 4.5 else (4.3 if kmh <= 5.5 else (5.0 if kmh <= 6.5 else (6.3 if kmh <= 7.5 else 7.0))),
    "walk": lambda kmh: 2.3 if kmh <= 3 else (3.0 if kmh <= 4 else (3.5 if kmh <= 5 else 4.0)),
    "stairs": lambda fpm: 4.5 if fpm <= 2 else (8.8 if fpm <= 3 else (9.5 if fpm <= 4 else 10.5)),
}


def kcal_per_min(met: float, weight: float) -> float:
    """每分钟消耗 = MET × 3.5 × 体重(kg) ÷ 200，运动能量消耗的经典换算公式。"""
    # 方法：每分钟消耗 = MET × 3.5 × 体重(kg) ÷ 200，运动能量消耗的经典换算公式。
    return met * 3.5 * weight / 200


def kcal_per_rep(t: dict, weight: float) -> float:
    """自重动作单次消耗：以 65kg 为标准体重归一后的系数乘以实际体重比例。"""
    # 方法：按个数计的运动：单次消耗 = 每分钟消耗 ÷ 每分钟次数。
    return float(t.get("kcalPerRep") or 0) * (weight / 65)


def kcal_per_set(load_kg: float, reps: float, coef: float) -> float:
    """负重动作单组消耗 = 系数 × 负重(kg) × 次数，系数缺省 0.06。"""
    # 方法：按组计的运动：单组消耗 = 每分钟消耗 × 每组分钟数。
    return (coef or 0.06) * load_kg * reps


# ---------------- 参数读写 ----------------
def normalize_settings(row: dict) -> dict:
    """把数据库列名映射回前端用的键名，并统一成数字。"""
    return {k: num(row.get(col)) for k, col in DB_COLUMN.items()}


def get_settings(user_id: int) -> dict:
    """读运动设置；没设置过就返回默认（体重取健康档案、活动系数中等）。"""
    row = one("SELECT * FROM `运动设置` WHERE user_id = :uid", {"uid": user_id})
    if row:
        return normalize_settings(row)
    execute("INSERT INTO `运动设置` (user_id) VALUES (:uid)", {"uid": user_id})
    row = one("SELECT * FROM `运动设置` WHERE user_id = :uid", {"uid": user_id})
    return normalize_settings(row)


def save_settings(user_id: int, payload: dict) -> dict:
    """保存运动设置：按 INTENSITY_FIELDS 逐项校验强度参数范围，非法值退回默认，最后 upsert。"""
    current = get_settings(user_id)
    values = {}
    for f in INTENSITY_FIELDS:
        fallback = current.get(f["field"]) or DEFAULTS.get(f["field"]) or 1
        try:
            v = float(payload.get(f["field"]))
        except (TypeError, ValueError):
            v = fallback
        if v <= 0:
            v = fallback
        values[f["field"]] = min(max(v, f["min"]), f["max"])

    sets = []
    for key, value in values.items():
        sets.append(f"{DB_COLUMN[key]} = {value}")
    execute(
        f"UPDATE `运动设置` SET {', '.join(sets)} WHERE user_id = :uid",
        {"uid": user_id},
    )
    return values


# ---------------- 单个运动的换算 ----------------
def build_plan(t: dict, weight: float, settings: dict) -> dict:
    """按运动类型和强度算出可执行计划：组数、每组次数、总时长和预计消耗，前端运动页直接照着练。"""
    # 方法：方案生成：按“按时长/按个数/按组”三种模式，用缺口除以单位消耗反推需要做多少。
    plan = {
        "key": t["key"], "name": t["name"], "icon": t.get("icon", ""),
        "group": t.get("group", ""), "mode": t["mode"], "inputUnit": t.get("inputUnit", ""),
        "defaultAmount": t.get("defaultAmount", 1),
        "kcalPerUnit": 0, "sessionKcal": 0, "unitsNeeded": 0, "minutesNeeded": 0, "badge": "",
    }

    if t["mode"] == "time":
        met, badge = None, ""
        if t.get("metFromPace"):
            met = run_met(settings["runPace"])
            badge = f"{settings['runPace']:.1f} 分/公里 · {(60 / settings['runPace']):.1f} km/h"
        elif t.get("metRule"):
            rule = t["metRule"]
            field = "jumpRopeRpm" if rule == "jumpRope" else (
                "fastWalkSpeed" if rule == "fastWalk" else ("walkSpeed" if rule == "walk" else "stairsFloors"))
            met = MET_RULES[rule](settings[field])
            unit = {"jumpRope": " 次/分", "fastWalk": " km/h", "walk": " km/h", "stairs": " 层/分"}[rule]
            badge = f"{settings[field]:g}{unit}"
        if met is None:
            met = float(t.get("met") or 4)

        per_min = kcal_per_min(met, weight)
        plan["kcalPerUnit"] = round(per_min, 1)
        plan["sessionKcal"] = round(per_min * t.get("defaultAmount", 30))
        plan["met"] = round(met, 1)
        plan["badge"] = badge
        return plan

    if t["mode"] == "reps":
        per_rep = kcal_per_rep(t, weight)
        field = (t.get("intensity") or {}).get("field")
        rpm = settings.get(field) or t.get("defaultAmount", 20)
        plan["kcalPerUnit"] = round(per_rep, 2)
        plan["sessionKcal"] = round(per_rep * t.get("defaultAmount", 30), 1)
        plan["rpm"] = rpm
        plan["badge"] = f"{rpm:g} 次/分"
        plan["minutesPerUnit"] = 1 / rpm if rpm else 0
        return plan

    # weights
    if t["key"] == "deadlift":
        load, reps, sets = settings["deadliftWeight"], settings["deadliftReps"], settings["deadliftSets"]
    else:
        load, reps, sets = settings["dumbbellWeight"], settings["dumbbellReps"], settings["dumbbellSets"]
    per_set = kcal_per_set(load, reps, t.get("coef", 0.06))
    plan.update({
        "loadKg": load, "reps": reps, "sets": sets,
        "kcalPerUnit": round(per_set, 1),
        "sessionKcal": round(per_set * sets, 1),
        "badge": f"{load:g}kg × {reps:g} 次",
    })
    return plan


def compute_needed(plan: dict, surplus: float) -> dict:
    """按今日热量盈余反推要练多少：算出还需要消耗多少千卡，再折算成该运动要练多久或做多少组。"""
    # 方法：缺口换算：今日净摄入盈余 ÷ 某项运动单位消耗 = 需要完成的量。
    if surplus <= 0 or plan["kcalPerUnit"] <= 0:
        plan["unitsNeeded"] = 0
        return plan
    plan["unitsNeeded"] = int(-(-surplus // plan["kcalPerUnit"]))     # 向上取整
    if plan["mode"] == "reps" and plan.get("rpm"):
        plan["minutesNeeded"] = round(plan["unitsNeeded"] / plan["rpm"])
    return plan


# ---------------- 总览 ----------------
def build_overview(user_id: int) -> dict:
    """运动总览：今日消耗、本周消耗、饮食摄入、净摄入（吃进去减运动）、最近记录列表和今日计划进度。"""
    # 方法：总览口径：摄入（用餐记录）− 消耗（运动记录）= 净摄入，再与目标比出盈余或额度。
    today = today_str()
    weight = get_weight(user_id)
    settings = get_settings(user_id)

    p = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id})
    calorie_target = 2000
    if p and p.get("height") and p.get("weight") and p.get("age"):
        bmr = 10 * num(p["weight"]) + 6.25 * num(p["height"]) - 5 * num(p["age"]) + (
            -161 if p.get("gender") == "female" else 5)
        from .营养计算 import ACTIVITY_FACTOR, GOAL_FACTOR
        calorie_target = round(bmr * ACTIVITY_FACTOR.get(p.get("activity_level"), 1.375)
                               * GOAL_FACTOR.get(p.get("goal"), 1.0))

    intake = round(num((one(
        "SELECT COALESCE(SUM(total_calories),0) AS cal FROM `三餐记录` WHERE user_id = :uid AND meal_date = :d",
        {"uid": user_id, "d": today}) or {}).get("cal")))
    burned = round(num((one(
        "SELECT COALESCE(SUM(calories),0) AS cal FROM `运动记录` WHERE user_id = :uid AND log_date = :d",
        {"uid": user_id, "d": today}) or {}).get("cal")))

    net = intake - burned
    surplus = max(net - calorie_target, 0)
    remaining = max(calorie_target - net, 0)

    plans = [compute_needed(build_plan(t, weight, settings), surplus) for t in EXERCISE_TYPES]
    groups = [
        {"name": name, "plans": [pl for pl in plans if pl["group"] == name]}
        for name in ["有氧运动", "自重训练", "负重训练"]
    ]
    groups = [g for g in groups if g["plans"]]

    setting_groups = []
    for t in EXERCISE_TYPES:
        fields = t.get("intensity") or []
        if isinstance(fields, dict):
            fields = [fields]
        if not fields:
            continue
        g = next((x for x in setting_groups if x["name"] == t["group"]), None)
        if not g:
            g = {"name": t["group"], "fields": []}
            setting_groups.append(g)
        for f in fields:
            if not any(x["field"] == f["field"] for x in g["fields"]):
                g["fields"].append({
                    "field": f["field"], "label": f["label"], "unit": f["unit"],
                    "type": f.get("step", "digit"), "value": round(settings[f["field"]], 1),
                    "min": f["min"], "max": f["max"],
                })

    logs = rows(
        "SELECT * FROM `运动记录` WHERE user_id = :uid AND log_date = :d ORDER BY id DESC",
        {"uid": user_id, "d": today},
    )

    def log_detail(row: dict) -> dict:
        t = TYPE_MAP.get(row["exercise_type"], {"name": row["exercise_type"], "mode": "time"})
        if t["mode"] == "weights":
            detail = f"{num(row['load_kg']):.1f}kg × {row['reps']} 次 × {row['sets']} 组"
        elif t["mode"] == "reps":
            detail = f"{row['reps']} 个"
        else:
            detail = f"{row['duration_min']} 分钟"
            if num(row.get("distance_km")) > 0:
                detail += f" · {num(row['distance_km']):.1f} 公里"
        return {
            "id": row["id"], "type": row["exercise_type"], "typeName": t["name"],
            "detail": detail, "caloriesText": str(row["calories"]),
            "logDate": date_of(row["log_date"]),
        }

    return {
        "date": today, "weight": weight, "intake": intake, "burned": burned,
        "calorieTarget": calorie_target, "netCalories": net,
        "surplus": surplus, "remaining": remaining,
        "status": "over" if surplus > 0 else "ok",
        "settings": settings, "groups": groups, "settingGroups": setting_groups,
        "logs": [log_detail(x) for x in logs],
    }


def add_log(user_id: int, payload: dict) -> dict:
    """新增一条运动记录：校验参数、按运动类型用对应公式算消耗、写库，返回更新后的总览。"""
    t = TYPE_MAP.get(payload.get("type"))
    if not t:
        raise ValueError("运动类型不正确")

    weight = get_weight(user_id)
    settings = get_settings(user_id)
    amount = payload.get("amount")
    if amount is None:
        amount = payload.get("durationMin") if t["mode"] == "time" else (
            payload.get("reps") if t["mode"] == "reps" else payload.get("sets"))
    try:
        value = float(amount)
    except (TypeError, ValueError):
        value = 0

    calories, duration, distance, load, reps, sets = 0, 0, 0, 0, 0, 0

    if t["mode"] == "time":
        duration = int(min(max(round(value), 1), 600))
        if t.get("metFromPace"):
            met = run_met(settings["runPace"])
            distance = round(duration * (60 / settings["runPace"]) / 60, 1)
        else:
            rule = t["metRule"]
            field = "jumpRopeRpm" if rule == "jumpRope" else (
                "fastWalkSpeed" if rule == "fastWalk" else ("walkSpeed" if rule == "walk" else "stairsFloors"))
            met = MET_RULES[rule](settings[field])
        calories = round(kcal_per_min(met, weight) * duration)
    elif t["mode"] == "reps":
        reps = int(min(max(round(value), 1), 2000))
        calories = round(kcal_per_rep(t, weight) * reps)
    else:
        sets = int(min(max(round(value), 1), 100))
        if t["key"] == "deadlift":
            load, reps = settings["deadliftWeight"], settings["deadliftReps"]
        else:
            load, reps = settings["dumbbellWeight"], settings["dumbbellReps"]
        calories = round(kcal_per_set(load, reps, t.get("coef", 0.06)) * sets)

    result = execute(
        """INSERT INTO `运动记录`
           (user_id, exercise_type, duration_min, distance_km, load_kg, reps, sets, calories, log_date, note)
           VALUES (:uid, :type, :dur, :dist, :load, :reps, :sets, :cal, :d, :note)""",
        {"uid": user_id, "type": t["key"], "dur": duration, "dist": distance,
         "load": load, "reps": reps, "sets": sets, "cal": calories,
         "d": today_str(), "note": payload.get("note") or ""},
    )
    return {
        "id": result["insert_id"], "calories": calories,
        "message": f"已记录：{t['name']} 消耗约 {calories} 千卡",
        "data": build_overview(user_id),
    }

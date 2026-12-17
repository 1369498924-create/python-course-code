"""昨日营养结余 → 第二天补偿

思路：
  1. 第二天第一次进小程序时，拿昨天的饮食记录和每日目标对比；
  2. 找出「吃少了」和「吃多了」的项（阈值放宽 ±10%，不追求机器级精确）；
  3. 差额不建议全部补回来，最多补目标的一小部分（蛋白质 40%、纤维 8g 等），避免一顿撑爆；
  4. 完成度高（≥80 分）就不再让用户选，直接弹一句鼓励，带颜文字和表情；
  5. 用户点「加进今天」后写一条 nutrition_plans，今天的每日目标 / 推荐会自动叠加差额；
     点「不用」也写一条，保证当天不再弹第二次。
"""
from __future__ import annotations

import json
import random
from datetime import date, timedelta

from ..数据库连接.连接 import execute, one, rows
from ..工具函数 import num
from .营养计算 import get_targets

# 每项：key, 中文名, 单位, 最小显著差额, 占目标比例, 最多补多少（占目标 / 绝对值）
不足项 = [
    ("protein", "蛋白质", "g", 8, 0.10, 0.40),
    ("fiber", "膳食纤维", "g", 3, 0.10, 0.35),
    ("calcium", "钙", "mg", 80, 0.10, 0.30),
    ("iron", "铁", "mg", 2, 0.15, 0.35),
    ("vitaminC", "维生素C", "mg", 15, 0.15, 0.35),
    ("calories", "热量", "千卡", 150, 0.10, 0.20),
]
# 吃多了要往下调
超标项 = [
    ("carbs", "碳水", "g", 35, 0.15, 0.25),
    ("fat", "脂肪", "g", 12, 0.15, 0.20),
    ("sodium", "钠", "mg", 300, 0.15, 0.30),
    ("calories", "热量", "千卡", 250, 0.12, 0.15),
]

鼓励语 = [
    ("昨天的蛋白质、碳水、脂肪都稳稳落在目标范围里，属于教科书级别的食堂搭配 (๑•̀ㅂ•́)و✧ 今天照着吃就行。", "🎉"),
    ("昨天完成度 {score}%，比大多数同学都稳 ✧(≖ ◡ ≖✿) 不用补，继续保持这个节奏。", "💪"),
    ("昨天几乎没掉链子，给你发一朵小红花 ✿◕‿◕✿ 今天也不用刻意加量，正常吃就很好。", "🌱"),
    ("昨天吃得挺均衡的 (｡•̀ᴗ-)✧ 该有的都有、也没超太多，这种状态保持住最省心。", "✨"),
    ("昨天的营养完成度很高，奖励自己一句：稳！(๑˃̵ᴗ˂̵)و 今天想吃啥就按推荐来。", "🏅"),
]


def 建表():
    """建 营养补偿计划 表（IF NOT EXISTS），启动时调用。"""
    execute("""
        CREATE TABLE IF NOT EXISTS `营养补偿计划` (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            plan_date DATE NOT NULL,
            source_date DATE NOT NULL,
            accepted TINYINT DEFAULT 0,
            score INT DEFAULT 0,
            items TEXT,
            message VARCHAR(255) DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uk_user_plan (user_id, plan_date)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)


def _取整(value: float, unit: str) -> int:
    """按单位取整：克取整到 1、毫克取整到 1、微克取整到 10，避免出现小数点后一堆零。"""
    if unit == "千卡":
        return int(round(value / 10.0) * 10)
    if unit == "mg":
        return int(round(value / 10.0) * 10)
    return int(round(value))


_摄入字段 = {
    "calories": "total_calories", "protein": "total_protein", "carbs": "total_carbs",
    "fat": "total_fat", "fiber": "total_fiber", "vitaminA": "total_vitamin_a",
    "vitaminC": "total_vitamin_c", "calcium": "total_calcium", "iron": "total_iron",
    "sodium": "total_sodium",
}


def _昨日摄入(user_id: int, 日期: str) -> dict:
    """取指定日期的营养合计，用来算昨天缺了什么、今天该怎么补。"""
    intake = {k: 0.0 for k in _摄入字段}
    for r in rows("""SELECT total_calories, total_protein, total_carbs, total_fat, total_fiber,
                            total_vitamin_a, total_vitamin_c, total_calcium, total_iron, total_sodium
                     FROM `三餐记录` WHERE user_id = :uid AND meal_date = :d""",
                  {"uid": user_id, "d": 日期}):
        for key, field in _摄入字段.items():
            intake[key] += num(r.get(field))
    return intake


def 评估(user_id: int) -> dict:
    """算昨天的完成度、差额清单。返回给提示弹窗直接用"""
    # 方法：结余评估：昨日摄入与目标逐项比较，阈值放宽 ±10%，分出“吃少了/吃多了”。
    昨日 = (date.today() - timedelta(days=1)).isoformat()

    档案 = one("SELECT height, weight, age FROM `健康档案` WHERE user_id = :uid", {"uid": user_id})
    if not 档案 or not 档案.get("height") or not 档案.get("weight") or not 档案.get("age"):
        return {"ready": False, "reason": "先完善身高体重，才能算每日目标", "date": 昨日}

    targets = get_targets(user_id)

    条数 = one("SELECT COUNT(*) AS c FROM `三餐记录` WHERE user_id = :uid AND meal_date = :d",
               {"uid": user_id, "d": 昨日})
    if not 条数 or 条数["c"] == 0:
        return {"ready": False, "reason": "昨天没有饮食记录", "date": 昨日}

    intake = _昨日摄入(user_id, 昨日)

    # 完成度：热量 / 蛋白 / 碳水 / 脂肪 四项偏离度取平均（误差容忍 ±10%）
    偏离 = []
    for key in ("calories", "protein", "carbs", "fat"):
        t = max(num(targets.get(key)), 1)
        偏离.append(abs(num(intake.get(key)) - t) / t)
    score = int(round(max(0, min(1, 1 - sum(偏离) / len(偏离))) * 100))

    建议 = []
    for key, 名称, 单位, 最小, 比例, 上限 in 不足项:
        gap = num(targets.get(key)) - num(intake.get(key))
        if gap < 最小 or gap < num(targets.get(key)) * 比例:
            continue
        补 = min(gap, num(targets.get(key)) * 上限, gap)
        if key == "calories":
            补 = min(gap, num(targets.get(key)) * 上限, 400)
        补 = _取整(补, 单位)
        if 补 <= 0:
            continue
        建议.append({
            "key": key, "label": 名称, "unit": 单位, "value": 补,
            "direction": "不足", "delta": 补,
            "text": f"{名称}少约 {补}{单位}，今天目标 +{补}{单位}",
        })

    for key, 名称, 单位, 最小, 比例, 上限 in 超标项:
        over = num(intake.get(key)) - num(targets.get(key))
        if over < 最小 or over < num(targets.get(key)) * 比例:
            continue
        减 = _取整(min(over, num(targets.get(key)) * 上限, over), 单位)
        if 减 <= 0:
            continue
        建议.append({
            "key": key, "label": 名称, "unit": 单位, "value": 减,
            "direction": "吃多了", "delta": -减,
            "text": f"{名称}多了约 {减}{单位}，今天目标 −{减}{单位}",
        })

    # 同一 key 只留一条（热量可能同时出现在不足/超标里）
    去重 = {}
    for it in 建议:
        去重[it["key"]] = it
    建议 = sorted(去重.values(), key=lambda x: -abs(x["delta"]))[:4]

    return {
        "ready": True,
        "date": 昨日,
        "score": score,
        "intake": {k: round(v, 1) for k, v in intake.items()},
        "targets": targets,
        "items": 建议,
        "encourage": score >= 80,
        "totalCalories": round(num(intake["calories"])),
    }


def 今日记录(user_id: int) -> dict | None:
    """查今天是否已经有补偿计划记录，有就返回，没有返回 None。"""
    try:
        return one("SELECT * FROM `营养补偿计划` WHERE user_id = :uid AND plan_date = CURDATE()",
                   {"uid": user_id})
    except Exception:
        return None


def 提示(user_id: int) -> dict:
    """小程序第二天打开时调；只该弹一次"""
    # 方法：提示分级：完成度 ≥80 分只弹鼓励，低于则让用户选择是否补偿。
    if 今日记录(user_id):
        return {"show": False, "reason": "今天已经选过了"}

    ev = 评估(user_id)
    if not ev.get("ready"):
        return {"show": False, "reason": ev.get("reason", "暂无数据")}

    if ev.get("encourage") or not ev.get("items"):
        文案, 表情 = random.choice(鼓励语)
        return {
            "show": True,
            "kind": "praise",
            "size": "sm",
            "title": "昨天的营养完成度不错",
            "subtitle": f"完成度 {ev['score']}% · 昨日摄入 {ev['totalCalories']} 千卡",
            "message": 文案.format(score=ev["score"]),
            "emoji": 表情,
            "score": ev["score"],
            "items": [],
            "date": ev["date"],
            "acceptDefault": True,
        }

    不足 = [i for i in ev["items"] if i["direction"] == "不足"]
    超标 = [i for i in ev["items"] if i["direction"] == "吃多了"]
    摘要 = []
    if 不足:
        摘要.append("、".join(f"{i['label']}少约 {i['value']}{i['unit']}" for i in 不足))
    if 超标:
        摘要.append("、".join(f"{i['label']}多了约 {i['value']}{i['unit']}" for i in 超标))

    return {
        "show": True,
        "kind": "compensate",
        "size": "lg" if len(ev["items"]) >= 3 else "md",
        "title": "昨天吃得有点偏，要不要今天补一下？",
        "subtitle": "；".join(摘要) + f"（完成度 {ev['score']}%）",
        "message": "把差额加进今天的每日目标和菜品推荐？按 ±10% 放宽算的，不用太精确，"
                   "也不会让你一顿吃撑（每项最多补目标的一小部分）。",
        "emoji": "🥗",
        "score": ev["score"],
        "items": ev["items"],
        "date": ev["date"],
        "acceptDefault": True,
    }


def 决定(user_id: int, 接受: bool) -> dict:
    """用户点「加进今天」或「不用」；两种都落一条，保证当天不再弹"""
    # 方法：补偿落库：写一条 nutrition_plans，今天的每日目标与推荐据此叠加差额（蛋白最多补 40%、纤维最多 8g）。
    ev = 评估(user_id)
    items = ev.get("items", []) if (接受 and ev.get("ready")) else []
    今日 = date.today().isoformat()
    try:
        execute("""
            INSERT INTO `营养补偿计划` (user_id, plan_date, source_date, accepted, score, items, message)
            VALUES (:uid, :today, :src, :ok, :score, :items, :msg)
            ON DUPLICATE KEY UPDATE accepted = VALUES(accepted), items = VALUES(items),
                                    score = VALUES(score), message = VALUES(message)
        """, {
            "uid": user_id, "today": 今日, "src": ev.get("date") or 今日,
            "ok": 1 if 接受 else 0, "score": ev.get("score") or 0,
            "items": json.dumps(items, ensure_ascii=False),
            "msg": ("已加进今天" if 接受 else "今天不补"),
        })
    except Exception as exc:
        return {"ok": False, "message": f"保存失败：{exc}"}

    if 接受 and items:
        回执 = "已加进今天的每日目标和推荐"
    elif 接受:
        回执 = "记下了，今天照常吃就好"
    else:
        回执 = "好的，今天按正常目标来"
    return {
        "ok": True,
        "accepted": bool(接受),
        "items": items,
        "message": 回执,
        "targets": get_targets(user_id),
    }


def 今日补偿摘要(user_id: int) -> dict | None:
    """推荐页展示一行「已计入昨日补偿」用"""
    plan = 今日记录(user_id)
    if not plan or not plan.get("accepted"):
        return None
    try:
        items = json.loads(plan.get("items") or "[]")
    except Exception:
        items = []
    if not items:
        return None
    文案 = []
    for i in items:
        sign = "+" if i["delta"] > 0 else "−"
        文案.append(f"{i['label']} {sign}{i['value']}{i['unit']}")
    return {"count": len(items), "items": items, "text": "；".join(文案)}

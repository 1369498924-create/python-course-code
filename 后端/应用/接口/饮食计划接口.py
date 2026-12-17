"""饮食计划：按目标热量/预算生成一餐搭配，可保存、可一键记录"""
import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from ..安全 import current_user_id
from ..数据库连接.连接 import execute, one, rows
from ..功能实现.营养计算 import get_targets
from ..功能实现.份量估算 import 标准份克, 换算
from ..工具函数 import num, today_str

router = APIRouter(prefix="/api/diet", tags=["diet"])

餐次比例 = {"breakfast": 0.3, "lunch": 0.4, "dinner": 0.3}
餐次名称 = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}


class 生成计划请求(BaseModel):
    date: str = ""
    mealType: str = "lunch"
    budget: float = 0
    style: str = "均衡"


def _日期(value: str) -> str:
    """把前端传来的日期规整成 YYYY-MM-DD：空值或格式非法都退回今天，保证入库和查询用的是同一个日期口径。"""
    value = (value or "").strip()[:10]
    try:
        date.fromisoformat(value)
        return value
    except Exception:
        return today_str()


def _解析(row: dict) -> dict:
    """把 饮食计划 表的一行转成前端要的结构：items_json 反序列化成菜品数组，餐次英文键翻成中文名，价格和总热量做数值化。"""
    try:
        items = json.loads(row.get("items_json") or "[]")
    except Exception:
        items = []
    return {
        "id": row["id"], "date": str(row["plan_date"]), "mealType": row["meal_type"],
        "mealName": 餐次名称.get(row["meal_type"], row["meal_type"]),
        "items": items, "totalCalories": row["total_calories"],
        "totalPrice": num(row["total_price"]), "status": row["status"],
    }


@router.get("/plans")
def list_plans(day: str = "", user_id: int = Depends(current_user_id)):
    """查某一天已保存的计划：按早餐、午餐、晚餐的顺序返回，前端计划卡片直接用。"""
    day = _日期(day)
    return {"data": [_解析(r) for r in rows("""
        SELECT * FROM `饮食计划` WHERE user_id=:uid AND plan_date=:d
        ORDER BY FIELD(meal_type,'breakfast','lunch','dinner')
    """, {"uid": user_id, "d": day})], "date": day}


@router.post("/plans/generate")
def generate_plan(body: 生成计划请求, user_id: int = Depends(current_user_id)):
    """按目标热量和预算生成一餐搭配：先按 餐次比例（早 3 午 4 晚 3）从每日目标热量里切出本餐上限，把菜品库每道菜按标准份换算营养，再依次挑主食、荤菜、素菜，每道菜同时受剩余预算和剩余热量约束，严格条件挑不到就逐级放宽，最后不足三道时不再强凑；同一天同一餐重复生成会覆盖旧计划。"""
    # 方法：计划生成：按每日目标与餐次比例分配热量，再从菜品库按营养结构组三餐，落库成可复用的计划。
    meal = body.mealType if body.mealType in 餐次比例 else "lunch"
    day = _日期(body.date)
    targets = get_targets(user_id)
    budget = max(float(body.budget or 0), 0)
    target_cal = max(targets.get("calories", 2000) * 餐次比例[meal], 300)
    dishes = rows("""
        SELECT id, name, category, kind, calories, protein, carbs, fat, fiber, sodium, price,
               recommendation_score, nutri_tags
        FROM `菜品` ORDER BY recommendation_score DESC, price ASC
    """)
    for d in dishes:
        d["_份克"] = 标准份克(d["name"], d.get("kind") or d.get("category") or "")
        d["_份热量"] = 换算(num(d.get("calories")), d["_份克"])
        d["_份蛋白"] = 换算(num(d.get("protein")), d["_份克"])
        d["_份碳水"] = 换算(num(d.get("carbs")), d["_份克"])
        d["_份脂肪"] = 换算(num(d.get("fat")), d["_份克"])
        d["_份纤维"] = 换算(num(d.get("fiber")), d["_份克"])
        d["_份钠"] = 换算(num(d.get("sodium")), d["_份克"])
    chosen, used = [], set()
    slots = ["主食", "荤菜", "素菜"]

    def 选一道(分类: str, 剩余预算: float, 剩余热量: float, 每道预算: float, 每道热量: float):
        # 先严格按预算和热量挑，挑不到再放宽同一分类的条件
        for strict in (True, False):
            for d in dishes:
                if d["id"] in used:
                    continue
                if 分类 and (d.get("category") or "") != 分类:
                    continue
                tags = str(d.get("nutri_tags") or "")
                # 午晚餐避开高糖和油炸，早餐不限制
                if meal in ("lunch", "dinner") and ("高糖" in tags or "油炸" in tags):
                    continue
                price = num(d.get("price"))
                if budget and price > 每道预算 + 0.01 and strict:
                    continue
                if budget and price > 剩余预算 + 0.01:
                    continue
                cal = d["_份热量"]
                if cal and cal > max(每道热量, 120) * 1.45 and strict:
                    continue
                if cal and cal > max(剩余热量, 120) * 1.6:
                    continue
                return d
        return None

    remaining_budget = budget
    remaining_cal = target_cal
    for index, slot in enumerate(slots):
        left = len(slots) - index
        per_budget = remaining_budget / left if budget else 0
        per_cal = max(remaining_cal / left, 120)
        pick = 选一道(slot, remaining_budget, remaining_cal, per_budget, per_cal)
        if not pick:
            pick = 选一道(slot, remaining_budget, remaining_cal, remaining_budget, remaining_cal)
        if not pick:
            pick = 选一道("", remaining_budget, remaining_cal, remaining_budget, remaining_cal)
        if not pick:
            continue
        chosen.append(pick)
        used.add(pick["id"])
        remaining_budget -= num(pick.get("price"))
        remaining_cal -= pick["_份热量"]
    if not chosen:
        raise HTTPException(404, "当前预算下没有合适的菜品，请放宽预算")
    items = [{
        "dishId": d["id"], "name": d["name"], "category": d["category"], "portion": 1,
        "calories": round(d["_份热量"], 1), "caloriesPer100g": round(num(d["calories"]), 1),
        "servingGrams": d["_份克"],
        "protein": round(d["_份蛋白"], 1), "carbs": round(d["_份碳水"], 1),
        "fat": round(d["_份脂肪"], 1), "fiber": round(d["_份纤维"], 1),
        "sodium": round(d["_份钠"], 1),
        "proteinPer100g": num(d["protein"]), "carbsPer100g": num(d["carbs"]),
        "fatPer100g": num(d["fat"]), "fiberPer100g": num(d["fiber"]),
        "sodiumPer100g": num(d.get("sodium")),
        "price": num(d.get("price")), "source": "plan",
    } for d in chosen]
    total_cal = round(sum(i["calories"] for i in items))
    total_price = round(sum(i["price"] for i in items), 1)
    execute("""
        INSERT INTO `饮食计划` (user_id, plan_date, meal_type, items_json, total_calories, total_price, status)
        VALUES (:uid, :d, :meal, :json, :cal, :price, 'suggested')
        ON DUPLICATE KEY UPDATE items_json=VALUES(items_json), total_calories=VALUES(total_calories),
            total_price=VALUES(total_price), status='suggested'
    """, {"uid": user_id, "d": day, "meal": meal,
          "json": json.dumps(items, ensure_ascii=False), "cal": total_cal, "price": total_price})
    row = one("""
        SELECT * FROM `饮食计划` WHERE user_id=:uid AND plan_date=:d AND meal_type=:meal
    """, {"uid": user_id, "d": day, "meal": meal})
    return {"data": _解析(row), "message": "已生成搭配，可保存或一键记录"}


@router.post("/plans/{plan_id}/apply")
def apply_plan(plan_id: int, user_id: int = Depends(current_user_id)):
    """把选中的计划标记为 applied，并把菜品明细回给前端；真正写入三餐记录由前端再调 /api/meals，两边职责分开。"""
    # 方法：计划执行：把计划里的菜按份量批量写成用餐记录，等于一键“照计划吃”。
    row = one("SELECT * FROM `饮食计划` WHERE id=:id AND user_id=:uid", {"id": plan_id, "uid": user_id})
    if not row:
        raise HTTPException(404, "饮食计划不存在")
    execute("UPDATE `饮食计划` SET status='applied' WHERE id=:id", {"id": plan_id})
    plan = _解析(row)
    return {"data": {
        "date": plan["date"], "mealType": plan["mealType"],
        "items": [{**i, "dishId": i.get("dishId")} for i in plan["items"]],
    }, "message": "计划已标记为已记录；请调用新增饮食记录接口写入"}


@router.delete("/plans/{plan_id}")
def delete_plan(plan_id: int, user_id: int = Depends(current_user_id)):
    """删除本人的某条饮食计划，带 user_id 条件，删不到别人的数据。"""
    result = execute("DELETE FROM `饮食计划` WHERE id=:id AND user_id=:uid", {"id": plan_id, "uid": user_id})
    if not result["rowcount"]:
        raise HTTPException(404, "饮食计划不存在")
    return {"ok": True}

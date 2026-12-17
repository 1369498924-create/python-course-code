"""统计：今日摄入 / 近 7 天"""
from fastapi import APIRouter, Depends

from ..数据库连接.连接 import rows
from ..安全 import current_user_id
from ..工具函数 import day_str, month_day, num, today_str
from ..功能实现.营养计算 import get_targets

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/daily")
def daily(user_id: int = Depends(current_user_id)):
    """今日营养汇总：把 三餐记录 里当天的每一行按 10 个营养字段累加（热量取整、其余保留 1 位小数），再调 营养计算.get_targets 取该用户的目标值，一起返回给前端算进度条；剩余可摄入量小于 0 时按 0 返回。"""
    today = today_str()
    data = rows(
        "SELECT * FROM `三餐记录` WHERE user_id = :uid AND meal_date = :d",
        {"uid": user_id, "d": today},
    )
    intake = {
        "calories": 0, "protein": 0, "carbs": 0, "fat": 0,
        "fiber": 0, "vitaminA": 0, "vitaminC": 0, "calcium": 0, "iron": 0, "sodium": 0,
    }
    mapping = {
        "calories": "total_calories", "protein": "total_protein", "carbs": "total_carbs",
        "fat": "total_fat", "fiber": "total_fiber", "vitaminA": "total_vitamin_a",
        "vitaminC": "total_vitamin_c", "calcium": "total_calcium", "iron": "total_iron",
        "sodium": "total_sodium",
    }
    for r in data:
        for key, col in mapping.items():
            intake[key] += num(r[col])

    intake["calories"] = round(intake["calories"])
    for key in mapping:
        if key != "calories":
            intake[key] = round(intake[key], 1)

    targets = get_targets(user_id)
    return {
        "data": {
            "date": today,
            "intake": intake,
            "targets": targets,
            "remaining": max(targets["calories"] - intake["calories"], 0),
            "mealCount": len(data),
            "userId": user_id,
        }
    }


@router.get("/weekly")
def weekly(user_id: int = Depends(current_user_id)):
    """近 7 天趋势：从今天往前推 6 天逐日求总热量，每天配上目标值和完成百分比（超过 100% 封顶），供首页柱状图使用。"""
    targets = get_targets(user_id)
    days = []
    for offset in range(-6, 1):
        ds = day_str(offset)
        total = num((rows(
            "SELECT COALESCE(SUM(total_calories),0) AS total FROM `三餐记录` "
            "WHERE user_id = :uid AND meal_date = :d", {"uid": user_id, "d": ds}) or [{}])[0].get("total"))
        calories = round(total)
        days.append({
            "date": ds, "label": month_day(ds), "calories": calories,
            "target": targets["calories"],
            "percent": min(round(calories / max(targets["calories"], 1) * 100), 100),
        })
    return {"data": {"days": days, "targets": targets}}

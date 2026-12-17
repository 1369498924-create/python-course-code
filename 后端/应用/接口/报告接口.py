"""营养报告：周报 / 月报 / 可分享文案"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import text

from ..安全 import current_user_id
from ..数据库连接.连接 import rows
from ..功能实现.营养计算 import get_targets
from ..工具函数 import num, today_str

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _区间(days: int) -> tuple[str, str]:
    """按“最近 N 天（含今天）”算出起止日期字符串，供 SQL 的 BETWEEN 使用。"""
    end = date.fromisoformat(today_str())
    start = end - timedelta(days=days - 1)
    return start.isoformat(), end.isoformat()


def _汇总(user_id: int, days: int) -> dict:
    """报告核心：按天聚合 三餐记录 的热量/蛋白/碳水/脂肪/纤维/钠，算出总量与日均，统计有多少天热量落在目标 ±15% 内，再按超热量、蛋白不足、纤维不足、钠偏高、记录天数不足五项扣分得出 45~100 的健康分，并生成对应的中文建议。"""
    start, end = _区间(days)
    data = rows("""
        SELECT meal_date,
               SUM(total_calories) AS calories, SUM(total_protein) AS protein,
               SUM(total_carbs) AS carbs, SUM(total_fat) AS fat,
               SUM(total_fiber) AS fiber, SUM(total_sodium) AS sodium,
               COUNT(*) AS meals
        FROM `三餐记录`
        WHERE user_id=:uid AND meal_date BETWEEN :start AND :end
        GROUP BY meal_date ORDER BY meal_date
    """, {"uid": user_id, "start": start, "end": end})
    targets = get_targets(user_id)
    recorded = len(data)
    total = {
        "calories": round(sum(num(r["calories"]) for r in data)),
        "protein": round(sum(num(r["protein"]) for r in data), 1),
        "carbs": round(sum(num(r["carbs"]) for r in data), 1),
        "fat": round(sum(num(r["fat"]) for r in data), 1),
        "fiber": round(sum(num(r["fiber"]) for r in data), 1),
        "sodium": round(sum(num(r["sodium"]) for r in data), 1),
    }
    avg = {k: round(v / max(recorded, 1), 1) for k, v in total.items()}
    days_on_target = 0
    for r in data:
        cal = num(r["calories"])
        if abs(cal - targets["calories"]) <= targets["calories"] * 0.15:
            days_on_target += 1
    score = 100
    if recorded:
        if avg["calories"] > targets["calories"] * 1.15:
            score -= 18
        elif avg["calories"] < targets["calories"] * 0.75:
            score -= 12
        if avg["protein"] < targets.get("protein", 60) * 0.8:
            score -= 12
        if avg["fiber"] < 25 * 0.7:
            score -= 8
        if avg["sodium"] > 2200:
            score -= 8
        if recorded < days * 0.6:
            score -= 8
    score = max(45, min(score, 100))
    tips = []
    if not recorded:
        tips.append("这段时间还没有饮食记录，先连续记 3 天，报告才有参考价值。")
    else:
        if avg["protein"] < targets.get("protein", 60) * 0.8:
            tips.append("蛋白质偏低，可以在午晚餐各加一份鸡蛋、鸡胸肉或豆制品。")
        if avg["fiber"] < 25 * 0.7:
            tips.append("膳食纤维不足，建议每天加一份绿叶菜或水果。")
        if avg["sodium"] > 2200:
            tips.append("钠摄入偏高，少选卤味、腌菜和重口汤底。")
        if avg["calories"] > targets["calories"] * 1.15:
            tips.append("平均热量超过目标，晚餐主食可减到半份。")
        if not tips:
            tips.append("整体很稳，保持现在的搭配和记录习惯就好。")
    return {
        "start": start, "end": end, "days": days, "recordedDays": recorded,
        "targets": targets, "total": total, "average": avg,
        "daysOnTarget": days_on_target, "score": score, "tips": tips,
        "daily": [{"date": r["meal_date"], "calories": round(num(r["calories"])),
                   "protein": round(num(r["protein"]), 1), "meals": r["meals"]} for r in data],
    }


@router.get("/daily")
def daily(user_id: int = Depends(current_user_id)):
    """日报：统计区间为 1 天。"""
    # 方法：日报聚合：当日摄入按九项营养素与目标比对，算完成度与建议文案。
    return {"data": _汇总(user_id, 1)}


@router.get("/weekly")
def weekly(user_id: int = Depends(current_user_id)):
    """周报：统计区间为 7 天。"""
    # 方法：周报聚合：按日 GROUP BY 汇总后再算均值与趋势。
    return {"data": _汇总(user_id, 7)}


@router.get("/monthly")
def monthly(user_id: int = Depends(current_user_id)):
    """月报：统计区间为 30 天。"""
    # 方法：月报聚合：同周报口径放大到自然月，附达成天数。
    return {"data": _汇总(user_id, 30)}


@router.get("/share-text")
def share_text(period: str = "weekly", user_id: int = Depends(current_user_id)):
    """生成可分享的一句话文案：按 period（daily/weekly/monthly）取对应区间，把记录天数、日均热量、蛋白和健康分拼成一段中文，前端直接拿去发社区或复制。"""
    # 方法：分享文案：按报告结论拼一段可转发的文字，不落库。
    days = 30 if period == "monthly" else (1 if period == "daily" else 7)
    data = _汇总(user_id, days)
    label = "月" if days == 30 else ("日" if days == 1 else "周")
    text = (f"我的校园食堂营养{label}报：{data['recordedDays']}/{days} 天有记录，"
            f"平均 {data['average']['calories']} 千卡，蛋白质 {data['average']['protein']}g，"
            f"健康分 {data['score']}。")
    return {"data": {"text": text, "score": data["score"], "period": period}}

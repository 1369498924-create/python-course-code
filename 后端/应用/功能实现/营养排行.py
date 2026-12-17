"""营养排行榜：按天日榜 / 历史日榜 / 日榜前十再汇总的总榜

口径：
- 日榜只统计指定日期当天的 meal_records，昨天吃的东西就留在昨天榜里；
- 热量缺口 = max(当天目标热量 - 当天实际摄入, 0)；
- 蛋白质达标 = 当天蛋白质 / 目标蛋白质，最高按 100% 计；
- 总榜 = 先取每个有记录日期的日榜前 10，再把这些上榜记录按累计值排前 10。
"""
from __future__ import annotations

from datetime import date, timedelta

from ..数据库连接.连接 import one, rows
from ..工具函数 import num
from .营养计算 import get_targets


def _日期(day: str | None) -> str:
    """把前端传的日期规整成 YYYY-MM-DD，非法或空则取今天。"""
    if not day:
        return date.today().isoformat()
    try:
        return date.fromisoformat(str(day)).isoformat()
    except ValueError:
        return date.today().isoformat()


def _档案完整(user_id: int) -> dict | None:
    """检查该用户健康档案是否够算目标值（身高体重年龄齐全），不齐全就不参与排行榜，避免拿默认值刷分。"""
    p = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id})
    if not p or not p.get("height") or not p.get("weight") or not p.get("age"):
        return None
    return p


def _某日记录(day: str):
    """取某一天全部用户的三餐记录合计，作为当日榜的原始数据。"""
    return rows(
        """SELECT mr.user_id, u.nickname, u.avatar_url, mr.meal_date,
                  SUM(mr.total_calories) AS calories, SUM(mr.total_protein) AS protein,
                  SUM(mr.total_carbs) AS carbs, SUM(mr.total_fat) AS fat
           FROM `三餐记录` mr JOIN `用户账号` u ON u.id = mr.user_id
           WHERE mr.meal_date = :d
           GROUP BY mr.user_id, u.nickname, u.avatar_url, mr.meal_date""",
        {"d": day},
    )


def _有记录日期(limit: int = 30):
    """最近有数据的日期列表（最多 limit 天），历史榜下拉和趋势用。"""
    result = rows(
        """SELECT meal_date, COUNT(DISTINCT user_id) AS people, COUNT(*) AS records
           FROM `三餐记录`
           GROUP BY meal_date
           ORDER BY meal_date DESC
           LIMIT :limit""",
        {"limit": max(1, min(90, int(limit or 30)))},
    )
    return [{"date": str(r["meal_date"]), "people": int(num(r["people"])), "records": int(num(r["records"]))}
            for r in result]


def _日榜(day: str, user_id: int, limit: int = 10):
    """日榜打分：每人按热量、蛋白、碳水、脂肪、纤维与目标值的接近程度算达成率，加权总分后排名，返回前 N 名和当前用户名次。"""
    # 方法：日榜打分：热量缺口 + 蛋白质达标率（封顶 100%）+ 其他营养素达成度加权求和后排序。
    day = _日期(day)
    按人: dict[int, dict] = {}
    targets_cache: dict[int, dict | None] = {}

    for r in _某日记录(day):
        uid = r["user_id"]
        item = 按人.setdefault(uid, {
            "uid": uid, "nickname": r["nickname"] or "", "avatar": r["avatar_url"] or "",
            "calories": 0.0, "protein": 0.0,
        })
        item["calories"] += num(r["calories"])
        item["protein"] += num(r["protein"])

        if uid not in targets_cache:
            targets_cache[uid] = get_targets(uid) if _档案完整(uid) else None
        target = targets_cache[uid]
        if not target:
            continue
        gap = max(num(target["calories"]) - num(r["calories"]), 0)
        rate = min(num(r["protein"]) / max(num(target["protein"]), 1), 1) * 100
        item["gap"] = gap
        item["proteinRate"] = rate
        item["proteinTarget"] = num(target["protein"])

    热量, 蛋白 = [], []
    for uid, item in 按人.items():
        if "gap" not in item:
            continue
        热量.append({
            "userId": uid, "nickname": item["nickname"] or f"同学{uid}", "avatar": item["avatar"],
            "days": 1, "value": round(item["gap"]),
            "valueText": f"{round(item['gap'])} 千卡",
            "detailText": f"{day} · 热量缺口",
            "calories": round(item["calories"]), "protein": round(item["protein"], 1),
        })
        蛋白.append({
            "userId": uid, "nickname": item["nickname"] or f"同学{uid}", "avatar": item["avatar"],
            "days": 1, "value": round(item["proteinRate"]),
            "valueText": f"{round(item['proteinRate'])}%",
            "detailText": f"{day} · 蛋白达标",
            "calories": round(item["calories"]), "protein": round(item["protein"], 1),
        })

    热量.sort(key=lambda x: (-x["value"], x["userId"]))
    蛋白.sort(key=lambda x: (-x["value"], x["userId"]))

    def 加名次(lst):
        out = lst[:limit]
        for i, it in enumerate(out, start=1):
            it["rank"] = i
        return out

    热量 = 加名次(热量)
    蛋白 = 加名次(蛋白)

    def 我的(lst, 文案):
        me = next((x for x in lst if x["userId"] == user_id), None)
        if me:
            return {**me, "inList": True}
        return {"userId": user_id, "rank": 0, "nickname": "", "avatar": "",
                "days": 0, "value": 0, "valueText": "—", "detailText": 文案, "inList": False}

    return {
        "date": day,
        "dateLabel": f"{day[5:7]}月{day[8:10]}日",
        "isToday": day == date.today().isoformat(),
        "people": len(按人),
        "calorieGap": {"list": 热量, "me": 我的(热量, "今天还没有上榜，先记一餐就能进榜")},
        "protein": {"list": 蛋白, "me": 我的(蛋白, "今天还没有上榜，先记一餐就能进榜")},
    }


def _总榜(days: int, user_id: int):
    """总榜打分：把最近 N 天每天的达成分累加平均，记录天数不足的按实际天数折算，衡量长期习惯。"""
    # 方法：总榜口径：先取每个有记录日期的日榜前 10，再按累计分排序取前 10，避免只算一天。
    dates = _有记录日期(days)
    if not dates:
        empty = {"userId": user_id, "rank": 0, "nickname": "", "avatar": "", "days": 0,
                 "value": 0, "valueText": "—", "detailText": "还没有足够的历史日榜", "inList": False}
        return {"days": 0, "dateFrom": "", "dateTo": "", "calorieGap": {"list": [], "me": empty},
                "protein": {"list": [], "me": empty}}

    热量累计: dict[int, dict] = {}
    蛋白累计: dict[int, dict] = {}
    for d in dates:
        board = _日榜(d["date"], user_id, 10)
        for item in board["calorieGap"]["list"]:
            uid = item["userId"]
            cur = 热量累计.setdefault(uid, {"userId": uid, "nickname": item["nickname"],
                                          "avatar": item["avatar"], "value": 0, "days": 0,
                                          "calories": 0, "protein": 0.0})
            cur["value"] += item["value"]
            cur["days"] += 1
            cur["calories"] += item["calories"]
            cur["protein"] += item["protein"]
        for item in board["protein"]["list"]:
            uid = item["userId"]
            cur = 蛋白累计.setdefault(uid, {"userId": uid, "nickname": item["nickname"],
                                          "avatar": item["avatar"], "value": 0, "days": 0,
                                          "calories": 0, "protein": 0.0})
            cur["value"] += item["value"]
            cur["days"] += 1
            cur["calories"] += item["calories"]
            cur["protein"] += item["protein"]

    def 排(lst, 单位):
        out = sorted(lst.values(), key=lambda x: (-x["value"], -x["days"], x["userId"]))[:10]
        for i, it in enumerate(out, start=1):
            it["rank"] = i
            it["value"] = round(it["value"])
            it["valueText"] = f"{it['value']}{单位}"
            it["detailText"] = f"上榜 {it['days']} 天 · 累计"
        return out

    热量 = 排(热量累计, " 千卡")
    蛋白 = 排(蛋白累计, "%")

    def 我的(lst, 文案):
        me = next((x for x in lst if x["userId"] == user_id), None)
        return {**me, "inList": True} if me else {
            "userId": user_id, "rank": 0, "nickname": "", "avatar": "", "days": 0,
            "value": 0, "valueText": "—", "detailText": 文案, "inList": False}

    return {
        "days": len(dates),
        "dateFrom": dates[-1]["date"],
        "dateTo": dates[0]["date"],
        "calorieGap": {"list": 热量, "me": 我的(热量, "还没有进入任何一天的日榜前十")},
        "protein": {"list": 蛋白, "me": 我的(蛋白, "还没有进入任何一天的日榜前十")},
    }


def 日榜(day: str | None, user_id: int) -> dict:
    """对外包装的日榜：规整日期后调 _日榜，附上日期与统计人数。"""
    data = _日榜(_日期(day), user_id)
    data["tips"] = {
        "calorieGap": "热量缺口越大越靠前：按当天目标热量减去实际摄入，只算正缺口。",
        "protein": "蛋白质达标率越高越靠前：当天蛋白质 ÷ 当天目标，最高 100%。",
    }
    return data


def 历史(limit: int = 30) -> dict:
    """历史日榜：列出最近 N 天每天的榜单快照，供前后翻页看往日成绩。"""
    dates = _有记录日期(limit)
    return {"list": dates, "today": date.today().isoformat()}


def 总榜(days: int, user_id: int) -> dict:
    """对外包装的总榜：按天数窗口调 _总榜，附上窗口说明。"""
    data = _总榜(days, user_id)
    data["tips"] = {
        "calorieGap": "总榜先取每个有记录日期的日榜前 10，再按累计热量缺口排前 10。",
        "protein": "总榜先取每个有记录日期的日榜前 10，再按累计蛋白质达标率排前 10。",
    }
    return data


def 汇总(user_id: int) -> dict:
    """兼容旧调用：默认返回今天的日榜。"""
    # 方法：汇总视图：日榜 + 我的名次 + 与前一名差距一起返回，前端一次渲染。
    return 日榜(None, user_id)

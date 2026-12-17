"""季节推荐：按当季食材、当前天气、温度和健康档案挑菜。"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query

from ..数据库连接.连接 import execute, one, rows
from ..安全 import optional_user_id
from ..工具函数 import num, parse_tags
from ..功能实现 import 健康限制
from ..功能实现.季节 import 季节信息
from .菜品查询接口 import to_item

router = APIRouter(prefix="/api/seasonal", tags=["seasonal"])

# 秋日润燥小食堂的四道菜必须来自总菜单 dishes；缺了就补进总菜单，不再单独维护一套假菜单
秋日润燥菜品 = [
    {
        "name": "丰水梨", "category": "水果", "canteen": "二食堂", "kind": "水果",
        "calories": 85, "protein": 0, "carbs": 20, "fat": 0, "fiber": 3.2,
        "price": 6, "vitamin_a": 5, "vitamin_c": 8, "calcium": 10, "iron": 0.3,
        "sodium": 1, "potassium": 300, "magnesium": 40, "recommendation_score": 84,
        "tags": '["维生素", "膳食纤维", "秋日润燥"]', "nutri_tags": "维生素,膳食纤维",
        "special_tags": '["清真", "素食", "低糖", "低脂", "低钠", "高纤维", "痛风友好", "术后清淡"]',
        "pinyin": "fengshuili", "pinyin_initials": "fsl", "image_url": "/food_images/dish_0482.jpg",
    },
    {
        "name": "库尔勒香梨", "category": "水果", "canteen": "二食堂", "kind": "水果",
        "calories": 88, "protein": 0, "carbs": 17, "fat": 0, "fiber": 3.3,
        "price": 5.5, "vitamin_a": 5, "vitamin_c": 8, "calcium": 10, "iron": 0.3,
        "sodium": 1, "potassium": 300, "magnesium": 40, "recommendation_score": 83,
        "tags": '["维生素", "膳食纤维", "秋日润燥"]', "nutri_tags": "维生素,膳食纤维",
        "special_tags": '["清真", "素食", "低糖", "低脂", "低钠", "高纤维", "痛风友好", "术后清淡"]',
        "pinyin": "kuerleixiangli", "pinyin_initials": "kelxl", "image_url": "/food_images/dish_0481.jpg",
    },
    {
        "name": "烤南瓜", "category": "素菜", "canteen": "二食堂", "kind": "蔬果",
        "calories": 164, "protein": 6, "carbs": 18, "fat": 3, "fiber": 4,
        "price": 7, "vitamin_a": 180, "vitamin_c": 25, "calcium": 60, "iron": 2,
        "sodium": 300, "potassium": 100, "magnesium": 20, "recommendation_score": 90,
        "tags": '["膳食纤维", "维生素", "秋日润燥"]', "nutri_tags": "膳食纤维,维生素",
        "special_tags": '["清真", "素食", "低脂", "低钠", "高纤维", "痛风友好"]',
        "pinyin": "kaonangua", "pinyin_initials": "kng", "image_url": "/food_images/dish_0847.jpg",
    },
    {
        "name": "南瓜小米粥", "category": "汤品", "canteen": "二食堂", "kind": "粥类",
        "calories": 100, "protein": 2.5, "carbs": 20, "fat": 0.8, "fiber": 1.5,
        "price": 3, "vitamin_a": 70, "vitamin_c": 8, "calcium": 55, "iron": 1,
        "sodium": 480, "potassium": 100, "magnesium": 15, "recommendation_score": 86,
        "tags": '["低卡", "养胃", "秋日润燥"]', "nutri_tags": "维生素,膳食纤维",
        "special_tags": '["清真", "低脂", "低钠", "痛风友好", "术后清淡", "软食"]',
        "pinyin": "nanguaxiaomizhou", "pinyin_initials": "ngxmz", "image_url": "/food_images/dish_0107.jpg",
    },
]


def _确保秋日润燥菜品() -> None:
    """总菜单缺哪道就补哪道；已有但没图的也补上，保证季节小食堂和食堂菜单是同一份数据。"""
    for d in 秋日润燥菜品:
        已有 = one("SELECT id, image_url FROM `菜品` WHERE name = :n", {"n": d["name"]})
        if 已有:
            if not (已有.get("image_url") or "").strip():
                execute(
                    "UPDATE `菜品` SET image_url = :img WHERE id = :id",
                    {"img": d["image_url"], "id": 已有["id"]},
                )
            continue
        execute(
            "INSERT INTO `菜品` "
            "(name, category, canteen, calories, protein, carbs, fat, fiber, price, tags, "
            " recommendation_score, vitamin_a, vitamin_c, calcium, iron, sodium, kind, nutri_tags, "
            " allergens, special_tags, pinyin, pinyin_initials, image_url) "
            "VALUES (:name, :category, :canteen, :calories, :protein, :carbs, :fat, :fiber, :price, :tags, "
            " :recommendation_score, :vitamin_a, :vitamin_c, :calcium, :iron, :sodium, :kind, :nutri_tags, "
            " '[]', :special_tags, :pinyin, :pinyin_initials, :image_url)",
            d,
        )

季节关键词 = {
    "spring": [("春笋", 16), ("荠菜", 14), ("菠菜", 10), ("韭菜", 10), ("豌豆", 9),
               ("芹菜", 7), ("青菜", 6), ("草莓", 9), ("樱桃", 7), ("豆腐", 3), ("蛋", 2)],
    "summer": [("苦瓜", 12), ("冬瓜", 11), ("黄瓜", 9), ("绿豆", 10), ("西瓜", 9),
               ("凉面", 9), ("凉皮", 8), ("番茄", 6), ("酸", 5), ("粥", 4), ("汤", 3)],
    "autumn": [("南瓜", 12), ("莲藕", 12), ("藕", 10), ("山药", 10), ("银耳", 11),
               ("百合", 9), ("栗", 8), ("梨", 9), ("苹果", 5), ("红薯", 7),
               ("菌", 7), ("菇", 6), ("萝卜", 7), ("粥", 5)],
    "winter": [("羊肉", 12), ("牛肉", 9), ("萝卜", 9), ("白菜", 8), ("火锅", 10),
               ("姜", 7), ("红枣", 8), ("桂圆", 7), ("粥", 8), ("汤", 8),
               ("鸡", 4), ("热", 4)],
}

雨天 = {"rain", "heavy-rain", "drizzle", "thunder", "snow", "sleet"}
雪天 = {"snow", "sleet"}
冷天 = 12
热天 = 28
季节代表月 = {"spring": 4, "summer": 7, "autumn": 10, "winter": 1}


def _菜品表情(d: dict) -> str:
    """按菜名关键词和分类给一个 emoji，纯展示用：鱼、鸡鸭、牛羊猪、蛋、汤、水果、主食、甜品、饮品、素菜、小吃各有一档。"""
    name = d.get("name") or ""
    category = d.get("category") or ""
    if "鱼" in name:
        return "🐟"
    if "鸡" in name or "鸭" in name:
        return "🍗"
    if "牛" in name or "羊" in name or "肉" in name:
        return "🥩"
    if "蛋" in name:
        return "🥚"
    if category == "汤品" or "汤" in name:
        return "🍲"
    if category == "水果":
        return "🍐" if ("梨" in name or "苹果" in name) else "🍎"
    if category == "主食" or "饭" in name or "面" in name:
        return "🍚"
    if category == "甜品":
        return "🍮"
    if category == "饮品":
        return "🥤"
    if category == "素菜":
        return "🥬"
    if category == "小吃":
        return "🥟"
    return "🍽️"


def _评分(d: dict, season: str, weather: str, temperature: float | None) -> tuple[float, list[str]]:
    """季节推荐打分：基础分取菜品推荐度除以 10，再叠加当季关键词加分（命中即止，只加一次）、雨雪天推汤粥、雾霾天小幅推汤粥、低温推热食和高热量、高温推清爽并压低油炸高脂，返回总分和给用户看的推荐理由。"""
    name = d.get("name") or ""
    category = d.get("category") or ""
    tags = set(parse_tags(d.get("tags"))) | set(parse_tags(d.get("nutri_tags")))
    score = num(d.get("recommendation_score")) / 10
    reasons: list[str] = []

    for word, bonus in 季节关键词.get(season, []):
        if word and word in name:
            # 凤梨不是梨，避免“当季梨”的误判
            if word == "梨" and "凤梨" in name:
                continue
            score += bonus
            reasons.append(f"当季{word}")
            break

    if weather in 雨天 and (category == "汤品" or "汤" in name or "粥" in name):
        score += 14
        reasons.append("雪天暖胃" if weather in 雪天 else "雨天暖胃")
    if weather in ("fog", "dust") and (category == "汤品" or "粥" in name):
        score += 5
    if temperature is not None:
        if temperature <= 冷天:
            if category == "汤品" or "汤" in name or "粥" in name:
                score += 10
                reasons.append("降温暖身")
            if num(d.get("calories")) >= 300:
                score += 5
        elif temperature >= 热天:
            if category in ("素菜", "水果", "饮品"):
                score += 9
                reasons.append("清爽不腻")
            if any(w in name for w in ("凉", "酸", "瓜")):
                score += 5
            if "高脂" in tags or "油炸" in tags:
                score -= 16

    if category == "水果" and season in ("summer", "autumn"):
        score += 4
    if "高脂" in tags and weather in 雨天:
        score -= 3
    return score, reasons


@router.get("/recommendations")
def seasonal_recommendations(
    season: str = Query("", max_length=12),
    weather: str = Query("", max_length=20),
    temperature: float | None = Query(None, ge=-40, le=60),
    limit: int = Query(8, ge=4, le=12),
    exclude: str = Query("", max_length=120),
    user_id: Optional[int] = Depends(optional_user_id),
):
    """季节推荐主入口：先定季节（前端传的合法值优先，否则按当前月份），有健康档案限制时先过滤掉不能吃的菜并计数，再对每道菜打分排序，按分类最多 2 道、按理由最多 2 道保证搭配多样性，不足 limit 时用剩余候选补齐，最后按天气/温度/季节生成清单标题。"""
    # 方法：季节推荐打分：季节适配 + 天气适配 + 温度适配 + 营养标签加权，排序取前 N 条并给推荐理由。
    now = datetime.now()
    current_season = 季节信息(now.month)["season"]
    season = season if season in ("spring", "summer", "autumn", "winter") else current_season
    season_month = now.month if season == current_season else 季节代表月.get(season, now.month)
    season_info = 季节信息(season_month)
    weather = (weather or "").lower()

    if season == "autumn":
        _确保秋日润燥菜品()

    profile = (one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id}) or {}) if user_id else {}
    ctx = 健康限制.规则(profile)
    strict = bool(ctx.get("hasRestrictions"))
    excluded = {int(x) for x in exclude.split(",") if x.strip().isdigit()}

    ranked = []
    hidden = 0
    for d in rows("SELECT * FROM `菜品` WHERE 1 = 1"):
        if strict:
            ok, bonus, notes, reason = 健康限制.评估菜(d, ctx)
            if not ok:
                hidden += 1
                continue
        else:
            bonus = 0
        score, reasons = _评分(d, season, weather, temperature)
        score += bonus
        ranked.append((score, reasons, d))
    ranked.sort(key=lambda x: (-x[0], num(x[2].get("price")), x[2]["id"]))

    candidates = [x for x in ranked if x[2]["id"] not in excluded]
    if len(candidates) < 4:
        candidates = ranked

    picked = []
    category_count: dict[str, int] = {}
    reason_count: dict[str, int] = {}
    for score, reasons, d in candidates:
        category = d.get("category") or "其他"
        if category_count.get(category, 0) >= 2:
            continue
        reason_key = reasons[0] if reasons else "今日推荐"
        if reason_count.get(reason_key, 0) >= 2:
            continue
        item = to_item(d)
        item.update({
            "emoji": _菜品表情(d),
            "reason": reason_key,
            "seasonScore": round(score, 1),
        })
        picked.append(item)
        category_count[category] = category_count.get(category, 0) + 1
        reason_count[reason_key] = reason_count.get(reason_key, 0) + 1
        if len(picked) >= limit:
            break

    if len(picked) < limit:
        existing = {x["id"] for x in picked}
        for score, reasons, d in candidates:
            if d["id"] in existing:
                continue
            item = to_item(d)
            item.update({
                "emoji": _菜品表情(d),
                "reason": reasons[0] if reasons else "换换口味",
                "seasonScore": round(score, 1),
            })
            picked.append(item)
            if len(picked) >= limit:
                break

    if weather in 雪天:
        title = "雪天暖胃清单"
    elif weather in 雨天:
        title = "雨天暖胃清单"
    elif temperature is not None and temperature <= 冷天:
        title = "降温了，吃点热的"
    elif temperature is not None and temperature >= 热天:
        title = "热天清爽清单"
    else:
        title = {
            "spring": "春日鲜味清单",
            "summer": "夏日轻盈清单",
            "autumn": "秋日润燥小食堂",
            "winter": "冬日暖身清单",
        }[season]

    advice = "按当季食材和今天的天气挑的"
    if strict:
        advice += "，已避开你的饮食限制"
    return {
        "data": {
            "season": season,
            "seasonName": season_info["seasonName"],
            "seasonEmoji": season_info["seasonEmoji"],
            "title": title,
            "advice": advice,
            "weather": weather,
            "temperature": temperature,
            "restrictionsApplied": strict,
            "hiddenCount": hidden,
            "items": picked,
        }
    }

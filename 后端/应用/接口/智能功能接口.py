"""智能问答：自然语言处理（意图 + 实体）→ 取真实数据 → 大模型润色（没配 Key 用模板回复）"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..数据库连接.连接 import one, rows
from ..安全 import current_user_id
from ..功能实现 import 大模型问答, 自然语言处理, 图像识别
from ..功能实现.运动消耗 import build_overview
from ..功能实现.营养计算 import get_targets
from ..功能实现.个性化推荐 import recommend
from ..工具函数 import num, today_str

router = APIRouter(prefix="/api/ai", tags=["ai"])


class ChatBody(BaseModel):
    message: str = ""


NUTRIENT_LABEL = {
    "calories": "热量", "protein": "蛋白质", "carbs": "碳水", "fat": "脂肪",
    "fiber": "膳食纤维", "vitaminA": "维生素A", "vitaminC": "维生素C",
    "calcium": "钙", "iron": "铁", "sodium": "钠",
}
UNIT = {
    "calories": "千卡", "protein": "g", "carbs": "g", "fat": "g", "fiber": "g",
    "vitaminA": "μg", "vitaminC": "mg", "calcium": "mg", "iron": "mg", "sodium": "mg",
}


def _today_intake(user_id: int) -> dict:
    data = rows(
        """SELECT total_calories, total_protein, total_carbs, total_fat, total_fiber,
                  total_vitamin_a, total_vitamin_c, total_calcium, total_iron, total_sodium
           FROM meal_records WHERE user_id = :uid AND meal_date = :d""",
        {"uid": user_id, "d": today_str()},
    )
    keys = ["calories", "protein", "carbs", "fat", "fiber", "vitaminA", "vitaminC", "calcium", "iron", "sodium"]
    cols = ["total_calories", "total_protein", "total_carbs", "total_fat", "total_fiber",
            "total_vitamin_a", "total_vitamin_c", "total_calcium", "total_iron", "total_sodium"]
    out = {}
    for key, col in zip(keys, cols):
        out[key] = round(sum(num(r[col]) for r in data), 1)
    out["mealCount"] = len(data)
    return out


def _facts(user_id: int, parsed: dict, intake: dict, targets: dict, reco: dict | None) -> str:
    lines = [f"今天（{today_str()}）该用户共记录 {intake['mealCount']} 餐"]
    for key in ["calories", "protein", "carbs", "fat", "fiber", "calcium", "iron", "vitaminC", "sodium"]:
        lines.append(f"- {NUTRIENT_LABEL[key]}：摄入 {intake[key]}{UNIT[key]} / 目标 {targets[key]}{UNIT[key]}")
    lines.append(f"- 剩余热量额度：{max(round(targets['calories'] - intake['calories']), 0)} 千卡")

    ex = build_overview(user_id)
    lines.append(f"- 今日运动消耗 {ex['burned']} 千卡，超出目标 {ex['surplus']} 千卡")
    if ex["surplus"] > 0 and ex["groups"]:
        plans = ex["groups"][0]["plans"][:2]
        for p in plans:
            lines.append(f"  · 想抵掉超标，{p['name']}需要 {p['unitsNeeded']} {p['inputUnit']}")

    if reco and reco.get("recommendedDishes"):
        names = "、".join(f"{d['name']}({d['calories']}千卡)" for d in reco["recommendedDishes"][:3])
        lines.append(f"- 当前推荐：{names}")

    if parsed["dishes"]:
        for name in parsed["dishes"][:3]:
            d = one("SELECT name, calories, protein, fat, carbs, sodium FROM dishes WHERE name = :n", {"n": name})
            if d:
                lines.append(f"- 菜品「{d['name']}」：{d['calories']}千卡，蛋白 {num(d['protein'])}g，"
                             f"脂肪 {num(d['fat'])}g，钠 {num(d['sodium'])}mg")
    return "\n".join(lines)


def _template_answer(user_id: int, parsed: dict, intake: dict, targets: dict, reco: dict) -> str:
    """没有大模型时的模板回复：所有数字都来自数据库，不是编的"""
    intent = parsed["primaryIntent"]
    cal, target = intake["calories"], targets["calories"]
    remaining = max(round(target - cal), 0)

    if intent == "over_limit":
        if cal > target:
            return (f"今天已摄入 {round(cal)} 千卡，超过目标 {target} 千卡约 {round(cal - target)} 千卡。"
                    f"建议下一餐只打一荤一素，别再加油炸和含糖饮料；想运动抵掉可以打开「运动消耗」页看具体要跑多久。")
        return f"今天摄入 {round(cal)} 千卡，目标 {target} 千卡，还没超标，还剩约 {remaining} 千卡额度。"

    if intent == "intake":
        part = f"今天共 {intake['mealCount']} 餐，摄入 {round(cal)} 千卡（目标 {target} 千卡），还剩 {remaining} 千卡。"
        part += (f"蛋白质 {intake['protein']:.1f}g / {targets['protein']}g，"
                 f"膳食纤维 {intake['fiber']:.1f}g / {targets['fiber']}g，"
                 f"钠 {intake['sodium']:.0f}mg / {targets['sodium']}mg。")
        if intake["sodium"] > targets["sodium"]:
            part += "钠已经超标，接下来别碰卤味、咸菜和汤底。"
        elif intake["fiber"] < targets["fiber"] * 0.5:
            part += "纤维偏低，加一份绿叶菜或一份水果最省事。"
        return part

    if intent == "recommend":
        picks = reco["recommendedDishes"][:3]
        if not picks:
            return "菜品库还没数据，先在「食堂」页看看有哪些菜。"
        text = "按你今天缺的营养和口味，推荐："
        text += "；".join(f"{d['name']}（{d['calories']}千卡）" for d in picks)
        text += f"。今天还剩 {remaining} 千卡额度，一荤一素一主食刚好。"
        return text

    if intent == "gap":
        gaps = reco.get("gaps", [])
        top = gaps[:2] if gaps else []
        if not top:
            return "今天各项营养基本都够了，保持这个搭配就行。"
        label = "、".join(f"{g['label']}还差 {g['gap']}{g['unit']}" for g in top)
        text = f"今天缺口最大的是 {label}。建议加一份深色蔬菜或一份豆制品，比吃补剂更划算。"
        if reco.get("sodiumOver", 0) > 0:
            text += f"另外钠已经超出 {reco['sodiumOver']}mg，这几天少吃卤味和咸菜。"
        return text

    if intent == "dish_info":
        parts = []
        for name in parsed["dishes"][:3]:
            d = one("""SELECT name, calories, protein, carbs, fat, fiber, sodium, kind
                       FROM dishes WHERE name = :n""", {"n": name})
            if not d:
                continue
            parts.append(
                f"{d['name']}：{d['calories']} 千卡，蛋白质 {num(d['protein']):.1f}g、"
                f"碳水 {num(d['carbs']):.1f}g、脂肪 {num(d['fat']):.1f}g、"
                f"钠 {num(d['sodium']):.0f}mg，属于「{d['kind'] or '其他'}」类。"
            )
        if parts:
            return "；".join(parts) + " 想吃的话建议配一份绿叶菜平衡一下。"
        return "这个菜名我在菜品库里没找到，换个说法或者直接去「食堂」页看看。"

    if intent == "exercise":
        ex = build_overview(user_id)
        if ex["surplus"] <= 0:
            return f"今天没有超标，还差 {ex['remaining']} 千卡才到目标，不用额外运动。"
        plans = ex["groups"][0]["plans"][:2] if ex["groups"] else []
        detail = "；".join(f"{p['name']} {p['unitsNeeded']} {p['inputUnit']}" for p in plans)
        return (f"今天超过目标 {ex['surplus']} 千卡。按你现在的强度参数，{detail} 就能抵掉。"
                f"具体换算在「运动消耗」页，参数可以自己改。")

    if intent == "assessment":
        return ("「健康评测」里有饮食健康、营养均衡、血糖、血压、血脂、尿酸 6 个方向，"
                "每个 6 道题，答完会出雷达图和问题分析，比看单个数字更清楚。")

    return (f"今天摄入 {round(cal)} 千卡，剩 {remaining} 千卡额度。"
            f"想具体知道吃了什么、缺什么，可以直接问「我今天吃了多少」「晚饭吃什么」这类问题。")


@router.get("/status")
def status():
    return {
        "data": {
            "llm": 大模型问答.info(),
            "vision": 图像识别.status(),
            "nlp": {"engine": "jieba", "intents": [x[0] for x in 自然语言处理.INTENT_RULES]},
        }
    }


@router.post("/chat")
def chat(body: ChatBody, user_id: int = Depends(current_user_id)):
    message = (body.message or "").strip()
    if not message:
        return {"data": {"answer": "想问什么就直接说，比如「今天吃了多少」「晚饭吃什么」。", "intent": "chat", "source": "rule"}}

    parsed = 自然语言处理.parse(message)
    intake = _today_intake(user_id)
    targets = get_targets(user_id)
    reco = recommend(user_id) if parsed["primaryIntent"] in ("recommend", "gap", "over_limit") else None

    facts = _facts(user_id, parsed, intake, targets, reco)
    answer = 大模型问答.chat(message, facts)
    if answer:
        source = "llm"
    else:
        source = "rule"
        answer = _template_answer(user_id, parsed, intake, targets, reco or {"recommendedDishes": []})

    return {
        "data": {
            "answer": answer,
            "source": source,
            "provider": 大模型问答.provider(),
            "providerName": 大模型问答.provider_name(),
            "intent": parsed["primaryIntent"],
            "intents": parsed["intents"],
            "entities": {"dishes": parsed["dishes"], "nutrients": parsed["nutrients"],
                         "amounts": parsed["amounts"]},
            "tokens": parsed["tokens"],
            "facts": facts,
        }
    }

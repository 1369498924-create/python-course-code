"""智能问答：自然语言处理（意图 + 实体）→ 取真实数据 → 大模型润色（没配 Key 用模板回复）"""
import random
import re
import time

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..数据库连接.连接 import execute, one, rows
from ..安全 import current_user_id
from ..功能实现 import 大模型问答, 自然语言处理, 图像识别, 知识检索, 日常问答
from ..功能实现.份量估算 import 标准份克, 换算, 份量选项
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


def _today_intake(user_id: int, day: str | None = None) -> dict:
    """day 不传就是今天；问「昨天吃了多少」时传昨天的日期。"""
    data = rows(
        """SELECT total_calories, total_protein, total_carbs, total_fat, total_fiber,
                  total_vitamin_a, total_vitamin_c, total_calcium, total_iron, total_sodium
           FROM `三餐记录` WHERE user_id = :uid AND meal_date = :d""",
        {"uid": user_id, "d": day or today_str()},
    )
    keys = ["calories", "protein", "carbs", "fat", "fiber", "vitaminA", "vitaminC", "calcium", "iron", "sodium"]
    cols = ["total_calories", "total_protein", "total_carbs", "total_fat", "total_fiber",
            "total_vitamin_a", "total_vitamin_c", "total_calcium", "total_iron", "total_sodium"]
    out = {}
    for key, col in zip(keys, cols):
        out[key] = round(sum(num(r[col]) for r in data), 1)
    out["mealCount"] = len(data)
    return out


def _facts(user_id: int, parsed: dict, intake: dict, targets: dict, reco: dict | None,
           day_label: str = "今天", day: str | None = None) -> str:
    """按问题类型裁剪数据：问单菜/推荐时不再塞今日总量和超标，避免模型顺带说“钠超标”。"""
    # 方法：事实拼装：把今日摄入、目标、超标项拼成一段结构化事实文本，作为提示词依据，避免模型凭空编数字。
    intent = parsed.get("primaryIntent") or "other"
    lines: list[str] = []
    今日总量意图 = intent in {"over_limit", "intake", "gap", "exercise"}
    if day_label != "今天" and intent in {"intake", "over_limit", "gap"}:
        今日总量意图 = True

    if 今日总量意图:
        lines.append(f"{day_label}（{day or today_str()}）该用户共记录 {intake['mealCount']} 餐")
        for key in ["calories", "protein", "carbs", "fat", "fiber", "calcium", "iron", "vitaminC", "sodium"]:
            lines.append(f"- {NUTRIENT_LABEL[key]}：摄入 {intake[key]}{UNIT[key]} / 目标 {targets[key]}{UNIT[key]}")
        lines.append(f"- {day_label}已摄入 {round(intake['calories'])} 千卡，距目标 {targets['calories']} 千卡"
                     f"还能再吃约 {max(round(targets['calories'] - intake['calories']), 0)} 千卡（未超标就是「还剩」，不要说成超过）")

        ex = build_overview(user_id)
        lines.append(f"- 今日运动消耗 {ex['burned']} 千卡，超出目标 {ex['surplus']} 千卡")
        if ex["surplus"] > 0 and ex["groups"]:
            for p in ex["groups"][0]["plans"][:2]:
                lines.append(f"  · 想抵掉超标，{p['name']}需要 {p['unitsNeeded']} {p['inputUnit']}")

    if reco and reco.get("recommendedDishes"):
        # 只给「一份」的数。之前每 100 克和一份两个数一起给，模型会挑错那个，
        # 变成「牛肉面一份 460 千卡」（其实是每 100 克）。
        names = "、".join(
            f"{d['name']}(一份约{换算(num(d['calories']), 标准份克(d['name'], d.get('kind') or ''))}千卡)"
            for d in reco["recommendedDishes"][:3]
        )
        lines.append(f"- 当前推荐：{names}")
        if intent == "recommend":
            lines.append("- 本轮只回答这几道推荐菜本身，不要扩展成今日总量或超标结论")

    if parsed["dishes"]:
        for name in parsed["dishes"][:3]:
            d = one("SELECT name, kind, calories, protein, fat, carbs, sodium, price FROM `菜品` WHERE name = :n", {"n": name})
            if d:
                grams = 标准份克(d["name"], d.get("kind") or "")
                options = 份量选项(d["name"], d.get("kind") or "", d["calories"])
                option_text = ""
                if options:
                    option_text = "；可选 " + "、".join(
                        f"{o['label']}约{o['grams']}g（{o['calories']:.0f}千卡）" for o in options
                    )
                k = grams / 100.0
                price_text = f"食堂价 {num(d['price']):.1f} 元/份" if d.get("price") is not None else "价格未录入"
                lines.append(
                    f"- 菜品「{d['name']}」：{price_text}；常见一份约 {grams}g、{换算(d['calories'], grams)}千卡；"
                    f"这一份里蛋白约 {num(d['protein']) * k:.0f}g、脂肪约 {num(d['fat']) * k:.0f}g、"
                    f"碳水约 {num(d['carbs']) * k:.0f}g、钠约 {num(d['sodium']) * k:.0f}mg"
                    f"{option_text}"
                )
        if not 今日总量意图:
            lines.append("- 上面的热量和营养都是一份的数，回答时说「一份」，不要换算成每 100 克；"
                         "本轮只回答这道菜本身，禁止附加今日摄入、剩余额度、钠或热量是否超标")
    return "\n".join(lines)


def _template_answer(user_id: int, parsed: dict, intake: dict, targets: dict, reco: dict,
                     day_label: str = "今天", 点评: str | None = None) -> str:
    """没有大模型时的模板回复：所有数字都来自数据库，不是编的"""
    intent = parsed["primaryIntent"]
    cal, target = intake["calories"], targets["calories"]
    remaining = max(round(target - cal), 0)

    if intent == "over_limit":
        if cal > target:
            over = round(cal - target)
            return random.choice([
                f"{day_label} {round(cal)} 千卡，对着 {target} 的目标多了 {over} 千卡。下一餐一荤一素，别再加油炸和含糖饮料。",
                f"超了 {over} 千卡（{day_label} {round(cal)}）。想抵掉就去「运动消耗」页看看要跑多久。",
                f"{day_label}已经超 {over} 千卡了，晚上清淡点，饮料先停。",
            ])
        return random.choice([
            f"{day_label} {round(cal)} 千卡，离 {target} 还差 {remaining}，没超标。",
            f"没超，额度还剩 {remaining} 千卡，正常吃就行。",
            f"{day_label}吃得不算重，还剩 {remaining} 千卡的空间。",
        ])

    if intent == "intake":
        if intake["mealCount"] == 0:
            return random.choice([
                f"{day_label}还没有饮食记录，摄入 0 千卡。先补记一下，报告和推荐才会准。",
                f"记录是空的，{day_label} 0 千卡。把吃过的点一下记录，我再帮你看缺口。",
                f"{day_label}一条记录都没有，等于 0 千卡。别急着问缺什么，先记两笔。",
            ])
        base = random.choice([
            f"{day_label} {intake['mealCount']} 餐，{round(cal)} 千卡（目标 {target}），还剩 {remaining}。",
            f"目前 {round(cal)} 千卡，额度剩 {remaining}，一共 {intake['mealCount']} 餐。",
            f"{round(cal)} 千卡，占目标的 {round(cal / target * 100)}%，还能吃 {remaining}。",
        ])
        tail = (f"蛋白质 {intake['protein']:.1f}/{targets['protein']}g，"
                f"纤维 {intake['fiber']:.1f}/{targets['fiber']}g，"
                f"钠 {intake['sodium']:.0f}/{targets['sodium']}mg。")
        if intake["sodium"] > targets["sodium"]:
            tail += random.choice(["钠已经超了，接下来别碰卤味和咸菜。", "钠偏高，晚饭吃清淡点。"])
        elif intake["fiber"] < targets["fiber"] * 0.5:
            tail += random.choice(["纤维偏低，加份绿叶菜或水果最省事。", "纤维不够，明天早餐补个水果。"])
        return base + tail

    if intent == "recommend":
        picks = reco["recommendedDishes"][:3]
        if not picks:
            return "菜品库还没数据，先在「食堂」页看看有哪些菜。"
        body = "、".join(
            f"{d['name']}（每100克{d['calories']}千卡，一份约{d.get('servingGrams', 150)}g、{d.get('servingCalories', 0)}千卡）"
            for d in picks
        )
        return random.choice([
            f"按你今天的缺口，可以选 {body}。先这么配，分量到窗口看着点。",
            f"从食堂现有菜里挑，{body} 这几样比较稳。",
            f"今天缺的这几项，{body} 正好能补上。",
        ])

    if intent == "gap":
        gaps = reco.get("gaps", [])
        top = gaps[:2] if gaps else []
        if not top:
            return random.choice(["今天各项营养基本都够了，保持这个搭配就行。",
                                  "数据看下来没什么缺口，按现在这么吃挺好。"])
        label = "、".join(f"{g['label']}还差 {g['gap']}{g['unit']}" for g in top)
        text = random.choice([
            f"今天缺口最大的是 {label}。建议加一份深色蔬菜或一份豆制品，比吃补剂划算。",
            f"{label}，食堂里加个豆腐或者一份西兰花就能补回来。",
            f"看数据，{label}。先靠正常吃饭补，别急着买粉。",
        ])
        if reco.get("sodiumOver", 0) > 0:
            text += f"另外钠已经超出 {reco['sodiumOver']}mg，这几天少吃卤味和咸菜。"
        return text

    if intent == "dish_info":
        parts = []
        for name in parsed["dishes"][:3]:
            d = one("""SELECT name, calories, protein, carbs, fat, fiber, sodium, kind, price
                       FROM `菜品` WHERE name = :n""", {"n": name})
            if not d:
                continue
            grams = 标准份克(d["name"], d["kind"] or "")
            options = 份量选项(d["name"], d["kind"] or "", d["calories"])
            option_text = ""
            if options:
                option_text = "；可选 " + "、".join(
                    f"{o['label']}约{o['grams']}g（{o['calories']:.0f}千卡）" for o in options
                )
            price_text = f"食堂价 {num(d['price']):.1f} 元/份，" if d.get("price") is not None else "价格未录入，"
            k = grams / 100.0
            parts.append(
                f"{d['name']}：{price_text}一份约 {grams}g、{换算(d['calories'], grams)} 千卡{option_text}；"
                f"这一份里蛋白约 {num(d['protein']) * k:.0f}g、"
                f"碳水约 {num(d['carbs']) * k:.0f}g、脂肪约 {num(d['fat']) * k:.0f}g、"
                f"钠约 {num(d['sodium']) * k:.0f}mg，属于「{d['kind'] or '其他'}」类。"
            )
        if parts:
            尾巴 = random.choice([
                " 想吃的话配一份绿叶菜平衡一下。",
                " 这一份按平常饭量点就行，不用刻意减。",
                " 记着它钠不低，当天别的菜清淡点。",
            ]) if 点评 is None else ((" " + 点评) if 点评 else "")
            return "；".join(parts) + 尾巴
        return random.choice([
            "这个菜名我在菜品库里没找到，换个说法或者直接去「食堂」页看看。",
            "菜库里没这道，可能是叫法不一样，你去「食堂」页搜搜看。",
        ])

    if intent == "exercise":
        ex = build_overview(user_id)
        if ex["surplus"] <= 0:
            return random.choice([
                f"今天没有超标，还差 {ex['remaining']} 千卡才到目标，不用额外运动。",
                f"没超，离目标还有 {ex['remaining']} 千卡，放心吃就行。",
            ])
        plans = ex["groups"][0]["plans"][:2] if ex["groups"] else []
        detail = "；".join(f"{p['name']} {p['unitsNeeded']} {p['inputUnit']}" for p in plans)
        return random.choice([
            f"今天超过目标 {ex['surplus']} 千卡。按你现在的强度参数，{detail} 就能抵掉。",
            f"超了 {ex['surplus']} 千卡，{detail} 差不多能还上，具体在「运动消耗」页调参数。",
        ])

    if intent in ("chat", "other"):
        return random.choice([
            "在的。想吃点啥、想看看今天吃了多少，直接跟我说。",
            "嗨，今天想把哪一顿安排明白？问我就行。",
            "嗯，我在。菜单、热量、推荐这些都能问。",
        ])

    if intent == "assessment":
        return random.choice([
            "「健康评测」里有饮食健康、营养均衡、血糖、血压、血脂、尿酸 6 个方向，每个 6 道题，答完出雷达图。",
            "想系统看身体情况，去「健康评测」把 6 个方向答一遍，比看单个数字清楚。",
        ])

    return random.choice([
        f"今天摄入 {round(cal)} 千卡，剩 {remaining} 千卡额度。想问吃了什么、缺什么，直接说「我今天吃了多少」这类问题。",
        f"现在 {round(cal)} 千卡，额度还有 {remaining}。你可以问我今天缺什么、晚饭吃什么。",
        f"{round(cal)} 千卡，还剩 {remaining}。想细看就说「我今天吃了多少」。",
    ])


@router.get("/status")
def status():
    """AI 能力总览：大模型是否就绪、视觉识别模型状态、知识库条数、意图规则清单，前端“智能问答”页顶部据此显示当前引擎。"""
    return {
        "data": {
            "llm": 大模型问答.info(),
            "vision": 图像识别.status(),
            "knowledge": 知识检索.info(),
            "nlp": {"engine": "jieba", "intents": [x[0] for x in 自然语言处理.INTENT_RULES]},
        }
    }


def _guard_terms(parsed: dict, intake: dict, targets: dict, reco: dict | None) -> list[list[str]]:
    """LLM 回答必须覆盖的真实事实；漏了就退回模板，避免编数字"""
    intent = parsed["primaryIntent"]
    cal = round(intake["calories"])
    if intent == "intake":
        return [["0", "没有", "还没", "空"]] if cal <= 0 else [[str(cal)]]
    if intent == "over_limit":
        return [["超"]] if cal > targets["calories"] else [["没", "未", "没有"]]
    if intent == "recommend" and reco:
        picks = [d["name"] for d in reco.get("recommendedDishes", [])[:2]]
        return [[name] for name in picks]
    if intent == "dish_info" and parsed.get("dishes"):
        return [[parsed["dishes"][0]]]
    return []


def _去壳(text: str) -> str:
    """模型爱用「数字是这样，」「先摆数字，」起头，条条一样就成了复读。
    这些开头不含信息，剥掉不影响意思，剥完还自然。"""
    t = (text or "").strip()
    for w in ("数字是这样，", "数字是这样的，", "先摆数字，", "给你个数字，", "先说数字，",
              "说个数字，", "摆个数字，", "数据上看，", "从数字看，", "按数字说，"):
        if t.startswith(w):
            rest = t[len(w):].strip()
            if len(rest) >= 10:
                return rest
    return t


def _快回(answer: str, intent: str, parsed: dict, source: str = "rule", facts: str = "未查库直答") -> dict:
    """不用核查数据、直接给一句话时用，字段和小程序那边对齐"""
    return {
        "answer": answer,
        "source": source,
        "provider": 大模型问答.provider(),
        "providerName": 大模型问答.provider_name(),
        "intent": intent,
        "intents": parsed.get("intents") or [intent],
        "entities": {"dishes": parsed.get("dishes", []), "nutrients": parsed.get("nutrients", []),
                     "amounts": parsed.get("amounts", [])},
        "tokens": parsed.get("tokens", []),
        "facts": facts,
    }


def _记问答(user_id: int, question: str, data: dict, elapsed_ms: int) -> None:
    """每问一句留一条痕，后台能查「谁问了什么、怎么答的」。
    写日志失败绝不能影响回答本身，所以整段吞异常。"""
    try:
        execute("""
            INSERT INTO `问答记录` (user_id, question, answer, source, intent, provider, elapsed_ms)
            VALUES (:uid, :q, :a, :s, :i, :p, :ms)
        """, {
            "uid": user_id,
            "q": (question or "")[:500],
            "a": (data.get("answer") or "")[:2000],
            "s": (data.get("source") or "")[:20],
            "i": (data.get("intent") or "")[:30],
            "p": (data.get("providerName") or data.get("provider") or "")[:50],
            "ms": int(elapsed_ms or 0),
        })
    except Exception as exc:
        print(f"[QA-LOG] 写问答记录失败：{exc}")


@router.post("/chat")
def chat(body: ChatBody, user_id: int = Depends(current_user_id)):
    """问答入口：把问题交给 _chat_impl 得到回复，同时记录耗时并把这次问答写入 问答记录 表，方便后台查看谁问了什么、用哪套引擎答的。"""
    # 方法：问答编排：规则直答（日期天气等，毫秒级）→ 意图识别 → 知识检索取事实 + 今日摄入数据注入 → 本地 7B 生成 → 模板兜底，最后记问答日志。
    t0 = time.monotonic()
    data = _chat_impl((body.message or "").strip(), user_id)
    _记问答(user_id, body.message or "", data, int((time.monotonic() - t0) * 1000))
    return {"data": data}


@router.get("/history")
def history(limit: int = 60, after: str = "", user_id: int = Depends(current_user_id)):
    """用户端问答页拉自己的历史记录，和后台看到的是同一张表。
    after 传 'YYYY-MM-DD HH:MM:SS'，只取这个时间之后的（用户点了清空就用它划一条线）。"""
    # 方法：问答历史：按时间倒序分页返回，附时间与意图标签。
    条数 = max(1, min(int(limit or 60), 200))
    sql = ("SELECT id, question, answer, source, intent, created_at "
           "FROM `问答记录` WHERE user_id = :uid")
    params = {"uid": user_id, "limit": 条数}
    起点 = re.sub(r"[^0-9\-: ]", "", str(after or ""))[:19].strip()
    if 起点:
        sql += " AND created_at > :after"
        params["after"] = 起点
    sql += " ORDER BY id DESC LIMIT :limit"
    列表 = rows(sql, params)
    列表.reverse()
    return {"data": {"items": 列表, "count": len(列表), "after": 起点}}


def _chat_impl(message: str, user_id: int) -> dict:
    """问答主流程，按顺序做拦截和兜底：空问题→非食物（避免模型编热量）→日期天气（模型没有时钟）→把“昨天/前天”换成对应日期→“饿了”直接给两道推荐→菜名对不上就找最接近的菜或老实说没有→闲聊问题不塞饮食数据、正题才拼事实→问单道菜时数字由模板拼、模型只写点评→模型答案太短或空转就退回模板→最后统一组装返回结构。"""
    if not message:
        return {"answer": "想问什么就直接说，比如「今天吃了多少」「晚饭吃什么」。", "intent": "chat", "source": "rule"}

    parsed = 自然语言处理.parse(message)

    # 不是能吃的东西就别进模型了。模型手里全是热量数字，没人告诉它「库里没这道」，
    # 它就会顺着用户的话编一句「一份大便 456 千卡」——换成 7B 一样编，只是慢一点。
    if 自然语言处理.是非食物(message):
        return _快回(
            "这个真点不了，点菜窗口也没这道。想吃点扎实的，按你今天的缺口我帮你挑两道？",
            "chat", parsed,
        )

    # 日期、星期、时间、天气：模型没有时钟，这类问题直接读系统时间和天气缓存，
    # 放在意图识别之前拦掉，既不进模型乱编（实测会答成 2023 年），也不进模板答非所问。
    日常 = 日常问答.回答(message)
    if 日常:
        return {
            "answer": 日常,
            "source": "daily",
            "provider": 大模型问答.provider(),
            "providerName": 大模型问答.provider_name(),
            "intent": "daily",
            "intents": ["daily"],
            "entities": {"dishes": [], "nutrients": [], "amounts": []},
            "tokens": parsed["tokens"],
            "facts": "系统时间 / 天气缓存",
        }

    # 「昨天/前天吃了多少」不能拿今天的数据回答，按问句里的日期取记录
    from datetime import date, timedelta
    day_label, day = "今天", today_str()
    if any(w in message for w in ("前天", "前日")):
        day_label, day = "前天", (date.today() - timedelta(days=2)).isoformat()
    elif any(w in message for w in ("昨天", "昨日", "昨儿")):
        day_label, day = "昨天", (date.today() - timedelta(days=1)).isoformat()

    intake = _today_intake(user_id, day)
    targets = get_targets(user_id)
    reco = recommend(user_id) if parsed["primaryIntent"] in ("recommend", "gap", "over_limit") else None

    # 「我饿了」「想吃点东西」是在找饭吃，不是闲聊。直接按今天的缺口给两道，
    # 比让模型自由发挥靠谱（实测模型会答「食堂的菜我吃过，不太香」）。
    if not parsed["dishes"] and any(w in message for w in
                                    ("饿了", "肚子饿", "想吃点", "想吃东西", "来点吃的", "整点吃的")):
        try:
            推荐 = recommend(user_id).get("recommendedDishes") or []
        except Exception:
            推荐 = []
        if 推荐:
            句 = "、".join(
                f"{d['name']}（一份约{换算(num(d['calories']), 标准份克(d['name'], d.get('kind') or ''))}千卡）"
                for d in 推荐[:2]
            )
            return _快回(f"饿了就先吃，按你今天的情况，{句} 挺合适，不够再补个素菜。",
                         "recommend", parsed, facts="已查推荐")

    # 「我想吃红烧肉」这种句子，菜名在库里就正常答；库里没有（鸡腿、卤蛋、炸鸡）
    # 先试着按相似度对到最近的一道；连相近的都没有，就老实说菜单里没这道，别让模型去圆。
    if parsed.get("guessed") and not parsed["dishes"]:
        guess = parsed["guessed"]
        near, score = 自然语言处理.近菜(guess)
        if score >= 0.66:
            parsed["dishes"] = [near]
            parsed["primaryIntent"] = "dish_info"
            parsed["intents"] = ["dish_info"] + [x for x in parsed["intents"] if x != "dish_info"]
        else:
            try:
                备选 = "、".join(d["name"] for d in (recommend(user_id).get("recommendedDishes") or [])[:2])
            except Exception:
                备选 = ""
            answer = (f"菜单里没「{guess}」这道，跟你说的最接近的是{备选}，要不要试试？"
                      if 备选 else f"菜单里没「{guess}」这道，换个说法，或者去「食堂」页搜搜看。")
            return _快回(answer, parsed["primaryIntent"], parsed)

    # 闲聊和情绪类的问题（压力大、睡不着、心情差）不塞饮食数据，
    # 否则模型会拿某道菜的热量去回答“最近压力好大”，答非所问。
    _闲聊词 = ("压力", "烦", "累", "难过", "焦虑", "失眠", "心情", "睡不着", "想哭", "孤独", "无聊", "郁闷")
    _饮食词 = ("吃", "热量", "千卡", "卡路里", "餐", "饭", "菜", "蛋白", "碳水", "脂肪", "钠",
               "营养", "食谱", "减脂", "增肌", "推荐", "超标", "缺口", "消耗",
               "水果", "牛奶", "早餐", "午餐", "晚餐", "夜宵")
    if any(w in message for w in _闲聊词) or not any(w in message for w in _饮食词):
        闲聊 = True
        facts = "- 这轮是日常闲聊，没有饮食数据要核对，正常聊天就行。"
    else:
        闲聊 = False
        facts = _facts(user_id, parsed, intake, targets, reco, day_label, day)
    问份量 = parsed["primaryIntent"] == "dish_info" and any(
        word in message for word in ("半只", "一只", "整只", "多少克", "几克")
    )
    强制source = None
    if 问份量:
        # 整禽半只/一只必须按数据库克重直接算，避免模型把“半只”猜成别的重量
        answer = _template_answer(user_id, parsed, intake, targets, reco or {"recommendedDishes": []}, day_label)
        强制source = "rule"
    elif parsed["primaryIntent"] == "dish_info" and parsed["dishes"]:
        # 单道菜的热量必须准。实测同一个「卤鸡腿」，模型两次分别说成 150 和 330 千卡，
        # 所以数字句交给代码拼，模型只负责后面那句不带数字的点评，既不串数，又还是人说的。
        base = _template_answer(user_id, parsed, intake, targets, reco or {"recommendedDishes": []},
                                day_label, 点评="")
        if base and "没找到" not in base and "没这道" not in base:
            tip = 大模型问答.点评(parsed["dishes"][0], facts)
            if tip:
                answer = (base.rstrip("。") + "。" + " " + tip).strip()
                强制source = "llm"
            else:
                # 点评没生成出来（比如带数字被判掉），补一句随机的，别让回答干在那儿
                answer = _template_answer(user_id, parsed, intake, targets, reco or {"recommendedDishes": []}, day_label)
                强制source = "rule"
        else:
            answer = base
            强制source = "rule"
    else:
        answer = 大模型问答.闲聊(message) if 闲聊 else 大模型问答.chat(
            message, facts, _guard_terms(parsed, intake, targets, reco))

    # 答案质量兜底：模型偶尔会输出「无法回答」这类空转话术，或者短到没有信息量，
    # 这种才退模板。不再因为答案里出现「剩余」「推荐」等词就整段丢弃——
    # 那样模型答得再自然也会被换成模板，用户看到的就是复读。
    if answer:
        answer = _去壳(answer)
    if answer and (len(answer) < 8 or any(w in answer for w in ("无法回答", "不能回答", "无法确定"))):
        answer = None

    if 强制source:
        source = 强制source
    elif answer:
        source = "llm"
    else:
        source = "rule"
        answer = _template_answer(user_id, parsed, intake, targets, reco or {"recommendedDishes": []}, day_label)

    return {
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

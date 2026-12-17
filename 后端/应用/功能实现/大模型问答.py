"""大模型接入：只调用本机 llama.cpp 的 OpenAI 兼容接口（Qwen2.5-7B）

本地模型没启动时不报错，自动退回模板化回复（由 nlp + 真实数据拼出来）。
"""
import json
import re
import urllib.error
import urllib.request
from datetime import datetime

from ..配置 import LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT
from . import 知识检索

# 这段必须和模型训练时的 system 保持一致（模型训练/构建问答数据 里同一份），
# 否则线上说法和训练分布错开，模型会退回到背模板。
SYSTEM_PROMPT = """你是「校园食堂营养助手」的营养顾问，跟用户是同龄人，说话像学长，别端着。
要求：
1. 事实只来自【用户数据】和【当前信息】，里面没有的数字绝对不编。
2. 每次回答换一种说法，不要固定开头，不要背模板句。
3. 先给结论，再补一两句原因或做法，一般 120 字以内。
4. 涉及疾病、用药、极端节食，提醒去医院或找校医，不给医疗建议。
5. 日期、星期、时间、天气只能从【当前信息】里抄；里面没有就说看不到，绝对不猜。
6. 问单道菜就只谈这道菜，别扯今日总量和有没有超标；问今日总量才谈剩余额度。
7. 热量口径要写清：每 100 克多少千卡，一份另算。
8. 不用「首先/其次/综上所述」这类书面词，也不要堆列表符号。"""


def _当前信息() -> str:
    """模型自己不知道今天几号，时间只能靠这里喂进去，训练时也是同样的格式。"""
    now = datetime.now()
    week = "一二三四五六日"[now.weekday()]
    info = f"今天 {now:%Y-%m-%d} 星期{week} {now:%H:%M}"
    try:
        from . import 日常问答

        w = 日常问答._最近天气()
        if w and w.get("temperature") is not None:
            city = (w.get("city") or "").strip()
            cond = (w.get("condition") or "").strip()
            info += f"，{city} {w['temperature']}℃ {cond}".rstrip()
    except Exception:
        pass
    return info


def _norm(text: str) -> str:
    """把千分位逗号、空格、全角数字去掉，避免 2,100 与 2100 误判"""
    table = str.maketrans("０１２３４５６７８９", "0123456789")
    return str(text).translate(table).replace("，", "").replace(",", "").replace(" ", "")


_SYNONYM = {
    "超过": ("超出", "超了", "超标", "多于"),
    "没": ("没有", "未", "尚未", "还没"),
    "没有": ("没", "未", "尚未", "还没"),
}


def _hit(text: str, word: str) -> bool:
    """关键词命中判断：先归一化，再看是否包含关键词或它的同义写法，问答意图分流用。"""
    body = _norm(text)
    target = _norm(word)
    if target in body:
        return True
    return any(_norm(x) in body for x in _SYNONYM.get(target, ()))


def provider() -> str:
    """当前固定使用本机部署的开源模型"""
    return "local"


def provider_name() -> str:
    """当前生效模型的展示名（本地部署 / 云端接口），前端状态条显示用。"""
    tag = (LLM_MODEL or "").lower()
    if "3b" in tag:
        return "本地 Qwen2.5-3B（营养问答微调）"
    return "本地 Qwen2.5-7B"


def available() -> bool:
    """只允许本机地址，防止误配成云端接口；模型没启动时交给模板回复"""
    base = (LLM_BASE_URL or "").lower()
    return bool(("127.0.0.1" in base or "localhost" in base) and LLM_MODEL.strip())


def info() -> dict:
    """模型信息汇总：厂商、模型名、上下文长度、是否可用，供 /api/ai/status 返回。"""
    return {
        "configured": available(),
        "provider": provider(),
        "providerName": provider_name(),
        # 未配置也返回，方便前端/调试确认当前到底指向哪里；不包含 Key
        "model": LLM_MODEL,
        "baseUrl": LLM_BASE_URL,
    }


def _call(user_text: str, temperature: float, system: str | None = None) -> str | None:
    """统一的大模型调用入口：按 OpenAI 兼容协议发请求，超时、HTTP 错误、返回空都返回 None 交给上层兜底，绝不把异常抛到接口层。"""
    # 方法：本地推理调用：走 llama.cpp 的 OpenAI 兼容 /v1/chat/completions 接口，本机 7B 模型，不访问云端。
    url = LLM_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": system or SYSTEM_PROMPT},
            {"role": "user", "content": user_text},
        ],
        "temperature": temperature,
        "max_tokens": 400,
        "stream": False,
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=LLM_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(x.get("text", "") for x in content if isinstance(x, dict))
        return str(content).strip()
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[LLM] 本地模型调用失败，退回模板回复：{exc}")
        return None


def 闲聊(message: str) -> str | None:
    """寒暄和情绪类的问题走这条：只聊天，不报任何菜和数字。

    实测「你好」被主 prompt 带成了「麻辣香锅一份 380 千卡」，纯属没话找话。
    """
    if not available():
        return None
    system = ("你是营养师的学弟，跟用户是同龄人，说话随意点。这次只是闲聊，"
              "回一句 25 字以内的话，不要提任何菜品、热量、营养数字，不要背模板。")
    text = _call(f"【当前信息】{_当前信息()}\n\n用户说：{message}", 0.9, system)
    if not text:
        return None
    text = text.strip()
    if len(text) > 60:
        return None
    return text


def 点评(dish: str, facts: str = "") -> str | None:
    """只让模型加一句不带数字的点评。

    模型复述数字并不可靠——实测同一个「卤鸡腿」，两次分别说 150 和 330 千卡。
    所以数字句由代码拼好，模型只负责那句人话，答出来就自然，又不会改数。
    """
    if not available():
        return None
    system = ("你是营养师的学弟，跟用户是同龄人。只写一句话点评这道菜值不值得吃，"
              "20 字以内，不要出现任何数字，不要重复菜名，不要说“这道菜”。")
    text = _call(f"【用户数据】\n{facts or '（无）'}\n\n要点评的菜：{dish}", 0.9, system)
    if not text:
        return None
    text = text.strip().strip("“”\"")
    if re.search(r"\d", text) or len(text) > 40:
        return None
    return text


def chat(message: str, facts: str, required: list[list[str]] | None = None) -> str | None:
    """调用大模型；回答漏关键事实时用更低温度重试一次，仍漏才返回 None 走模板。"""
    # 方法：问答主链路：知识检索取事实 → 拼真实数据注入提示词 → 本地模型生成 → 失败退回模板化回答。
    if not available():
        return None

    knowledge = 知识检索.context(message)
    system = SYSTEM_PROMPT + "\n\n【当前信息】" + _当前信息()
    user_text = f"【用户数据】\n{facts}"
    if knowledge:
        user_text += f"\n\n{knowledge}"
    user_text += f"\n\n【用户问题】\n{message}"

    text = _call(user_text, 0.7, system)
    if not text:
        return None
    if not required:
        return text

    missing = [group for group in required if not any(_hit(text, word) for word in group)]
    if not missing:
        return text

    print(f"[LLM] 第一版漏掉关键事实 {missing}，低温度重试：{text[:60]}")
    words = "、".join(group[0] for group in missing)
    retry_text = (user_text + f"\n\n【这次回答必须原样覆盖这些事实】{words}。"
                  "数字照抄用户数据，不要换说法，不要省略。")
    text2 = _call(retry_text, 0.3, system)
    if text2 and not [g for g in required if not any(_hit(text2, w) for w in g)]:
        return text2
    print("[LLM] 重试仍漏关键事实，改用模板回答")
    return None

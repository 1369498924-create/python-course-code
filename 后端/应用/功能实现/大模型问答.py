"""大模型接入：OpenAI 兼容协议（豆包 ARK / 通义 / DeepSeek / 本地 vLLM 都能填）

没配 API Key 时不报错，自动退回模板化回复（由 nlp + 真实数据拼出来），
页面照样能用，配了 Key 之后答案会更自然。
"""
import json
import urllib.error
import urllib.request

from ..配置 import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT

SYSTEM_PROMPT = """你是「校园食堂营养助手」的营养顾问，面向中国大学生。
回答要求：
1. 只依据下面给你的真实数据说话，数据里没有的数字不要编。
2. 语气像学长，简洁、具体、可执行，控制在 120 字左右。
3. 涉及疾病诊断或用药时提醒去医院，不要给医疗建议。
4. 用中文回答，不用列表符号堆砌，直接说结论和做法。"""


def provider() -> str:
    """识别当前接的是哪家 OpenAI 兼容服务，页面用来显示来源"""
    base = (LLM_BASE_URL or "").lower()
    if "127.0.0.1" in base or "localhost" in base:
        return "local"
    if "ark.cn-beijing.volces.com" in base or "volces.com" in base:
        return "doubao"
    if "dashscope" in base:
        return "qwen"
    if "deepseek" in base:
        return "deepseek"
    return "openai"


def provider_name() -> str:
    return {
        "doubao": "豆包 · 火山方舟",
        "qwen": "通义千问",
        "deepseek": "DeepSeek",
        "local": "本地 Qwen2.5-7B",
    }.get(provider(), "OpenAI 兼容模型")


def available() -> bool:
    return bool(LLM_API_KEY.strip() and LLM_BASE_URL.strip() and LLM_MODEL.strip())


def info() -> dict:
    return {
        "configured": available(),
        "provider": provider(),
        "providerName": provider_name(),
        # 未配置也返回，方便前端/调试确认当前到底指向哪里；不包含 Key
        "model": LLM_MODEL,
        "baseUrl": LLM_BASE_URL,
    }


def chat(message: str, facts: str) -> str | None:
    """调用大模型；失败返回 None，交给上层走模板回复"""
    if not available():
        return None

    url = LLM_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"【用户数据】\n{facts}\n\n【用户问题】\n{message}"},
        ],
        "temperature": 0.6,
        "max_tokens": 400,
        "stream": False,
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {LLM_API_KEY}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=LLM_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):
            # 兼容部分服务把 content 返回成 [{type:text,text:...}] 的格式
            content = "".join(x.get("text", "") for x in content if isinstance(x, dict))
        return str(content).strip()
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[LLM] {provider_name()} 调用失败，退回模板回复：{exc}")
        return None

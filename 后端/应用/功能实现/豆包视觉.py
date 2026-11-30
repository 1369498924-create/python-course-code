"""豆包视觉：用火山方舟多模态模型读图，供菜品识别和体型识别共用

调用的是 OpenAI 兼容的 /chat/completions：
  content 里同时放 text 和 image_url(data:image/jpeg;base64,...)
没有配置 Key 或调用失败时返回 None，由上层决定是否退回本地模型。
"""
from __future__ import annotations

import base64
import io
import json
import re
import time
import urllib.error
import urllib.request

from ..配置 import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT, VISION_MODEL, VISION_TIMEOUT

VISION_SYSTEM = """你是校园食堂营养助手的视觉识别模块。
只描述照片里真实可见的内容，不臆造；不确定时降低置信度。
不做医学诊断，不评价人的美丑，不输出与任务无关的猜测。"""


def available() -> bool:
    return bool(LLM_API_KEY.strip() and LLM_BASE_URL.strip() and (VISION_MODEL or "").strip())


def provider() -> str:
    base = (LLM_BASE_URL or "").lower()
    if "volces.com" in base or "ark.cn-beijing" in base:
        return "doubao"
    return "openai"


def provider_name() -> str:
    return "豆包 · 火山方舟视觉" if provider() == "doubao" else "OpenAI 兼容视觉模型"


def info() -> dict:
    return {
        "configured": available(),
        "provider": provider(),
        "providerName": provider_name(),
        "model": VISION_MODEL,
        "backend": "doubao-vision" if available() else "off",
    }


def _image_data_url(image_bytes: bytes, max_side: int = 1280) -> str:
    """压缩并转成 data URL；手机原图直接传会超过请求体限制"""
    from PIL import Image, ImageOps

    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85, optimize=True)
    data = buf.getvalue()
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


def vision_chat(image_bytes: bytes, prompt: str, max_tokens: int = 700,
                temperature: float = 0.1, system: str | None = None,
                max_side: int = 1280) -> str | None:
    """返回模型文本；失败返回 None（不抛异常，方便上层静默回落）"""
    if not available():
        return None

    try:
        image_url = _image_data_url(image_bytes, max_side=max_side)
    except Exception as exc:  # noqa: BLE001
        print(f"[VISION] 图片解码失败：{exc}")
        return None

    url = LLM_BASE_URL.rstrip("/") + "/chat/completions"
    messages = []
    system_text = VISION_SYSTEM if system is None else system
    if system_text:
        messages.append({"role": "system", "content": system_text})
    messages.append({"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": image_url}},
    ]})
    payload = {
        "model": VISION_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "thinking": {"type": "disabled"},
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
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=max(VISION_TIMEOUT, LLM_TIMEOUT)) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(x.get("text", "") for x in content if isinstance(x, dict))
        return str(content).strip()
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[VISION] {provider_name()} 调用失败，改用本地识别：{exc} "
              f"(elapsed={round(time.time() - started, 1)}s, timeout={max(VISION_TIMEOUT, LLM_TIMEOUT)}s)")
        return None


def text_json(prompt: str, max_tokens: int = 500, temperature: float = 0.1,
              system: str | None = None) -> dict | None:
    """纯文本补全并解析 JSON；用于“识别到新菜后估算营养”，不再重复传图片。"""
    if not available():
        return None

    url = LLM_BASE_URL.rstrip("/") + "/chat/completions"
    messages = []
    system_text = VISION_SYSTEM if system is None else system
    if system_text:
        messages.append({"role": "system", "content": system_text})
    messages.append({"role": "user", "content": prompt})
    payload = {
        "model": LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "thinking": {"type": "disabled"},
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
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=LLM_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(x.get("text", "") for x in content if isinstance(x, dict))
        return extract_json(str(content))
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[VISION] 新菜营养估算失败：{exc} (elapsed={round(time.time() - started, 1)}s)")
        return None


def extract_json(text: str | None) -> dict | None:
    """模型偶尔会包 ```json，这里做一次宽松抽取"""
    if not text:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError:
        try:
            value = json.loads(re.sub(r",\s*([}\]])", r"\1", cleaned[start:end + 1]))
        except json.JSONDecodeError:
            return None
    return value if isinstance(value, dict) else None


def vision_json(image_bytes: bytes, prompt: str, max_tokens: int = 700,
                system: str | None = None, max_side: int = 1280) -> dict | None:
    return extract_json(vision_chat(
        image_bytes, prompt, max_tokens=max_tokens, temperature=0.1,
        system=system, max_side=max_side,
    ))

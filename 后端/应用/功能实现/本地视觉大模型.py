"""本地视觉大模型：Qwen2.5-VL-3B，llama.cpp 的 OpenAI 兼容接口。

只在本地分类器和中文 CLIP 都没把握时调用，属于兜底链路，不访问任何云端 API。
地址默认 http://127.0.0.1:11435/v1，由 启动.py 按需拉起。
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request

VLM_BASE_URL = os.environ.get("VLM_BASE_URL", "http://127.0.0.1:11435/v1").rstrip("/")
VLM_MODEL = os.environ.get("VLM_MODEL", "qwen2.5-vl-3b")
VLM_TIMEOUT = float(os.environ.get("VLM_TIMEOUT", "180"))


def _root() -> str:
    """本地视觉模型服务（Ollama 风格接口）的根地址，来自配置而不是写死。"""
    return VLM_BASE_URL[:-3] if VLM_BASE_URL.endswith("/v1") else VLM_BASE_URL


def available() -> bool:
    """探测本地视觉服务是否在线（短超时），离线时识别链路直接跳过这一级。"""
    try:
        with urllib.request.urlopen(_root() + "/health", timeout=3) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def info() -> dict:
    """本地视觉模型的名称、地址、是否可用，供状态页展示。"""
    tag = "7B" if "7b" in VLM_MODEL.lower() else "3B"
    return {"available": available(), "baseUrl": VLM_BASE_URL, "model": VLM_MODEL,
            "providerName": f"本地 Qwen2.5-VL-{tag}"}


def _post(payload: dict) -> str | None:
    """向本地模型服务发一次 JSON POST（带图片 base64），超时或报错返回 None，绝不抛到接口层。"""
    req = urllib.request.Request(
        VLM_BASE_URL + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=VLM_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(x.get("text", "") for x in content if isinstance(x, dict))
        return str(content).strip()
    except Exception as exc:  # noqa: BLE001
        print(f"[VLM] 本地视觉模型调用失败：{exc}", flush=True)
        return None


def _json_from_text(text: str | None) -> dict | None:
    """从模型自由文本回答里抠出第一段合法 JSON，模型爱带解释文字时的容错处理。"""
    if not text:
        return None
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def _image_data_url(image_bytes: bytes) -> str:
    """先压到 720px 再送视觉模型：手机原图直接 base64 会让视觉编码慢很多。"""
    try:
        import io
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(image_bytes)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((720, 720), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85, optimize=True)
            image_bytes = buf.getvalue()
    except Exception:
        pass
    b64 = base64.b64encode(image_bytes).decode("ascii")
    return "data:image/jpeg;base64," + b64


def recognize_dishes(image_bytes: bytes, candidates: list[str] | None = None) -> dict | None:
    """让本地视觉模型识别画面里的菜名和份量，返回 JSON（不在这里估算营养）"""
    # 方法：视觉大模型识别：图片转 data URL 发给本地 Qwen2.5-VL-3B，提示词约束输出 JSON，再正则抽取菜品与置信度。
    if not available():
        return None
    prompt = """你是校园食堂的餐盘识别助手。只识别照片里真实可见的食物，不要臆造。
判断规则：
1. 菜名用常见的中文食堂菜名，尽量具体到做法，例如“红烧肉”“番茄炒蛋”“清蒸鲈鱼”“炒青菜”。
2. 盘子里有几样就报几样：米饭、馒头、水果、汤也算一道，不要只报肉菜。
3. 看不清或不是食物时，dishes 返回空数组。
4. 同一种食物只报一次，不要把馒头拆成包子、花卷；没把握的宁可不报。
5. 只返回一个 JSON 对象，不要 markdown，不要解释。

JSON 格式：
{"dishes":[{"name":"菜名","portion":0.5到2,"confidence":0到100,"reason":"一句话依据"}],"scene":"一句话描述画面"}"""
    if candidates:
        prompt += ("\n\n分类模型给的候选菜名（只是线索，可能只对一部分，也可能全错）："
                   + "、".join(candidates[:6])
                   + "\n画面里的菜如果就是其中某一道，name 直接用它；候选都不像，就按你看到的写，不要硬套。")
    payload = {
        "model": VLM_MODEL,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": _image_data_url(image_bytes)}},
        ]}],
        "temperature": 0.0,
        "max_tokens": 320,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    started = time.time()
    data = _json_from_text(_post(payload))
    if isinstance(data, dict):
        data["_elapsedMs"] = int((time.time() - started) * 1000)
    return data


def estimate_nutrition(name: str, portion: float = 1.0, grams: float = 0.0,
                       scene: str = "") -> dict | None:
    """让本地视觉模型（纯文本模式）估算一道新菜的营养"""
    # 方法：营养估算：同一模型按菜名与份量输出营养 JSON，作为菜品库查不到时的兜底。
    if not available():
        return None
    prompt = f"""请估算一道食堂菜“这一盘”的总营养，不是每 100 克。
菜名：{name}
份量：{portion} 份
画面估算重量：{grams or '未知'} 克
画面描述：{scene or '无'}

只返回一个 JSON 对象，不要 markdown，不要解释：
{{"calories":整数,"protein":数字,"carbs":数字,"fat":数字,"fiber":数字,"sodium":数字,"cholesterol":数字,"potassium":数字,"magnesium":数字,"zinc":数字,"phosphorus":数字,"vitaminA":数字,"vitaminC":数字,"calcium":数字,"iron":数字}}
数字按常见食堂做法和这盘份量估算；没有把握也给合理估值，不要返回空值。"""
    payload = {
        "model": VLM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 260,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    data = _json_from_text(_post(payload))
    if not isinstance(data, dict):
        return None
    return data.get("nutrition") if isinstance(data.get("nutrition"), dict) else data

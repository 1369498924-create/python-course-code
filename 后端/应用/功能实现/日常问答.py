"""日常问答：日期、星期、时间、天气这类不该让大模型猜的问题。

模型没有时钟，问它「今天几号」它只会编（实测答成 2023 年 4 月 15 日）。
这里放在意图识别之前，直接读系统时间和天气接口的缓存，答完就返回，
既不进模型、也不进模板，响应是毫秒级的。
"""
from datetime import datetime, timedelta
import time

_星期 = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

_日期说法 = ("几号", "几月几号", "日期", "什么日子", "多少号", "今天是几")
_星期说法 = ("星期几", "周几", "礼拜几")
_时间说法 = ("几点", "现在时间", "什么时间了")
_天气说法 = ("天气", "多少度", "热不热", "冷不冷", "带伞", "下雨", "气温")

# 只拦短句，避免「今天天气这么热，晚饭吃什么」被当成纯天气问题
_最长 = 16


_天气兜底时间 = 0.0


def _最近天气() -> dict | None:
    """天气接口按请求缓存结果，取时间最近的一条。首页刷过天气这里就有。"""
    global _天气兜底时间
    try:
        from ..接口 import 天气接口

        缓存 = 天气接口._天气缓存
        if 缓存:
            _, (_, data) = max(缓存.items(), key=lambda kv: kv[1][0])
            return data if data.get("ok") else None

        # 没人刷过首页时缓存是空的，这时「今天多少度」就答不上来——之前能答后来答不了，
        # 就是后端重启把缓存清掉了。这里自己拉一次；拉失败就静默十分钟，免得断网时每次都等超时。
        now = time.monotonic()
        if now - _天气兜底时间 < 600:
            return None
        lat, lon = 天气接口.DEFAULT_LAT, 天气接口.DEFAULT_LON
        observe = 天气接口._open_meteo(lat, lon)
        data = 天气接口._观测转结果(observe, lat, lon, 天气接口.DEFAULT_CITY, "default")
        if data.get("ok"):
            # 拉到了就写回缓存，后面几条问题就不用再等网络
            天气接口._天气缓存[f"default:{data.get('city', '')}"] = (time.monotonic(), data)
            _天气兜底时间 = 0.0
            return data
        _天气兜底时间 = time.monotonic()
        return None
    except Exception:
        return None


def 回答(message: str) -> str | None:
    """日常问题规则回答：日期、星期、时间、今天天气、吃什么这类不需要模型的固定问题，命中就直接给话术；没命中返回 None，交给大模型回答。"""
    # 方法：规则直答：日期/星期/时间读系统时钟、天气读缓存，命中即返回，不进模型也不进模板，毫秒级响应。
    text = (message or "").strip()
    if not text or len(text) > _最长:
        return None
    now = datetime.now()
    日期 = f"{now:%Y 年 %m 月 %d 日}，{_星期[now.weekday()]}"

    # 明天 / 后天 / 昨天 / 前天：也是常问的，按偏移算，不让模型去猜
    for 偏移, 说法 in ((3, "大后天"), (2, "后天"), (1, "明天"), (-2, "前天"), (-1, "昨天")):
        if 说法 in text and any(w in text for w in _星期说法 + _日期说法):
            day = now + timedelta(days=偏移)
            return f"{说法}是 {day:%Y 年 %m 月 %d 日}，{_星期[day.weekday()]}。"

    if any(w in text for w in _星期说法):
        return f"今天是 {日期}。"
    if any(w in text for w in _日期说法):
        return f"今天是 {日期}。"
    if any(w in text for w in _时间说法):
        return f"现在 {now:%H:%M}。"

    if any(w in text for w in _天气说法):
        if any(w in text for w in ("明天", "后天", "大后天")):
            # 现在只接了实时观测，没有预报。硬拿今天的读数答"明天"就是答错。
            return "我这儿只有现在的读数，明天的预报还没接。明天这个点儿再问我，给你的是实时温度。"
        w = _最近天气()
        if not w:
            return "我这边还没拿到天气数据。你在首页下拉刷新一下，天气加载出来后我就能读到。"
        city = (w.get("city") or "").strip()
        cond = (w.get("condition") or "").strip()
        temp = w.get("temperature")
        if temp is None:
            return f"{city}的天气数据还没回来，过一会儿再问我。"
        head = f"{city}现在 {temp}℃" if city else f"现在 {temp}℃"
        return f"{head}，{cond}。" if cond else f"{head}。"
    return None

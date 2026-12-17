"""天气：GPS 反查城市 + 腾讯天气当前观测；失败时返回季节与日期，不编造温度。"""
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime

from fastapi import APIRouter, Query

from ..功能实现.季节 import 季节信息

router = APIRouter(prefix="/api/weather", tags=["weather"])

DEFAULT_LAT = 29.563
DEFAULT_LON = 106.551
DEFAULT_CITY = "重庆"
_CACHE_SECONDS = 600
_天气缓存: dict[str, tuple[float, dict]] = {}

# 腾讯天气 weather_code -> (前端场景, 中文天气, emoji)
_天气代码 = {
    "00": ("clear", "晴", "☀️"),
    "01": ("partly", "多云", "⛅"),
    "02": ("overcast", "阴", "☁️"),
    "03": ("rain", "阵雨", "🌦️"),
    "04": ("thunder", "雷阵雨", "⛈️"),
    "05": ("thunder", "雷阵雨伴冰雹", "⛈️"),
    "06": ("sleet", "雨夹雪", "🌨️"),
    "07": ("drizzle", "小雨", "🌦️"),
    "08": ("rain", "中雨", "🌧️"),
    "09": ("heavy-rain", "大雨", "🌧️"),
    "10": ("heavy-rain", "暴雨", "⛈️"),
    "11": ("heavy-rain", "大暴雨", "⛈️"),
    "12": ("heavy-rain", "特大暴雨", "⛈️"),
    "13": ("snow", "阵雪", "🌨️"),
    "14": ("snow", "小雪", "🌨️"),
    "15": ("snow", "中雪", "❄️"),
    "16": ("snow", "大雪", "❄️"),
    "17": ("snow", "暴雪", "❄️"),
    "18": ("fog", "雾", "🌫️"),
    "19": ("sleet", "冻雨", "🌧️"),
    "20": ("dust", "沙尘暴", "🌪️"),
    "21": ("rain", "小到中雨", "🌧️"),
    "22": ("rain", "中到大雨", "🌧️"),
    "23": ("heavy-rain", "大到暴雨", "⛈️"),
    "24": ("heavy-rain", "暴雨到大暴雨", "⛈️"),
    "25": ("heavy-rain", "大暴雨到特大暴雨", "⛈️"),
    "26": ("snow", "小到中雪", "🌨️"),
    "27": ("snow", "中到大雪", "❄️"),
    "28": ("snow", "大到暴雪", "❄️"),
    "29": ("dust", "浮尘", "🌫️"),
    "30": ("dust", "扬沙", "🌪️"),
    "31": ("dust", "强沙尘暴", "🌪️"),
    "53": ("fog", "霾", "🌫️"),
}

# Open-Meteo（WMO）天气代码：直接按经纬度取当前观测，比城市级天气更贴近手机所在位置
_WMO = {
    0: ("clear", "晴", "☀️"),
    1: ("clear", "晴间多云", "🌤️"),
    2: ("partly", "多云", "⛅"),
    3: ("overcast", "阴", "☁️"),
    45: ("fog", "雾", "🌫️"),
    48: ("fog", "雾凇", "🌫️"),
    51: ("drizzle", "小毛毛雨", "🌦️"),
    53: ("drizzle", "毛毛雨", "🌦️"),
    55: ("drizzle", "大毛毛雨", "🌧️"),
    56: ("sleet", "冻毛毛雨", "🌨️"),
    57: ("sleet", "强冻毛毛雨", "🌨️"),
    61: ("rain", "小雨", "🌦️"),
    63: ("rain", "中雨", "🌧️"),
    65: ("heavy-rain", "大雨", "🌧️"),
    66: ("sleet", "冻雨", "🌨️"),
    67: ("sleet", "强冻雨", "🌨️"),
    71: ("snow", "小雪", "🌨️"),
    73: ("snow", "中雪", "❄️"),
    75: ("snow", "大雪", "❄️"),
    77: ("snow", "米雪", "🌨️"),
    80: ("rain", "小阵雨", "🌦️"),
    81: ("rain", "阵雨", "🌧️"),
    82: ("heavy-rain", "强阵雨", "⛈️"),
    85: ("snow", "小阵雪", "🌨️"),
    86: ("snow", "强阵雪", "❄️"),
    95: ("thunder", "雷阵雨", "⛈️"),
    96: ("thunder", "雷阵雨伴冰雹", "⛈️"),
    99: ("thunder", "强雷阵雨伴冰雹", "⛈️"),
}


def _请求_json(url: str, timeout: float = 6) -> dict:
    """带固定 UA 的 JSON GET 封装，超时按调用方传入，天气三路数据源（Open-Meteo / 腾讯 / wttr）共用。"""
    req = urllib.request.Request(url, headers={"User-Agent": "CanteenNutrition/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _反向查城市(lat: float, lon: float) -> dict:
    """用 BigDataCloud 把经纬度反查成省和市：administrative 里 adminLevel 4 是省、5 是市；直辖市没有地级市层级，就把省当市用；最后去掉 市/地区/自治州/盟 等后缀。"""
    url = (
        "https://api.bigdatacloud.net/data/reverse-geocode-client"
        f"?latitude={lat}&longitude={lon}&localityLanguage=zh"
    )
    data = _请求_json(url, timeout=4)
    admin = (data.get("localityInfo") or {}).get("administrative") or []
    province = next((x.get("name") or "" for x in admin if x.get("adminLevel") == 4), "")
    city = next((x.get("name") or "" for x in admin if x.get("adminLevel") == 5), "")
    if not city and province.endswith("市"):
        # 直辖市没有地级市层级，省一级本身就是城市
        city = province
    if not city:
        city = data.get("city") or data.get("locality") or ""
    city = re.sub(r"(市|地区|自治州|盟|特别行政区)$", "", city.strip())
    province = province.strip()
    return {"province": province, "city": city}


def _城市坐标(province: str, city: str, district: str = "") -> tuple[float, float, str] | None:
    """把用户手选的省/市/区换成天气坐标；区县优先，查不到再退到城市。"""
    候选名 = [x.strip() for x in (district, city) if (x or "").strip()]
    for 名称 in 候选名:
        try:
            query = urllib.parse.urlencode({
                "name": 名称, "count": 10, "language": "zh", "format": "json",
            })
            data = _请求_json("https://geocoding-api.open-meteo.com/v1/search?" + query, timeout=6)
            results = data.get("results") or []
            # 优先匹配省份/城市，避免“朝阳区”查到别的城市
            for item in results:
                admin1 = str(item.get("admin1") or "")
                admin2 = str(item.get("admin2") or "")
                if province and province not in admin1 and admin1 not in province:
                    continue
                if city and 名称 == city and city not in admin2 and city not in admin1:
                    continue
                lat, lon = item.get("latitude"), item.get("longitude")
                if lat is None or lon is None:
                    continue
                return float(lat), float(lon), str(item.get("name") or 名称)
        except Exception:
            continue
    return None


def _图标(text: str) -> tuple[str, str]:
    """没有天气代码时，按中文或英文的描述文字猜图标和场景：优先级从雷、雪、暴雨、雨、雾霾、阴、多云、沙尘到晴。"""
    # 方法：天气码映射：把各源不同的天气码统一成本地图标键（clear/rain/snow/fog…），前端据此渲染天气舞台。
    low = (text or "").lower()
    if "雷" in text or "thunder" in low:
        return "thunder", "⛈️"
    if "雪" in text or "snow" in low or "sleet" in low:
        return "snow", "❄️"
    if "暴雨" in text or "大雨" in text or "heavy rain" in low:
        return "heavy-rain", "🌧️"
    if "雨" in text or "rain" in low or "drizzle" in low or "shower" in low:
        return "rain", "🌧️"
    if "雾" in text or "霾" in text or "fog" in low or "mist" in low or "haze" in low:
        return "fog", "🌫️"
    if "阴" in text or "overcast" in low:
        return "overcast", "☁️"
    if "多云" in text or "cloud" in low or "partly" in low:
        return "partly", "⛅"
    if "沙" in text or "尘" in text or "dust" in low or "sand" in low:
        return "dust", "🌪️"
    return "clear", "☀️"


def _观测日期(text: str) -> datetime:
    """把观测时间字符串（YYYYMMDDHHMM）解析成 datetime，解析不出来就用当前时间，保证后续取月份算季节不出错。"""
    try:
        return datetime.strptime((text or "")[:12], "%Y%m%d%H%M")
    except Exception:
        return datetime.now()


def _腾讯天气(province: str, city: str) -> dict:
    """第一路国内数据源：调腾讯天气 observe 接口，按省+市取当前观测；缺温度或缺天气描述就当失败抛 ValueError，交给下一路兜底。"""
    query = urllib.parse.urlencode({
        "source": "pc", "weather_type": "observe",
        "province": province, "city": city,
    })
    data = _请求_json("https://wis.qq.com/weather/common?" + query, timeout=5)
    observe = ((data.get("data") or {}).get("observe")) or {}
    if isinstance(observe, list):
        observe = observe[0] if observe else {}
    if not observe.get("degree") or not observe.get("weather"):
        raise ValueError("腾讯天气没有返回当前观测")
    return observe


def _open_meteo(lat: float, lon: float) -> dict:
    """按经纬度取 Open-Meteo 当前观测；不依赖城市名，手机在哪个位置就用哪里的天气。"""
    query = urllib.parse.urlencode({
        "latitude": round(float(lat), 4),
        "longitude": round(float(lon), 4),
        "current": "temperature_2m,relative_humidity_2m,is_day,precipitation,weather_code,wind_speed_10m",
        "timezone": "auto",
    })
    data = _请求_json("https://api.open-meteo.com/v1/forecast?" + query, timeout=7)
    current = data.get("current") or {}
    code = current.get("weather_code")
    if current.get("temperature_2m") is None or code is None:
        raise ValueError("Open-Meteo 没有返回当前观测")
    meta = _WMO.get(int(code), ("partly", "天气", "⛅"))
    observed = datetime.fromisoformat(str(current.get("time") or ""))
    return {
        "degree": current.get("temperature_2m"),
        "temperature": current.get("temperature_2m"),
        "humidity": current.get("relative_humidity_2m"),
        "weather_code": int(code),
        "weather": meta[1],
        "is_day": bool(current.get("is_day")),
        "update_time": observed.strftime("%Y%m%d%H%M"),
        "wind": current.get("wind_speed_10m"),
        "precipitation": current.get("precipitation"),
        "provider": "open-meteo",
    }


def _wttr天气(lat: float, lon: float) -> dict:
    """第三路兜底：wttr.in 按经纬度取当前天气，字段较少（没有天气代码和更新时间），描述文字再交给 _图标 归一。"""
    data = _请求_json(f"https://wttr.in/{lat},{lon}?format=j1", timeout=8)
    current = (data.get("current_condition") or [{}])[0]
    desc = ((current.get("weatherDesc") or [{}])[0].get("value")) or ""
    icon_key, emoji = _图标(desc)
    return {
        "temperature": current.get("temp_C"),
        "humidity": current.get("humidity"),
        "weather": icon_key,
        "weather_code": "",
        "weather_text": desc or "天气",
        "emoji": emoji,
        "wind": "",
        "precipitation": current.get("precipMM"),
        "update_time": "",
    }


def _观测转结果(observe: dict, lat: float, lon: float, city: str, source: str) -> dict:
    """把三路数据源的返回字段统一成前端要的结构：图标键、中文天气、昼夜、温度（整数就不带小数点）、季节、湿度、风、降水、数据来源。"""
    open_meteo = observe.get("provider") == "open-meteo"
    if open_meteo:
        meta = _WMO.get(int(observe.get("weather_code")))
        if meta:
            icon_key, condition, emoji = meta
        else:
            icon_key, emoji = _图标(observe.get("weather") or "")
            condition = observe.get("weather") or "天气"
    else:
        code = str(observe.get("weather_code") or "").zfill(2)
        meta = _天气代码.get(code)
        if meta:
            icon_key, condition, emoji = meta
        else:
            icon_key, emoji = _图标(observe.get("weather") or observe.get("weather_text") or "")
            condition = observe.get("weather") or observe.get("weather_text") or "天气"
    observed = _观测日期(observe.get("update_time") or "")
    is_day = bool(observe.get("is_day")) if open_meteo else 6 <= observed.hour < 18
    # 晚上还显示太阳会很奇怪，晴天在夜间换成月亮
    if not is_day and icon_key == "clear":
        emoji = "🌙"
    season = 季节信息(observed.month)
    temperature = observe.get("temperature") or observe.get("degree")
    try:
        temperature = round(float(temperature), 1)
        if temperature == int(temperature):
            temperature = int(temperature)
    except Exception:
        temperature = None
    humidity = str(observe.get("humidity") or "").strip()
    return {
        "ok": True,
        "date": observed.strftime("%Y-%m-%d"),
        "time": observed.strftime("%H:%M"),
        "season": season["season"],
        "seasonName": season["seasonName"],
        "seasonEmoji": season["seasonEmoji"],
        "iconKey": icon_key,
        "condition": condition,
        "emoji": emoji,
        "isDay": is_day,
        "temperature": temperature,
        "humidity": humidity,
        "wind": observe.get("wind") or "",
        "precipitation": observe.get("precipitation") or "",
        "city": city or DEFAULT_CITY,
        "locationSource": source,
        "provider": "Open-Meteo" if open_meteo else ("腾讯天气" if observe.get("update_time") else "wttr.in"),
        "updatedAt": observed.strftime("%Y-%m-%d %H:%M"),
    }


def _无天气结果(lat: float, lon: float, city: str, source: str) -> dict:
    """三路全部失败时的兜底：只返回日期、时间和季节，温度留空并标记 fallback=true，宁可显示“天气暂未获取”也不编造温度。"""
    now = datetime.now()
    season = 季节信息(now.month)
    return {
        "ok": False,
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M"),
        "season": season["season"],
        "seasonName": season["seasonName"],
        "seasonEmoji": season["seasonEmoji"],
        "iconKey": "partly",
        "condition": "天气暂未获取",
        "emoji": "⛅",
        "isDay": 6 <= now.hour < 18,
        "temperature": None,
        "humidity": "",
        "wind": "",
        "precipitation": "",
        "city": city or DEFAULT_CITY,
        "locationSource": source,
        "provider": "",
        "updatedAt": now.strftime("%Y-%m-%d %H:%M"),
        "fallback": True,
    }


@router.get("/current")
def current_weather(
    lat: float | None = Query(None, ge=-90, le=90),
    lon: float | None = Query(None, ge=-180, le=180),
    province: str | None = Query(None, max_length=30),
    city: str | None = Query(None, max_length=30),
    district: str | None = Query(None, max_length=30),
):
    """有定位就用定位反查城市；手选城市时按城市/区县取天气；都没有默认重庆。"""
    # 方法：多源降级取天气：腾讯天气 → open-meteo → wttr.in，任一成功即返回，并缓存 30 分钟；有经纬度时反查区县名。
    use_manual = bool((city or "").strip())
    use_gps = (not use_manual) and lat is not None and lon is not None
    if use_manual:
        source = "manual"
    elif use_gps:
        source = "gps"
    else:
        source = "default"
        lat, lon = DEFAULT_LAT, DEFAULT_LON

    city = (city or "").strip().rstrip("市")
    province = (province or "").strip()
    district = (district or "").strip()

    if use_manual:
        point = _城市坐标(province, city, district)
        if point:
            lat, lon, _ = point
        else:
            lat, lon = DEFAULT_LAT, DEFAULT_LON

    key = f"{source}:{province}:{city}:{district}:{round(float(lat or 0), 2)}:{round(float(lon or 0), 2)}"
    cached = _天气缓存.get(key)
    # 同一城市同一坐标 10 分钟内复用缓存，首页反复刷新不会把三家接口都打一遍
    if cached and time.monotonic() - cached[0] < _CACHE_SECONDS:
        return {"data": {**cached[1], "cached": True}}

    if use_manual:
        province = province or (city + "市")
    elif use_gps:
        city, province = DEFAULT_CITY, "重庆市"
        try:
            place = _反向查城市(float(lat), float(lon))
            city = place["city"] or DEFAULT_CITY
            province = place["province"] or "重庆市"
        except Exception:
            pass
    else:
        city, province = DEFAULT_CITY, "重庆市"

    result = None
    try:
        observe = _open_meteo(float(lat), float(lon))
        result = _观测转结果(observe, float(lat), float(lon), city, source)
    except Exception:
        try:
            observe = _腾讯天气(province, city)
            result = _观测转结果(observe, float(lat), float(lon), city, source)
        except Exception:
            try:
                observe = _wttr天气(float(lat), float(lon))
                result = _观测转结果(observe, float(lat), float(lon), city, source)
            except Exception:
                result = _无天气结果(float(lat), float(lon), city, source)

    if use_manual:
        result["district"] = district
        result["province"] = province
        result["regionLabel"] = " · ".join(x for x in (city, district) if x)
    _天气缓存[key] = (time.monotonic(), result)
    return {"data": result}

"""通用小工具"""
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any


def num(value: Any, default: float = 0.0) -> float:
    """把 Decimal / None / 字符串统一转成 float"""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def r1(value: Any) -> float:
    """保留 1 位小数"""
    return round(num(value), 1)


def today_str() -> str:
    """今天的日期字符串（YYYY-MM-DD），全项目统计口径统一用它，避免各处自己取时间。"""
    return date.today().isoformat()


def day_str(offset: int = 0) -> str:
    """把任意日期/时间对象格式化成 YYYY-MM-DD 字符串。"""
    return (date.today() + timedelta(days=offset)).isoformat()


def date_of(value: Any) -> str:
    """把 datetime / date / 字符串统一成 YYYY-MM-DD"""
    if not value:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)[:10]


def parse_tags(value: Any) -> list[str]:
    """tags 字段可能是 JSON 数组、逗号串或 NULL"""
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [str(x) for x in value]
    text = str(value).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(x) for x in parsed]
    except json.JSONDecodeError:
        pass
    return [x for x in re.split(r"[，,、\s]+", text) if x]


def month_day(value: str) -> str:
    """2026-11-06 → 11/6"""
    parts = value.split("-")
    if len(parts) == 3:
        return f"{int(parts[1])}/{int(parts[2])}"
    return value


def clamp(value: Any, low: float, high: float, default: float) -> float:
    """把数值夹在上下限之间，营养目标、预算、分页大小这类地方都用它兜底，防止前端传极端值算出离谱结果。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v <= 0:
        return default
    return round(min(max(v, low), high), 1)

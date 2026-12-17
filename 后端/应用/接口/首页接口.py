"""首页：由后台按用户这次登录的时间生成暖心话，用户自己不能换。"""
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends

from ..数据库连接.连接 import one, rows
from ..安全 import optional_user_id

router = APIRouter(prefix="/api/home", tags=["home"])

温暖尾句 = [
    "今天也要好好吃饭",
    "先照顾好自己，再忙别的",
    "慢慢吃，别赶时间",
    "热乎的一餐，比什么都实在",
    "愿你今天有胃口，也有好心情",
    "记得喝水，别让身体等太久",
    "吃饱了，才有力气过今天",
    "不想太多，先把这一餐吃好",
]


def _问候(hour: int) -> str:
    """按当前钟点换算成中文问候语：5 点前算夜深，9 点前早上好，12 点前上午好，14 点前午安，18 点前下午好，23 点前晚上好，之后又回到夜深。"""
    if hour < 5:
        return "夜深了"
    if hour < 9:
        return "早上好"
    if hour < 12:
        return "上午好"
    if hour < 14:
        return "午安"
    if hour < 18:
        return "下午好"
    if hour < 23:
        return "晚上好"
    return "夜深了"


def _日期差(now: date, before: date) -> int:
    """求两个日期相差几天，负数一律按 0 处理，避免库里时间字段脏数据算出负的“多久没见”。"""
    return max(0, (now - before).days)


def _登录间隔文案(gap: int, 首次: bool) -> str:
    """把“距上次登录多少天”翻译成一句人话：首次登录说第一次见面，30 天以上、7 天以上、2 天以上、正好昨天各有一句，当天再来就是又见面了。"""
    if 首次:
        return "第一次见面"
    if gap >= 30:
        return "好久没见，今天先照顾好自己"
    if gap >= 7:
        return "好久不见"
    if gap >= 2:
        return "几天没见"
    if gap == 1:
        return "昨天见过"
    return "又见面了"


@router.get("/warm-message")
def warm_message(user_id: Optional[int] = Depends(optional_user_id)):
    """后台自动换：当天登录过按这次登录换；没登录也至少每天换一次，用户不能手动点。"""
    # 方法：暖心话：按距离上次登录的间隔挑一句（同一次登录内稳定），文案在服务端统一维护。
    now = datetime.now()

    if not user_id:
        seed = now.date().toordinal()
        return {"data": {
            "message": _问候(now.hour) + "。" + 温暖尾句[seed % len(温暖尾句)] + "。",
            "auto": True,
            "loginAt": None,
            "previousLoginAt": None,
            "gapDays": None,
        }}

    user = one(
        "SELECT id, nickname, created_at, last_login_at, last_seen_at "
        "FROM `用户账号` WHERE id = :uid",
        {"uid": user_id},
    )
    if not user:
        return {"data": {
            "message": _问候(now.hour) + "。" + 温暖尾句[now.day % len(温暖尾句)] + "。",
            "auto": True,
            "loginAt": None,
            "previousLoginAt": None,
            "gapDays": None,
        }}

    login_at = user.get("last_login_at") or user.get("created_at") or now
    if not isinstance(login_at, datetime):
        try:
            login_at = datetime.fromisoformat(str(login_at))
        except ValueError:
            login_at = now

    # 最近两次登录记录：最新一条是本次登录，上一条才是“上次来”
    登录记录 = rows(
        "SELECT action, created_at FROM `用户操作日志` "
        "WHERE user_id = :uid AND action IN ('登录', '微信登录') "
        "ORDER BY created_at DESC, id DESC LIMIT 2",
        {"uid": user_id},
    )
    上次登录 = 登录记录[1]["created_at"] if len(登录记录) > 1 else None
    if 上次登录 and not isinstance(上次登录, datetime):
        try:
            上次登录 = datetime.fromisoformat(str(上次登录))
        except ValueError:
            上次登录 = None

    registered_at = user.get("created_at")
    if not isinstance(registered_at, datetime):
        registered_at = login_at
    首次 = not 上次登录 and _日期差(login_at.date(), registered_at.date()) <= 1

    # 没有更早的登录记录时，用注册时间当作“上一次来”，避免第一次登录就永远显示“又见面了”
    基准时间 = 上次登录 or registered_at
    gap = _日期差(login_at.date(), 基准时间.date())
    状态 = _登录间隔文案(gap, 首次)

    # 当天登录过就按这次登录换；当天没登录也至少每天换一次，不用等用户手动点
    选取时间 = login_at if login_at.date() == now.date() else datetime.combine(now.date(), datetime.min.time())
    # 用“日期序号 ×5”而不是时间戳：86400 能被 8 整除，直接用秒会让相邻两天落到同一句
    seed = 选取时间.date().toordinal() * 5 + int(user_id) * 37
    尾句 = 温暖尾句[abs(seed) % len(温暖尾句)]

    return {"data": {
        "message": _问候(now.hour) + "，" + 状态 + "。" + 尾句 + "。",
        "auto": True,
        "loginAt": login_at.isoformat(sep=" ", timespec="seconds"),
        "previousLoginAt": 上次登录.isoformat(sep=" ", timespec="seconds") if 上次登录 else None,
        "gapDays": gap,
    }}

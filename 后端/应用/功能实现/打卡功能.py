"""营养打卡：连续天数、累计天数、徽章

打卡日 = 当天有饮食记录，或当天手动点过「打卡」。
徽章按「连续天数」和「累计天数」两类发，前端只负责展示。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from ..数据库连接.连接 import execute, one, rows
from ..工具函数 import today_str

徽章定义 = [
    ("first", "初次打卡", "🌱", "累计 1 天", 1, "total"),
    ("three", "三日坚持", "🔥", "连续 3 天", 3, "streak"),
    ("week", "一周不断", "📅", "连续 7 天", 7, "streak"),
    ("half", "半月达人", "🌿", "连续 14 天", 14, "streak"),
    ("month", "月度自律", "🏅", "连续 30 天", 30, "streak"),
    ("twoMonth", "双月坚持", "💎", "连续 60 天", 60, "streak"),
    ("hundred", "百天王者", "👑", "连续 100 天", 100, "streak"),
    ("total30", "记录达人", "📔", "累计 30 天", 30, "total"),
    ("total60", "食堂常客", "🍚", "累计 60 天", 60, "total"),
    ("total100", "百天纪念", "🎖", "累计 100 天", 100, "total"),
    # 多场景徽章：吃饭、早餐、尝鲜、社区、运动、档案、预算、蔬菜
    ("mealFirst", "第一餐", "🍽", "记录 1 餐", 1, "scene"),
    ("meal30", "食堂常客·餐", "🍱", "累计 30 餐", 30, "scene"),
    ("breakfast7", "早餐自律", "🌅", "早餐记录 7 天", 7, "scene"),
    ("variety20", "尝鲜达人", "🥢", "吃过 20 种菜", 20, "scene"),
    ("post1", "首发分享", "📣", "发布 1 条动态", 1, "scene"),
    ("post10", "社区活跃", "💬", "发布 10 条动态", 10, "scene"),
    ("exercise7", "运动打卡", "🏃", "运动 7 天", 7, "scene"),
    ("profileDone", "档案完整", "🧾", "身高体重都填", 1, "scene"),
    ("budgetSet", "预算管家", "💰", "设置餐费预算", 1, "scene"),
    ("early7", "早起吃饭", "🌤", "9 点前早餐 7 次", 7, "scene"),
    ("veggie7", "蔬菜达人", "🥬", "7 天吃到蔬菜", 7, "scene"),
]

# 前端徽章舞台配色，不同等级呈现不同金属质感
徽章主题 = {
    "first": "sprout",
    "three": "flame",
    "week": "sky",
    "half": "jade",
    "month": "amber",
    "twoMonth": "sapphire",
    "hundred": "royal",
    "total30": "paper",
    "total60": "rice",
    "total100": "ruby",
    "mealFirst": "rice",
    "meal30": "amber",
    "breakfast7": "sky",
    "variety20": "jade",
    "post1": "paper",
    "post10": "sky",
    "exercise7": "flame",
    "profileDone": "jade",
    "budgetSet": "amber",
    "early7": "sprout",
    "veggie7": "jade",
}


def 建表():
    """建 打卡记录 和 用户勋章 两张表（IF NOT EXISTS），并补字段，启动时调用。"""
    execute("""
        CREATE TABLE IF NOT EXISTS `打卡记录` (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            check_date DATE NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uk_user_check (user_id, check_date)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS `用户勋章` (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            badge_key VARCHAR(32) NOT NULL,
            earned_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            notified TINYINT DEFAULT 0,
            UNIQUE KEY uk_user_badge (user_id, badge_key)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    # 主页佩戴的徽章，空值表示不佩戴
    if not rows("SHOW COLUMNS FROM `用户账号` LIKE 'worn_badge'"):
        execute("ALTER TABLE `用户账号` ADD COLUMN worn_badge VARCHAR(32) NULL AFTER avatar_url")


def 徽章信息(key: str | None) -> dict | None:
    """按 key 返回徽章展示信息"""
    if not key:
        return None
    for item_key, 名, 图标, 条件, 阈值, 类型 in 徽章定义:
        if item_key == key:
            return {
                "key": item_key,
                "name": 名,
                "icon": 图标,
                "condition": 条件,
                "target": 阈值,
                "type": 类型,
                "theme": 徽章主题.get(item_key, "sprout"),
            }
    return None


def _获得记录(user_id: int) -> dict[str, dict]:
    """把该用户已获得的徽章读成 key → 记录 的字典，判断新徽章、佩戴状态都基于它。"""
    try:
        data = rows(
            "SELECT badge_key, earned_at, notified FROM `用户勋章` WHERE user_id = :uid",
            {"uid": user_id},
        )
    except Exception:
        return {}
    return {r["badge_key"]: r for r in data}


def _场景进度(user_id: int) -> dict[str, int]:
    """多场景徽章进度：吃饭、早餐、尝鲜、社区、运动、档案、预算、蔬菜"""
    out = {k: 0 for k in (
        "mealFirst", "meal30", "breakfast7", "variety20", "post1", "post10",
        "exercise7", "profileDone", "budgetSet", "early7", "veggie7",
    )}
    def 查(sql, params=None):
        try:
            r = one(sql, params or {"uid": user_id}) or {}
            return int(r.get("c") or 0)
        except Exception:
            return 0
    out["mealFirst"] = 查("SELECT COUNT(*) AS c FROM `三餐记录` WHERE user_id = :uid")
    out["meal30"] = out["mealFirst"]
    out["breakfast7"] = 查(
        "SELECT COUNT(DISTINCT meal_date) AS c FROM `三餐记录` "
        "WHERE user_id = :uid AND meal_type = 'breakfast'"
    )
    out["variety20"] = 查(
        "SELECT COUNT(DISTINCT mi.dish_name) AS c FROM `餐次明细` mi "
        "JOIN `三餐记录` mr ON mr.id = mi.meal_record_id WHERE mr.user_id = :uid"
    )
    out["post1"] = 查("SELECT COUNT(*) AS c FROM `社区帖子` WHERE user_id = :uid")
    out["post10"] = out["post1"]
    out["exercise7"] = 查("SELECT COUNT(DISTINCT log_date) AS c FROM `运动记录` WHERE user_id = :uid")
    out["profileDone"] = 查(
        "SELECT COUNT(*) AS c FROM `健康档案` WHERE user_id = :uid "
        "AND height > 0 AND weight > 0"
    )
    out["budgetSet"] = 查(
        "SELECT COUNT(*) AS c FROM `健康档案` WHERE user_id = :uid AND ("
        "meal_budget > 0 OR meal_budget_breakfast > 0 OR meal_budget_lunch > 0 OR meal_budget_dinner > 0)"
    )
    out["early7"] = 查(
        "SELECT COUNT(*) AS c FROM `三餐记录` WHERE user_id = :uid "
        "AND meal_type = 'breakfast' AND TIME(created_at) < '09:00:00'"
    )
    out["veggie7"] = 查(
        "SELECT COUNT(DISTINCT mr.meal_date) AS c FROM `餐次明细` mi "
        "JOIN `三餐记录` mr ON mr.id = mi.meal_record_id "
        "JOIN `菜品` d ON d.name = mi.dish_name "
        "WHERE mr.user_id = :uid AND d.category = '素菜'"
    )
    return out


def _同步徽章(user_id: int, 最长连续: int, 累计: int, 场景: dict[str, int] | None = None) -> None:
    """把已经达成的徽章永久记下来；连续断了也不收回"""
    # 方法：徽章解锁：连续天数与累计天数两类门槛分别比对，跨过门槛即发徽章并记录解锁时间。
    for key, 名, 图标, 条件, 阈值, 类型 in 徽章定义:
        当前 = 最长连续 if 类型 == "streak" else (累计 if 类型 == "total" else (场景 or {}).get(key, 0))
        if 当前 >= 阈值:
            execute(
                """INSERT IGNORE INTO `用户勋章` (user_id, badge_key, notified)
                   VALUES (:uid, :key, 0)""",
                {"uid": user_id, "key": key},
            )


def _新徽章(user_id: int, 记录: dict[str, dict]) -> list[dict]:
    """还没通知过的徽章，按含金量从低到高排"""
    新 = []
    for key, 名, 图标, 条件, 阈值, 类型 in 徽章定义:
        info = 记录.get(key)
        if not info or int(info.get("notified") or 0):
            continue
        detail = 徽章信息(key) or {}
        detail["earnedAt"] = str(info.get("earned_at") or "")[:10]
        新.append(detail)
    return 新


def 标记徽章已展示(user_id: int) -> int:
    """关闭动态展示后标记，避免下次进页面重复弹出"""
    return execute(
        "UPDATE `用户勋章` SET notified = 1 WHERE user_id = :uid AND notified = 0",
        {"uid": user_id},
    )["rowcount"]


def 佩戴徽章(user_id: int, badge_key: str | None) -> dict:
    """主页佩戴/取消佩戴；只能佩戴自己已经获得的徽章"""
    key = (badge_key or "").strip()
    if key:
        记录 = _获得记录(user_id)
        if key not in 记录:
            return {"ok": False, "message": "这枚徽章还没有获得"}
    execute("UPDATE `用户账号` SET worn_badge = :key WHERE id = :uid", {"key": key or None, "uid": user_id})
    return {"ok": True, "message": "已取消佩戴" if not key else "徽章已佩戴", "wornBadge": 徽章信息(key)}


def _打卡日(user_id: int) -> list[str]:
    """有饮食记录的日期 + 手动打卡日期，去重后倒序"""
    days = set()
    for r in rows("SELECT DISTINCT meal_date FROM `三餐记录` WHERE user_id = :uid", {"uid": user_id}):
        days.add(str(r["meal_date"])[:10])
    try:
        for r in rows("SELECT check_date FROM `打卡记录` WHERE user_id = :uid", {"uid": user_id}):
            days.add(str(r["check_date"])[:10])
    except Exception:
        pass
    return sorted(days, reverse=True)


def _连续(days: list[str], start: date) -> int:
    """从指定日期往回数连续打卡天数，中间断一天就停。"""
    # 方法：连续天数：从今天往前逐日回看饮食/打卡记录，遇到断点即停。
    集合 = set(days)
    n = 0
    日 = start
    while 日.isoformat() in 集合:
        n += 1
        日 -= timedelta(days=1)
    return n


def _最长连续(days: list[str]) -> int:
    """遍历全部打卡日期求历史最长连续天数，徽章评级用。"""
    if not days:
        return 0
    ordered = sorted(set(days))
    最长 = 当前 = 1
    for i in range(1, len(ordered)):
        if (date.fromisoformat(ordered[i]) - date.fromisoformat(ordered[i - 1])).days == 1:
            当前 += 1
        else:
            当前 = 1
        最长 = max(最长, 当前)
    return 最长


def 汇总(user_id: int) -> dict:
    """打卡页总览：今天是否已打、当前连续、历史最长、累计天数、已获得与未获得徽章、当前佩戴徽章、待展示的新徽章。"""
    # 方法：打卡汇总：连续天数、累计天数、已获得徽章、下一枚徽章进度一次算全。
    days = _打卡日(user_id)
    今天 = date.today()
    今天已打卡 = 今天.isoformat() in set(days)
    # 今天没打卡时，连续天数仍从昨天往前算，避免显示成 0
    连续 = _连续(days, 今天) if 今天已打卡 else _连续(days, 今天 - timedelta(days=1))
    累计 = len(days)
    最长 = _最长连续(days)

    场景 = _场景进度(user_id)
    _同步徽章(user_id, 最长, 累计, 场景)
    获得记录 = _获得记录(user_id)
    worn_row = one("SELECT worn_badge FROM `用户账号` WHERE id = :uid", {"uid": user_id}) or {}
    worn_key = worn_row.get("worn_badge")
    if worn_key and worn_key not in 获得记录:
        # 数据异常时兜底清掉，避免佩戴一枚不存在的徽章
        execute("UPDATE `用户账号` SET worn_badge = NULL WHERE id = :uid", {"uid": user_id})
        worn_key = None

    徽章 = []
    for key, 名, 图标, 条件, 阈值, 类型 in 徽章定义:
        当前值 = 连续 if 类型 == "streak" else (累计 if 类型 == "total" else 场景.get(key, 0))
        记录 = 获得记录.get(key)
        已获得 = bool(记录)
        进度 = 100 if 已获得 else (min(round(当前值 / 阈值 * 100), 100) if 阈值 else 100)
        徽章.append({
            "key": key, "name": 名, "icon": 图标, "condition": 条件,
            "earned": 已获得, "progress": 进度, "current": 当前值, "target": 阈值,
            "remaining": 0 if 已获得 else max(阈值 - 当前值, 0), "type": 类型,
            "theme": 徽章主题.get(key, "sprout"),
            "earnedAt": str((记录 or {}).get("earned_at") or "")[:10],
            "worn": bool(worn_key and key == worn_key),
        })
    下一枚 = next((b for b in 徽章 if not b["earned"]), None)

    # 最近 7 天，给打卡页显示小圆点
    近七天 = []
    for offset in range(6, -1, -1):
        日 = 今天 - timedelta(days=offset)
        近七天.append({
            "date": 日.isoformat(),
            "weekday": "一二三四五六日"[日.weekday()],
            "done": 日.isoformat() in set(days),
            "today": offset == 0,
        })

    # 今日奖罚提醒：不扣徽章，只在打卡页提示今天哪一项需要收一收
    今日提醒 = []
    try:
        今日 = one(
            "SELECT COALESCE(SUM(total_calories),0) AS cal, COALESCE(SUM(total_sodium),0) AS sodium, "
            "COALESCE(SUM(total_fiber),0) AS fiber, COALESCE(SUM(total_protein),0) AS protein "
            "FROM `三餐记录` WHERE user_id = :uid AND meal_date = :d",
            {"uid": user_id, "d": today_str()},
        ) or {}
        餐次 = {r["meal_type"] for r in rows(
            "SELECT DISTINCT meal_type FROM `三餐记录` WHERE user_id = :uid AND meal_date = :d",
            {"uid": user_id, "d": today_str()},
        )}
        if float(今日.get("sodium") or 0) > 2200:
            今日提醒.append({"level": "warn", "title": "今天钠偏高", "text": "已超过 2200mg，下一餐少酱油、少腌菜，多喝白水。"})
        if float(今日.get("fiber") or 0) < 10 and float(今日.get("cal") or 0) > 600:
            今日提醒.append({"level": "warn", "title": "蔬菜纤维不够", "text": "今天纤维不到 10g，下一餐加一份绿叶菜或豆制品。"})
        if datetime.now().hour >= 10 and "breakfast" not in 餐次:
            今日提醒.append({"level": "miss", "title": "早餐漏吃", "text": "早餐没记录，推荐页会把这餐的热量和蛋白顺延到午餐。"})
        if float(今日.get("cal") or 0) > 2600:
            今日提醒.append({"level": "warn", "title": "总热量偏高", "text": "今天已经超过 2600 千卡，晚餐走清淡路线，别再加油炸。"})
    except Exception:
        pass

    return {
        "streak": 连续,
        "penalties": 今日提醒,
        "total": 累计,
        "maxStreak": 最长,
        "todayDone": 今天已打卡,
        "earnedCount": sum(1 for b in 徽章 if b["earned"]),
        "badges": 徽章,
        "wornBadge": 徽章信息(worn_key),
        "newBadges": _新徽章(user_id, 获得记录),
        "nextBadge": 下一枚,
        "recent": 近七天,
        "tip": ("今天已经打卡，明天继续保持～" if 今天已打卡
                else ("今天还没打卡，记一餐或点一下打卡都算" if 连续 else "从今天开始，先来第一枚徽章 🌱")),
    }


def 打卡(user_id: int) -> dict:
    """写一条今日打卡记录（唯一索引保证一天一条），然后按新的连续天数和累计天数结算徽章，返回最新汇总。"""
    # 方法：打卡判定：当天有饮食记录或手动打卡都算打卡日，重复打卡幂等不重复计数。
    try:
        execute("""INSERT INTO `打卡记录` (user_id, check_date) VALUES (:uid, :d)
                   ON DUPLICATE KEY UPDATE check_date = VALUES(check_date)""",
                {"uid": user_id, "d": today_str()})
    except Exception as exc:
        return {"ok": False, "message": f"打卡失败：{exc}"}
    data = 汇总(user_id)
    return {"ok": True, "message": "打卡成功", "data": data}

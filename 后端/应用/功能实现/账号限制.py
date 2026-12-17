"""账号治理：禁言、私信封禁、封号

三条限制互相独立，互不牵连：
- 禁言只挡「社区发言」（发帖、评论、分享），浏览、点赞、记饮食、看报告都不受影响
- 私信封禁只挡「发送私信」，历史会话仍可查看
- 封号沿用 users.account_status，登录时统一拦截

到期判断全部交给数据库 NOW() 比较，不建定时任务：
禁言到期后 muted 自动变 False，字段留着只为让管理端看到上次的处理记录。
"""
from __future__ import annotations

from ..数据库连接.连接 import execute, one
from .扩展数据 import 记录用户动态

_状态查询 = """
    SELECT id, username, nickname, account_status, COALESCE(status_reason, '') AS status_reason,
           (mute_until IS NOT NULL AND mute_until > NOW()) AS muted,
           DATE_FORMAT(mute_until, '%Y-%m-%d %H:%i') AS mute_until_text,
           COALESCE(mute_reason, '') AS mute_reason,
           (COALESCE(dm_ban, 0) = 1 AND (dm_ban_until IS NULL OR dm_ban_until > NOW())) AS dm_banned,
           DATE_FORMAT(dm_ban_until, '%Y-%m-%d %H:%i') AS dm_ban_until_text,
           COALESCE(dm_ban_reason, '') AS dm_ban_reason,
           (mute_until IS NOT NULL AND mute_until > NOW()) AS mute_flag
    FROM `用户账号` WHERE id = :uid
"""


def _存在(user_id: int) -> dict:
    """确认账号存在，不存在抛 LookupError，避免对不存在的人设置限制。"""
    row = one("SELECT id, username, nickname FROM `用户账号` WHERE id = :uid", {"uid": int(user_id)})
    if not row:
        raise LookupError("账号不存在")
    return row


def _审计(动作: str, user_id: int, 目标: str, 说明: str) -> None:
    """管理端审计 + 用户时间线各写一条，两边都能追溯"""
    try:
        execute("""
            INSERT INTO `管理员审计` (action, target, detail, operator)
            VALUES (:action, :target, :detail, 'admin')
        """, {"action": 动作[:48], "target": 目标[:120], "detail": 说明[:500]})
    except Exception:
        pass
    try:
        记录用户动态(int(user_id), 动作, 目标, 说明, "/api/admin/users", "POST")
    except Exception:
        pass


def 状态(user_id: int) -> dict:
    """单个账号的完整限制状态；前端和管理台共用这一份口径"""
    row = one(_状态查询, {"uid": int(user_id)})
    if not row:
        raise LookupError("账号不存在")
    封号 = (row.get("account_status") or "active") not in ("", "active")
    禁言 = bool(row.get("muted"))
    禁私信 = bool(row.get("dm_banned"))
    return {
        "userId": row["id"],
        "username": row.get("username") or "",
        "nickname": row.get("nickname") or "",
        "accountStatus": "banned" if 封号 else "active",
        "statusReason": row.get("status_reason") or "",
        "muted": 禁言,
        "muteUntil": row.get("mute_until_text") or "",
        "muteReason": row.get("mute_reason") or "",
        "dmBanned": 禁私信,
        "dmBanUntil": row.get("dm_ban_until_text") or "",
        "dmBanReason": row.get("dm_ban_reason") or "",
        "restricted": bool(封号 or 禁言 or 禁私信),
    }


def 断言可发言(user_id: int) -> None:
    """社区发帖 / 评论 / 分享前调用，被限制就抛 PermissionError（接口层转 403）"""
    # 方法：发言拦截：禁言到期时间与数据库 NOW() 比较，未到期直接抛错。
    try:
        info = 状态(user_id)
    except LookupError:
        raise PermissionError("账号不存在或已被删除")
    if info["accountStatus"] == "banned":
        raise PermissionError("账号已被封禁，无法在社区发言")
    if info["muted"]:
        到 = info["muteUntil"] or "管理员解除后"
        raise PermissionError(f"你已被禁言，{到} 才能再次发言")


def 断言可私信(user_id: int) -> None:
    """发送私信前调用"""
    # 方法：私信拦截：私信封禁到期时间同样交给数据库比较，历史会话不受影响。
    try:
        info = 状态(user_id)
    except LookupError:
        raise PermissionError("账号不存在或已被删除")
    if info["accountStatus"] == "banned":
        raise PermissionError("账号已被封禁，无法发送私信")
    if info["dmBanned"]:
        if info["dmBanUntil"]:
            raise PermissionError(f"你的私信功能已被限制，{info['dmBanUntil']} 恢复")
        raise PermissionError("你的私信功能已被永久限制，需管理员解除后恢复")


def 设置禁言(user_id: int, days: int, reason: str = "", operator: str = "admin") -> dict:
    """禁言 N 天（1~3650），到期自动失效"""
    user = _存在(user_id)
    try:
        days = int(days)
    except (TypeError, ValueError):
        raise ValueError("禁言天数必须是整数")
    if days < 1:
        raise ValueError("禁言天数至少 1 天")
    days = min(days, 3650)
    原因 = (reason or "").strip()[:200] or "违反社区规范"
    execute(f"""
        UPDATE `用户账号`
        SET mute_until = DATE_ADD(NOW(), INTERVAL {days} DAY), mute_reason = :reason
        WHERE id = :uid
    """, {"reason": 原因, "uid": int(user_id)})
    说明 = f"禁言 {days} 天，原因：{原因}"
    _审计("禁言账号", int(user_id), f"{user.get('username') or ''}#{user_id}", 说明)
    return {**状态(user_id), "message": f"已禁言 {days} 天"}


def 解除禁言(user_id: int, operator: str = "admin") -> dict:
    """清空禁言到期时间和原因，记一条审计。"""
    user = _存在(user_id)
    execute("UPDATE `用户账号` SET mute_until = NULL, mute_reason = '' WHERE id = :uid", {"uid": int(user_id)})
    _审计("解除禁言", int(user_id), f"{user.get('username') or ''}#{user_id}", "管理员解除禁言")
    return {**状态(user_id), "message": "已解除禁言"}


def 设置私信封禁(user_id: int, days: int = 0, reason: str = "", operator: str = "admin") -> dict:
    """封禁私信：days<=0 表示永久，直到管理员解除"""
    user = _存在(user_id)
    try:
        days = int(days or 0)
    except (TypeError, ValueError):
        days = 0
    原因 = (reason or "").strip()[:200] or "骚扰他人"
    if days > 0:
        days = min(days, 3650)
        execute(f"""
            UPDATE `用户账号`
            SET dm_ban = 1, dm_ban_until = DATE_ADD(NOW(), INTERVAL {days} DAY), dm_ban_reason = :reason
            WHERE id = :uid
        """, {"reason": 原因, "uid": int(user_id)})
        说明 = f"封禁私信 {days} 天，原因：{原因}"
        文案 = f"已封禁私信 {days} 天"
    else:
        execute("""
            UPDATE `用户账号` SET dm_ban = 1, dm_ban_until = NULL, dm_ban_reason = :reason
            WHERE id = :uid
        """, {"reason": 原因, "uid": int(user_id)})
        说明 = f"永久封禁私信，原因：{原因}"
        文案 = "已永久封禁私信"
    _审计("封禁私信", int(user_id), f"{user.get('username') or ''}#{user_id}", 说明)
    return {**状态(user_id), "message": 文案}


def 解除私信封禁(user_id: int, operator: str = "admin") -> dict:
    """清空私信封禁标记和到期时间，记一条审计。"""
    user = _存在(user_id)
    execute("""
        UPDATE `用户账号` SET dm_ban = 0, dm_ban_until = NULL, dm_ban_reason = ''
        WHERE id = :uid
    """, {"uid": int(user_id)})
    _审计("解除私信封禁", int(user_id), f"{user.get('username') or ''}#{user_id}", "管理员恢复私信功能")
    return {**状态(user_id), "message": "已恢复私信功能"}


def 设置账号状态(user_id: int, status: str, reason: str = "", operator: str = "admin") -> dict:
    """封号 / 解封；封号后登录会被拦下"""
    user = _存在(user_id)
    目标 = (status or "").strip().lower()
    if 目标 not in ("active", "banned"):
        raise ValueError("账号状态只能是 active 或 banned")
    if 目标 == "banned":
        原因 = (reason or "").strip()[:200] or "违反平台规范"
        execute("UPDATE `用户账号` SET account_status = 'banned', status_reason = :reason WHERE id = :uid",
                {"reason": 原因, "uid": int(user_id)})
        _审计("封禁账号", int(user_id), f"{user.get('username') or ''}#{user_id}", f"封号，原因：{原因}")
        文案 = "账号已封禁"
    else:
        execute("UPDATE `用户账号` SET account_status = 'active', status_reason = '' WHERE id = :uid",
                {"uid": int(user_id)})
        _审计("解封账号", int(user_id), f"{user.get('username') or ''}#{user_id}", "管理员解封")
        文案 = "账号已解封"
    return {**状态(user_id), "message": 文案}

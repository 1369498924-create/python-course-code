"""站内通知 + 微信订阅消息的落库与发送"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from ..数据库连接.连接 import execute, one, rows
from ..配置 import (
    WECHAT_TMPL_CHECKIN, WECHAT_TMPL_STREAK, WECHAT_TMPL_COMMENT,
    WECHAT_TMPL_FOLLOW, WECHAT_TMPL_REVIEW,
)
from . import 微信服务


场景模板 = {
    "checkin": lambda: WECHAT_TMPL_CHECKIN,
    "streak": lambda: WECHAT_TMPL_STREAK,
    "comment": lambda: WECHAT_TMPL_COMMENT,
    "follow": lambda: WECHAT_TMPL_FOLLOW,
    "review": lambda: WECHAT_TMPL_REVIEW,
}


def 创建通知(user_id: int, type_: str, actor_id: int | None = None, post_id: int | None = None,
             comment_id: int | None = None, content: str = "") -> None:
    """往 社区通知 写一条：类型、触发人、关联帖子、文案，通知失败不能影响主业务。"""
    # 方法：通知落库：站内通知写库并记录类型、目标、是否已读。
    if not user_id or (actor_id and int(actor_id) == int(user_id)):
        return
    execute("""
        INSERT INTO `社区通知` (user_id, type, actor_id, post_id, comment_id, content)
        VALUES (:uid, :type, :aid, :pid, :cid, :content)
    """, {
        "uid": user_id, "type": type_[:24], "aid": actor_id,
        "pid": post_id, "cid": comment_id, "content": (content or "")[:500],
    })


def 通知列表(user_id: int, limit: int = 50) -> dict:
    """我的通知列表：带未读总数、触发人昵称头像，按时间倒序。"""
    data = rows("""
        SELECT n.*, u.nickname, u.username, u.avatar_url,
               p.content AS post_content, p.image_url AS post_image
        FROM `社区通知` n
        LEFT JOIN `用户账号` u ON u.id = n.actor_id
        LEFT JOIN `社区帖子` p ON p.id = n.post_id
        WHERE n.user_id = :uid
        ORDER BY n.created_at DESC, n.id DESC
        LIMIT :limit
    """, {"uid": user_id, "limit": max(1, min(limit, 100))})
    unread = one("SELECT COUNT(*) AS c FROM `社区通知` WHERE user_id=:uid AND is_read=0",
                 {"uid": user_id}) or {"c": 0}
    return {"data": data, "unread": int(unread.get("c") or 0)}


def 标记已读(user_id: int, notice_id: int | None = None) -> dict:
    """传了通知 id 就只标记这一条，没传就全部标记已读。"""
    if notice_id:
        result = execute("UPDATE `社区通知` SET is_read=1 WHERE id=:id AND user_id=:uid",
                         {"id": notice_id, "uid": user_id})
    else:
        result = execute("UPDATE `社区通知` SET is_read=1 WHERE user_id=:uid AND is_read=0",
                         {"uid": user_id})
    return {"ok": True, "updated": result["rowcount"]}


def 未读数(user_id: int) -> int:
    """我的未读通知数，底部导航红点用。"""
    row = one("SELECT COUNT(*) AS c FROM `社区通知` WHERE user_id=:uid AND is_read=0",
              {"uid": user_id})
    return int((row or {}).get("c") or 0)


def 记录订阅(user_id: int, template_id: str, scene: str, accepted: bool) -> None:
    """记录用户对某个订阅模板的授权结果（同意/拒绝），推送前先查这里再决定发不发。"""
    execute("""
        INSERT INTO `通知订阅` (user_id, template_id, scene, accepted, expires_at)
        VALUES (:uid, :tid, :scene, :accepted, :expires)
        ON DUPLICATE KEY UPDATE accepted=VALUES(accepted), expires_at=VALUES(expires_at), created_at=NOW()
    """, {
        "uid": user_id, "tid": template_id[:80], "scene": scene[:24],
        "accepted": 1 if accepted else 0,
        "expires": datetime.now() + timedelta(days=30),
    })


def 尝试推送(user_id: int, scene: str, data: dict, page: str = "页面/消息中心/消息中心") -> dict:
    """订阅消息是可选能力：没配置或用户没订阅时静默跳过，不能影响主流程"""
    # 方法：推送降级：有 openid 且模板可用才发微信订阅消息，失败只记日志，不影响站内通知。
    try:
        scene = scene if scene in 场景模板 else "checkin"
        tid = 场景模板[scene]()
        if not tid:
            return {"ok": False, "skipped": "未配置模板"}
        sub = one("""
            SELECT accepted FROM `通知订阅`
            WHERE user_id=:uid AND template_id=:tid AND scene=:scene
            ORDER BY id DESC LIMIT 1
        """, {"uid": user_id, "tid": tid, "scene": scene})
        if not sub or not int(sub.get("accepted") or 0):
            return {"ok": False, "skipped": "用户未订阅"}
        user = one("SELECT wechat_openid FROM `用户账号` WHERE id=:uid", {"uid": user_id}) or {}
        openid = user.get("wechat_openid") or ""
        if not openid:
            return {"ok": False, "skipped": "未绑定微信"}
        微信服务.发送订阅消息(openid, tid, data, page)
        execute("""
            INSERT INTO `通知日志` (user_id, template_id, scene, status, payload_json)
            VALUES (:uid, :tid, :scene, 'sent', :payload)
        """, {"uid": user_id, "tid": tid, "scene": scene, "payload": json.dumps(data, ensure_ascii=False)})
        return {"ok": True}
    except Exception as exc:
        try:
            execute("""
                INSERT INTO `通知日志` (user_id, template_id, scene, status, error)
                VALUES (:uid, :tid, :scene, 'failed', :err)
            """, {"uid": user_id, "tid": locals().get("tid", ""), "scene": scene, "err": str(exc)[:500]})
        except Exception:
            pass
        return {"ok": False, "skipped": str(exc)}

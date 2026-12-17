"""私信功能：同学之间一对一收发消息（会话列表 / 聊天记录 / 发送 / 已读）

数据表（首次启动自动创建）：
  private_messages   私信明细（发送人 / 接收人 / 正文或图片地址 / 消息类型 / 是否已读 / 时间）

轻社交规则：
  - 只能给「我关注的人」发私信，未关注时只能查看历史记录
  - 支持 text 文本、emoji 表情、image 图片、voice 语音、file 文件、location 定位、dish 菜品、post 社区帖子八种消息
  - 我发出的消息带已读 / 未读状态，对方打开会话即标为已读
"""
from ..数据库连接.连接 import execute, one, rows
from .社区功能 import friendly_time
from . import 账号限制
import json

最大字数 = 500
消息类型 = {"text", "emoji", "image", "voice", "file", "location", "dish", "post"}

建表语句 = """
CREATE TABLE IF NOT EXISTS `私信消息` (
    id INT AUTO_INCREMENT PRIMARY KEY,
    sender_id INT NOT NULL,
    receiver_id INT NOT NULL,
    content VARCHAR(500) NOT NULL,
    msg_type VARCHAR(20) NOT NULL DEFAULT 'text',
    is_read TINYINT(1) NOT NULL DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_sender (sender_id),
    INDEX idx_receiver (receiver_id, is_read)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def 建表():
    """建 私信消息 表（IF NOT EXISTS），启动时调用。"""
    execute(建表语句)


def 确保字段():
    """老库升级：私信表补消息类型（text / emoji / image）"""
    col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '私信消息' "
        "AND column_name = 'msg_type'"
    )
    if not col or col["c"] == 0:
        execute("ALTER TABLE `私信消息` ADD COLUMN msg_type VARCHAR(20) NOT NULL DEFAULT 'text'")


def _是否关注(user_id: int, peer_id: int) -> bool:
    """判断我有没有关注对方，单向。"""
    return bool(one(
        "SELECT 1 AS ok FROM `社区关注` "
        "WHERE follower_id = :uid AND following_id = :pid",
        {"uid": user_id, "pid": peer_id},
    ))


def _是否互关(user_id: int, peer_id: int) -> bool:
    """判断双方是否互相关注；只有互关或对方放开了设置，才允许给陌生人发私信。"""
    return _是否关注(user_id, peer_id) and _是否关注(peer_id, user_id)


def _摘要(row: dict) -> str:
    """会话列表里最后一条的展示文案"""
    kind = (row.get("msg_type") or "text").lower()
    if kind == "image":
        return "[图片]"
    if kind == "voice":
        return "[语音]"
    if kind == "file":
        return "[文件]"
    if kind == "location":
        return "[位置]"
    if kind == "dish":
        return "[菜品]"
    if kind == "post":
        return "[帖子]"
    if kind == "emoji":
        return "[表情] " + (row.get("content") or "")
    return row.get("content") or ""



def _名字(row: dict) -> str:
    """优先显示我给对方设置的备注，没有备注就用对方昵称"""
    if row.get("remark"):
        return row["remark"]
    name = (row.get("nickname") or "").strip()
    raw = (row.get("raw_username") or row.get("username") or "").strip()
    if not bool(row.get("show_username", 1)) and (not name or name == raw):
        return "同学"
    return name or raw or "同学"


def unread_count(user_id: int) -> int:
    """我的私信未读总数，底部导航和消息中心红点用。"""
    row = one(
        "SELECT COUNT(*) AS c FROM `私信消息` WHERE receiver_id = :uid AND is_read = 0",
        {"uid": user_id},
    )
    return int(row["c"] or 0) if row else 0


def conversations(user_id: int, limit: int = 50) -> dict:
    """会话列表：每个聊天对象只取最后一条，附带未读数"""
    # 方法：会话列表：按对方聚合最后一条消息与未读数，SQL 分组后取每人的最新一条。
    data = rows(
        """
        SELECT m.*, u.nickname, u.username, u.avatar_url, cf.remark
        FROM `私信消息` m
        JOIN `用户账号` u ON u.id = IF(m.sender_id = :uid, m.receiver_id, m.sender_id)
        LEFT JOIN `社区关注` cf ON cf.follower_id = :uid AND cf.following_id = u.id
        WHERE m.id IN (
          SELECT MAX(id) FROM `私信消息`
          WHERE sender_id = :uid OR receiver_id = :uid
          GROUP BY LEAST(sender_id, receiver_id), GREATEST(sender_id, receiver_id)
        )
        ORDER BY m.id DESC
        LIMIT :limit
        """,
        {"uid": user_id, "limit": max(1, min(limit, 100))},
    )

    unread_rows = rows(
        """
        SELECT sender_id, COUNT(*) AS c FROM `私信消息`
        WHERE receiver_id = :uid AND is_read = 0
        GROUP BY sender_id
        """,
        {"uid": user_id},
    )
    unread_map = {r["sender_id"]: r["c"] for r in unread_rows}

    items = []
    for row in data:
        peer_id = row["receiver_id"] if row["sender_id"] == user_id else row["sender_id"]
        items.append({
            "peerId": peer_id,
            "peerName": _名字(row),
            "avatarUrl": row.get("avatar_url") or "",
            "lastContent": ("我: " if row["sender_id"] == user_id else "") + _摘要(row),
            "lastType": (row.get("msg_type") or "text"),
            "lastTime": friendly_time(row.get("created_at")),
            "unread": int(unread_map.get(peer_id, 0)),
        })

    return {"data": items, "unread": sum(unread_map.values())}


def chat_with(user_id: int, peer_id: int) -> dict:
    """某人和我的聊天记录（进入对话时把对方发来的消息标为已读）"""
    # 方法：会话读取：按时间倒序取近 N 条再翻转，进入即把对方发来的未读标为已读。
    peer = one(
        "SELECT u.id, u.nickname, u.username, u.avatar_url, "
        "       (SELECT cf.remark FROM `社区关注` cf "
        "        WHERE cf.follower_id = :uid AND cf.following_id = u.id) AS remark "
        "FROM `用户账号` u WHERE u.id = :pid",
        {"uid": user_id, "pid": peer_id},
    )
    if not peer:
        raise LookupError("这个账号不存在")

    data = rows(
        """
        SELECT * FROM `私信消息`
        WHERE (sender_id = :uid AND receiver_id = :pid)
           OR (sender_id = :pid AND receiver_id = :uid)
        ORDER BY id ASC
        LIMIT 200
        """,
        {"uid": user_id, "pid": peer_id},
    )

    execute(
        "UPDATE `私信消息` SET is_read = 1 "
        "WHERE receiver_id = :uid AND sender_id = :pid AND is_read = 0",
        {"uid": user_id, "pid": peer_id},
    )

    关注 = _是否关注(user_id, peer_id)
    互关 = _是否互关(user_id, peer_id)
    sent_count_row = one(
        "SELECT COUNT(*) AS c FROM `私信消息` "
        "WHERE sender_id = :uid AND receiver_id = :pid",
        {"uid": user_id, "pid": peer_id},
    ) or {}
    已发条数 = int(sent_count_row.get("c") or 0)
    return {
        "peer": {
            "id": peer["id"],
            "name": _名字(peer),
            "realName": peer.get("nickname") or peer.get("username") or "同学",
            "remark": peer.get("remark") or "",
            "avatarUrl": peer.get("avatar_url") or "",
        },
        "canMessage": 关注,
        "following": 关注,
        "mutual": 互关,
        "sentCount": 已发条数,
        "canSendMore": 关注,
        "canSendImage": 关注 and 互关,
        "canSendVoice": 关注,
        "data": [
            {
                "id": r["id"],
                "content": r["content"],
                "msgType": (r.get("msg_type") or "text"),
                "imageUrl": r["content"] if (r.get("msg_type") or "text") == "image" else "",
                "audioUrl": r["content"] if (r.get("msg_type") or "text") == "voice" else "",
                "mine": r["sender_id"] == user_id,
                "isRead": True if r["sender_id"] != user_id else bool(r.get("is_read")),
                "timeText": friendly_time(r.get("created_at")),
            }
            for r in data
        ],
        "unread": unread_count(user_id),
    }


def send_message(user_id: int, peer_id: int, content: str, message_type: str = "text") -> dict:
    """发一条私信：text / emoji / image / voice / file / location / dish / post
    图片、语音、文件先走上传接口拿地址；定位、菜品和帖子分享用 JSON 存展示信息。
    """
    # 方法：发送校验链：先判关注/互关（图片、文件、定位、菜品需互关），再判账号限制与频次配额，最后按消息类型落库。
    kind = (message_type or "text").strip().lower()
    if kind not in 消息类型:
        raise ValueError("不支持这种消息类型")

    账号限制.断言可私信(user_id)

    content = (content or "").strip()
    if kind in ("image", "voice"):
        if not content.startswith("/static/"):
            raise ValueError("图片/语音地址不正确，请重新上传")
    elif kind == "file":
        try:
            文件 = json.loads(content)
            if not isinstance(文件, dict) or not str(文件.get("url") or "").startswith("/static/"):
                raise ValueError("文件地址不正确，请重新上传")
        except (TypeError, ValueError, json.JSONDecodeError):
            raise ValueError("文件信息不正确，请重新上传")
    elif kind in ("location", "dish", "post"):
        try:
            附件 = json.loads(content)
            if not isinstance(附件, dict):
                raise ValueError("消息内容格式不正确")
            if kind == "post" and not int(附件.get("postId") or 0):
                raise ValueError("帖子分享信息不完整")
        except (TypeError, ValueError, json.JSONDecodeError):
            raise ValueError("消息内容格式不正确")
    else:
        if not content:
            raise ValueError("说点什么再发吧")
    if len(content) > 最大字数:
        raise ValueError(f"一条最多 {最大字数} 个字")
    if user_id == peer_id:
        raise ValueError("不能给自己发私信")

    peer = one("SELECT id, nickname, username FROM `用户账号` WHERE id = :pid", {"pid": peer_id})
    if not peer:
        raise LookupError("这个账号不存在")
    if not _是否关注(user_id, peer_id):
        raise PermissionError("关注对方后才能发私信")

    # 关注后即可正常聊文字和语音；图片、文件、定位、菜品、帖子仍要求互关，避免骚扰
    互关 = _是否互关(user_id, peer_id)
    if not 互关 and kind in ("image", "file", "location", "dish", "post"):
        raise PermissionError("互关后才能发图片、文件、定位、菜品和帖子")

    record = execute(
        "INSERT INTO `私信消息` (sender_id, receiver_id, content, msg_type) "
        "VALUES (:uid, :pid, :c, :kind)",
        {"uid": user_id, "pid": peer_id, "c": content, "kind": kind},
    )
    row = one("SELECT * FROM `私信消息` WHERE id = :id", {"id": record["insert_id"]})
    return {
        "id": row["id"],
        "content": row["content"],
        "msgType": (row.get("msg_type") or "text"),
        "imageUrl": row["content"] if (row.get("msg_type") or "text") == "image" else "",
        "audioUrl": row["content"] if (row.get("msg_type") or "text") == "voice" else "",
        "mine": True,
        "isRead": False,
        "timeText": friendly_time(row.get("created_at")),
        "peerId": peer_id,
    }


def chat_users(user_id: int, keyword: str = "", limit: int = 30) -> dict:
    """可私信的人：默认只给我关注的人；搜索时返回全部匹配账号并带关注状态"""
    keyword = (keyword or "").strip()
    条件 = ""
    if keyword:
        条件 = (
            "AND ("
            "(u.nickname LIKE :kw AND NOT (COALESCE(u.show_username, 1) = 0 AND u.nickname = u.username)) "
            "OR (COALESCE(u.show_username, 1) = 1 AND u.username LIKE :kw)"
            ")"
        )
    else:
        条件 = (
            "AND EXISTS(SELECT 1 FROM `社区关注` cf "
            "WHERE cf.follower_id = :uid AND cf.following_id = u.id)"
        )

    data = rows(
        f"""
        SELECT u.id, u.nickname, u.username AS raw_username, u.show_username,
               CASE WHEN COALESCE(u.show_username, 1) = 1 THEN u.username ELSE '' END AS username,
               u.avatar_url,
               (SELECT cf.remark FROM `社区关注` cf
                WHERE cf.follower_id = :uid AND cf.following_id = u.id) AS remark,
               EXISTS(SELECT 1 FROM `社区关注` f
                      WHERE f.follower_id = :uid AND f.following_id = u.id) AS following,
               EXISTS(SELECT 1 FROM `社区关注` f
                      WHERE f.follower_id = u.id AND f.following_id = :uid) AS followed_me
        FROM `用户账号` u
        WHERE u.id <> :uid {条件}
        ORDER BY following DESC, u.id ASC
        LIMIT :limit
        """,
        {"uid": user_id, "kw": f"%{keyword}%", "limit": max(1, min(limit, 50))},
    )

    return {
        "data": [
            {
                "id": r["id"],
                "name": _名字(r),
                "username": r.get("username") or "",
                "avatarUrl": r.get("avatar_url") or "",
                "following": bool(r.get("following")),
                "mutual": bool(r.get("following")) and bool(r.get("followed_me")),
                "canMessage": bool(r.get("following")),
            }
            for r in data
        ]
    }

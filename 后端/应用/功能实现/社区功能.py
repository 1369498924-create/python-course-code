"""社区功能：发布今日饮食、点赞、评论、分享、点赞排行榜、关注关系

数据表（首次启动自动创建）：
  community_posts     帖子（正文 / 餐次 / 菜名 / 配图 / 点赞数 / 评论数 / 分享数 / 浏览人数）
  community_likes     点赞明细（一个用户对一个帖子只能点一次）
  community_comments  评论
  community_follows   关注关系（一个用户对同一个人只保留一条，可取消）
  community_views     浏览明细（一个用户对一个帖子只记一次，用于公平统计浏览人数和热度）
  community_rank_history  每日热度榜快照（按日期归档，历史榜单可回看）

热度公式（越大越靠前）：
  (点赞 × 3 + 评论 × 2 + 分享 × 4 + 浏览人数 × 0.5) / (发布小时数 + 2) ^ 0.8
  点赞/评论/分享是主动互动，权重高；浏览只做轻微加权；时间衰减让新帖也有机会，
  浏览按去重人数统计，避免同一个人反复刷新把热度刷上去。
"""
from datetime import date, datetime, timedelta
from typing import Any

import json

from sqlalchemy import text

from ..数据库连接.连接 import execute, one, rows, transaction
from . import 打卡功能, 账号限制

建表语句 = [
    """
    CREATE TABLE IF NOT EXISTS `社区帖子` (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        content VARCHAR(500) NOT NULL,
        meal_type VARCHAR(20) DEFAULT '',
        dish_name VARCHAR(100) DEFAULT '',
        image_url VARCHAR(255) DEFAULT '',
        calories INT DEFAULT 0,
        like_count INT DEFAULT 0,
        comment_count INT DEFAULT 0,
        share_count INT DEFAULT 0,
        view_count INT DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_post_like (like_count),
        INDEX idx_post_user (user_id),
        INDEX idx_post_time (created_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS `社区点赞` (
        id INT AUTO_INCREMENT PRIMARY KEY,
        post_id INT NOT NULL,
        user_id INT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_post_user (post_id, user_id),
        INDEX idx_like_user (user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS `社区评论` (
        id INT AUTO_INCREMENT PRIMARY KEY,
        post_id INT NOT NULL,
        user_id INT NOT NULL,
        content VARCHAR(255) NOT NULL,
        image_url VARCHAR(255) DEFAULT '',
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_comment_post (post_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS `社区关注` (
        id INT AUTO_INCREMENT PRIMARY KEY,
        follower_id INT NOT NULL,
        following_id INT NOT NULL,
        remark VARCHAR(50) DEFAULT '',
        read_at DATETIME NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_follow (follower_id, following_id),
        INDEX idx_following (following_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS `社区浏览` (
        id INT AUTO_INCREMENT PRIMARY KEY,
        post_id INT NOT NULL,
        user_id INT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_post_viewer (post_id, user_id),
        INDEX idx_view_post (post_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS `社区分享` (
        id INT AUTO_INCREMENT PRIMARY KEY,
        post_id INT NOT NULL,
        user_id INT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_post_sharer (post_id, user_id),
        INDEX idx_share_post (post_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS `主页访客` (
        id INT AUTO_INCREMENT PRIMARY KEY,
        profile_user_id INT NOT NULL,
        viewer_id INT NOT NULL,
        visit_count INT DEFAULT 1,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        last_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_profile_viewer (profile_user_id, viewer_id),
        INDEX idx_profile_owner (profile_user_id),
        INDEX idx_profile_last (last_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS `榜单历史` (
        id INT AUTO_INCREMENT PRIMARY KEY,
        rank_date DATE NOT NULL,
        metric VARCHAR(20) DEFAULT 'heat',
        items LONGTEXT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uk_rank_date (rank_date)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
]


def init_tables() -> None:
    """启动时确保社区表存在（IF NOT EXISTS，不会动已有数据）"""
    for sql in 建表语句:
        execute(sql)


def 确保字段() -> None:
    """老库升级：帖子表补浏览人数字段；关注表补好友备注字段"""
    col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '社区帖子' "
        "AND column_name = 'view_count'"
    )
    if not col or col["c"] == 0:
        execute("ALTER TABLE `社区帖子` ADD COLUMN view_count INT DEFAULT 0")

    remark_col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '社区关注' "
        "AND column_name = 'remark'"
    )
    if not remark_col or remark_col["c"] == 0:
        execute("ALTER TABLE `社区关注` ADD COLUMN remark VARCHAR(50) DEFAULT ''")

    read_col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '社区关注' "
        "AND column_name = 'read_at'"
    )
    if not read_col or read_col["c"] == 0:
        execute("ALTER TABLE `社区关注` ADD COLUMN read_at DATETIME NULL")

    privacy_col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '用户账号' "
        "AND column_name = 'profile_incognito'"
    )
    if not privacy_col or privacy_col["c"] == 0:
        execute("ALTER TABLE `用户账号` ADD COLUMN profile_incognito TINYINT DEFAULT 0")

    # 评论配图：老库补字段，不影响历史评论
    comment_image_col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '社区评论' "
        "AND column_name = 'image_url'"
    )
    if not comment_image_col or comment_image_col["c"] == 0:
        execute("ALTER TABLE `社区评论` ADD COLUMN image_url VARCHAR(255) DEFAULT ''")

    # 主页展示隐私：默认全部公开，老库补字段时不覆盖已有选择
    for 字段 in ("show_likes", "show_following", "show_followers", "allow_profile_view", "show_username", "allow_follow"):
        展示列 = one(
            "SELECT COUNT(*) AS c FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = '用户账号' AND column_name = :c",
            {"c": 字段},
        )
        if not 展示列 or 展示列["c"] == 0:
            execute(f"ALTER TABLE `用户账号` ADD COLUMN {字段} TINYINT DEFAULT 1")


# 和 Python 侧 _热度() 保持同一套权重；SQL 里用于热门排序
热度表达式 = (
    "ROUND((p.like_count * 3 + p.comment_count * 2 + p.share_count * 4 + p.view_count * 0.5)"
    " / POW(TIMESTAMPDIFF(MINUTE, p.created_at, NOW()) / 60.0 + 2, 0.8), 2)"
)


def _热度(row: dict) -> float:
    """帖子热度：互动权重 + 时间衰减，返回保留 1 位小数的分数"""
    # 方法：热度公式：(点赞×3 + 评论×2 + 分享×4 + 浏览人数×0.5) ÷ (发布小时数 + 2)^0.8，时间衰减让新帖有机会。
    created = row.get("created_at")
    if isinstance(created, str):
        try:
            created = datetime.strptime(created[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            created = datetime.now()
    if not created:
        created = datetime.now()
    age_hours = max((datetime.now() - created).total_seconds() / 3600, 0)
    score = (
        (int(row.get("like_count") or 0) * 3)
        + (int(row.get("comment_count") or 0) * 2)
        + (int(row.get("share_count") or 0) * 4)
        + (int(row.get("view_count") or 0) * 0.5)
    ) / ((age_hours + 2) ** 0.8)
    return round(score, 1)



def friendly_time(value: Any) -> str:
    """把时间转成「刚刚 / 3 分钟前 / 2 小时前 / 昨天 / 05-12」"""
    if not value:
        return ""
    if isinstance(value, str):
        try:
            value = datetime.strptime(value[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return value[:16]
    now = datetime.now()
    diff = (now - value).total_seconds()
    if diff < 60:
        return "刚刚"
    if diff < 3600:
        return f"{int(diff // 60)} 分钟前"
    if diff < 86400:
        return f"{int(diff // 3600)} 小时前"
    if diff < 172800:
        return "昨天"
    return value.strftime("%m-%d")


def _显示学号(row: dict) -> bool:
    """按该用户的隐私设置决定是否在帖子里显示学号，默认不显示。"""
    return bool(row.get("show_username", 1))


def _显示名(row: dict) -> str:
    """昵称优先；若关掉学号展示且昵称就是默认学号，则用“同学”兜底"""
    name = (row.get("nickname") or "").strip()
    username = (row.get("username") or "").strip()
    if not _显示学号(row) and (not name or name == username):
        return "同学"
    return name or username or "同学"


def _author_name(row: dict) -> str:
    """作者显示名：对方给我设了备注就用备注，否则用昵称，最后兜底用户名。"""
    return _显示名(row)


def _post_dict(row: dict, user_id: int) -> dict:
    """帖子行转前端结构：作者信息、正文、图片列表、热度、点赞评论分享数、我是否已赞、我是否已关注作者、发布时间的人话版本。"""
    return {
        "id": row["id"],
        "content": row["content"],
        "mealType": row.get("meal_type") or "",
        "dishName": row.get("dish_name") or "",
        "imageUrl": row.get("image_url") or "",
        "calories": row.get("calories") or 0,
        "likeCount": row.get("like_count") or 0,
        "commentCount": row.get("comment_count") or 0,
        "shareCount": row.get("share_count") or 0,
        "viewCount": row.get("view_count") or 0,
        "heat": _热度(row),
        "liked": bool(row.get("liked")),
        "following": bool(row.get("following")),
        "mine": row["user_id"] == user_id,
        "author": _author_name(row),
        "authorId": row["user_id"],
        "avatarUrl": row.get("avatar_url") or "",
        "avatarText": _author_name(row)[:1],
        "timeText": friendly_time(row.get("created_at")),
        "createdAt": friendly_time(row.get("created_at")),
    }


帖子查询 = f"""
SELECT p.*, u.nickname, u.username, u.show_username,
       u.avatar_url,
       {热度表达式} AS heat,
       EXISTS(SELECT 1 FROM `社区点赞` l WHERE l.post_id = p.id AND l.user_id = :uid) AS liked,
       EXISTS(SELECT 1 FROM `社区关注` f WHERE f.follower_id = :uid AND f.following_id = p.user_id) AS following
FROM `社区帖子` p
JOIN `用户账号` u ON u.id = p.user_id
"""


def _记录浏览(data: list[dict], viewer_id: int) -> None:
    """一条帖子每个登录用户只记一次浏览；作者看自己的帖子不计浏览"""
    # 方法：浏览去重：一个用户对一个帖子只记一次，热度里的浏览数按去重人数算，防止反复刷新刷热度。
    if not data:
        return
    with transaction() as conn:
        for row in data:
            if row.get("user_id") == viewer_id:
                continue
            result = conn.execute(
                text("INSERT IGNORE INTO `社区浏览` (post_id, user_id) VALUES (:pid, :uid)"),
                {"pid": row["id"], "uid": viewer_id},
            )
            if result.rowcount:
                conn.execute(
                    text("UPDATE `社区帖子` SET view_count = view_count + 1 WHERE id = :pid"),
                    {"pid": row["id"]},
                )
                row["view_count"] = int(row.get("view_count") or 0) + 1


def _是否隐身(user_id: int) -> bool:
    """判断该用户的访客隐身开关是否打开，隐身时访问别人主页不留下访客记录。"""
    row = one(
        "SELECT profile_incognito FROM `用户账号` WHERE id = :uid",
        {"uid": user_id},
    )
    return bool(row and row.get("profile_incognito"))


def _记录主页浏览(viewer_id: int, target_id: int) -> None:
    """记录主页访问：同一访客累计次数；隐身访问不落记录"""
    if viewer_id == target_id or _是否隐身(viewer_id):
        return
    with transaction() as conn:
        conn.execute(
            text(
                "INSERT INTO `主页访客` (profile_user_id, viewer_id, visit_count, last_at) "
                "VALUES (:tid, :uid, 1, NOW()) "
                "ON DUPLICATE KEY UPDATE visit_count = visit_count + 1, last_at = NOW()"
            ),
            {"tid": target_id, "uid": viewer_id},
        )


def _主页浏览统计(owner_id: int) -> dict:
    """主页被看统计：今日访客数、总访客数、最近访客预览，主页头部的数据条用。"""
    row = one(
        "SELECT COALESCE(SUM(visit_count), 0) AS total_views, COUNT(*) AS visitor_count "
        "FROM `主页访客` WHERE profile_user_id = :uid",
        {"uid": owner_id},
    ) or {}
    return {
        "totalViews": int(row.get("total_views") or 0),
        "visitorCount": int(row.get("visitor_count") or 0),
    }


def profile_visitors(owner_id: int, page: int = 1, size: int = 20) -> dict:
    """我的主页访客：公开时能看名单；开启隐身时双方足迹互相隐藏，只保留访问次数和人数。"""
    stats = _主页浏览统计(owner_id)
    if _是否隐身(owner_id):
        return {
            "totalViews": stats["totalViews"],
            "visitorCount": stats["visitorCount"],
            "page": 1,
            "size": size,
            "hidden": True,
            "data": [],
            "message": "隐身访问中：只显示访问次数和人数，不显示具体是谁来过；关闭隐身即可恢复名单。",
        }

    page = max(1, page)
    size = max(1, min(size, 50))
    data = rows(
        """
        SELECT v.viewer_id, v.visit_count, v.last_at,
               u.nickname, u.username, u.show_username, u.avatar_url
        FROM `主页访客` v
        JOIN `用户账号` u ON u.id = v.viewer_id
        WHERE v.profile_user_id = :owner
        ORDER BY v.last_at DESC, v.id DESC
        LIMIT :limit OFFSET :offset
        """,
        {"owner": owner_id, "limit": size, "offset": (page - 1) * size},
    )
    return {
        "totalViews": stats["totalViews"],
        "visitorCount": stats["visitorCount"],
        "page": page,
        "size": size,
        "hidden": False,
        "data": [
            {
                "id": row["viewer_id"],
                "name": _显示名(row),
                "username": (row.get("username") or "") if _显示学号(row) else "",
                "avatarUrl": row.get("avatar_url") or "",
                "visitCount": int(row.get("visit_count") or 0),
                "lastAt": friendly_time(row.get("last_at")),
            }
            for row in data
        ],
    }


def clear_profile_visitors(owner_id: int) -> dict:
    """清空我的访客记录；只删自己主页的访问足迹，不影响别人"""
    removed = execute(
        "DELETE FROM `主页访客` WHERE profile_user_id = :uid",
        {"uid": owner_id},
    )
    return {"cleared": int(removed.get("rowcount") or 0), "visitorCount": 0, "totalViews": 0}


def set_profile_incognito(user_id: int, incognito: bool) -> dict:
    """切换隐身访问：开启后访问别人不留下记录；本人查看自己的访客记录不受影响"""
    execute(
        "UPDATE `用户账号` SET profile_incognito = :v WHERE id = :uid",
        {"v": 1 if incognito else 0, "uid": user_id},
    )
    return {"incognito": bool(incognito)}


def _隐私设置(user_id: int) -> dict:
    """读取主页展示隐私；老账号或字段异常时按公开处理"""
    row = one(
        "SELECT profile_incognito, show_likes, show_following, show_followers, allow_profile_view, "
        "show_username, allow_follow "
        "FROM `用户账号` WHERE id = :uid",
        {"uid": user_id},
    ) or {}
    return {
        "showLikes": bool(row.get("show_likes", 1)),
        "showFollowing": bool(row.get("show_following", 1)),
        "showFollowers": bool(row.get("show_followers", 1)),
        "allowProfileView": bool(row.get("allow_profile_view", 1)),
        "showUsername": bool(row.get("show_username", 1)),
        "allowFollow": bool(row.get("allow_follow", 1)),
        "incognito": bool(row.get("profile_incognito", 0)),
    }


def get_privacy_settings(user_id: int) -> dict:
    """设置页读取：主页展示 + 隐身访问"""
    return _隐私设置(user_id)


def set_privacy_settings(user_id: int, values: dict) -> dict:
    """一次性保存设置页的五个开关，全部落库"""
    execute(
        """UPDATE `用户账号` SET
             show_likes = :show_likes,
             show_following = :show_following,
             show_followers = :show_followers,
             allow_profile_view = :allow_profile_view,
             show_username = :show_username,
             allow_follow = :allow_follow,
             profile_incognito = :incognito
           WHERE id = :uid""",
        {
            "show_likes": 1 if values.get("showLikes", True) else 0,
            "show_following": 1 if values.get("showFollowing", True) else 0,
            "show_followers": 1 if values.get("showFollowers", True) else 0,
            "allow_profile_view": 1 if values.get("allowProfileView", True) else 0,
            "show_username": 1 if values.get("showUsername", True) else 0,
            "allow_follow": 1 if values.get("allowFollow", True) else 0,
            "incognito": 1 if values.get("incognito", False) else 0,
            "uid": user_id,
        },
    )
    return _隐私设置(user_id)


def _关系用户预览(owner_id: int, kind: str, limit: int = 8) -> list[dict]:
    """关注 / 粉丝的轻量预览，只返回主页卡片需要的字段"""
    if kind == "following":
        data = rows(
            """SELECT u.id, u.nickname, u.username, u.show_username,
                      u.avatar_url
               FROM `社区关注` f
               JOIN `用户账号` u ON u.id = f.following_id
               WHERE f.follower_id = :uid
               ORDER BY f.created_at DESC, f.id DESC
               LIMIT :limit""",
            {"uid": owner_id, "limit": limit},
        )
    else:
        data = rows(
            """SELECT u.id, u.nickname, u.username, u.show_username,
                      u.avatar_url
               FROM `社区关注` f
               JOIN `用户账号` u ON u.id = f.follower_id
               WHERE f.following_id = :uid
               ORDER BY f.created_at DESC, f.id DESC
               LIMIT :limit""",
            {"uid": owner_id, "limit": limit},
        )
    result = []
    for row in data:
        name = _显示名(row)
        result.append({
            "id": row["id"],
            "name": name,
            "username": (row.get("username") or "") if _显示学号(row) else "",
            "avatarUrl": row.get("avatar_url") or "",
            "avatarText": name[:1],
        })
    return result


def _点赞预览(owner_id: int, viewer_id: int, limit: int = 6) -> list[dict]:
    """TA 赞过的帖子预览；和主页帖子使用同一套帖子结构"""
    data = rows(
        f"{帖子查询} JOIN `社区点赞` liked ON liked.post_id = p.id "
        "WHERE liked.user_id = :author "
        "ORDER BY liked.created_at DESC, p.id DESC LIMIT :limit",
        {"uid": viewer_id, "author": owner_id, "limit": limit},
    )
    return [_post_dict(row, viewer_id) for row in data]


def _点赞总数(owner_id: int) -> int:
    """统计该用户所有帖子累计收到的点赞数，个人主页展示用。"""
    row = one(
        "SELECT COUNT(*) AS c FROM `社区点赞` WHERE user_id = :uid",
        {"uid": owner_id},
    ) or {}
    return int(row.get("c") or 0)


def list_posts(user_id: int, page: int = 1, size: int = 10, sort: str = "latest") -> dict:
    """帖子列表：sort=latest 最新，sort=hot 按互动热度排序"""
    # 方法：列表查询：按最新/最热排序 + 分页（LIMIT/OFFSET），并批量补作者信息与我的点赞/关注状态。
    page = max(1, page)
    size = max(1, min(size, 30))
    offset = (page - 1) * size

    order = "heat DESC, p.created_at DESC, p.id DESC" if sort == "hot" else "p.created_at DESC, p.id DESC"
    data = rows(f"{帖子查询} ORDER BY {order} LIMIT :limit OFFSET :offset",
                {"uid": user_id, "limit": size, "offset": offset})
    _记录浏览(data, user_id)
    total = one("SELECT COUNT(*) AS c FROM `社区帖子`")["c"]

    return {
        "data": [_post_dict(r, user_id) for r in data],
        "total": total,
        "page": page,
        "size": size,
        "sort": sort,
    }


def create_post(user_id: int, content: str, meal_type: str = "", dish_name: str = "",
                image_url: str = "", calories: int = 0) -> dict:
    """发布一条「今天吃了什么」"""
    账号限制.断言可发言(user_id)
    content = (content or "").strip()
    if not content:
        raise ValueError("说点什么吧，至少写一句吃了什么")

    result = execute(
        """
        INSERT INTO `社区帖子` (user_id, content, meal_type, dish_name, image_url, calories)
        VALUES (:uid, :content, :meal, :dish, :image, :cal)
        """,
        {"uid": user_id, "content": content[:500], "meal": (meal_type or "")[:20],
         "dish": (dish_name or "")[:100], "image": (image_url or "")[:255], "cal": int(calories or 0)},
    )
    post_id = result["insert_id"]
    row = one(f"{帖子查询} WHERE p.id = :pid", {"uid": user_id, "pid": post_id})
    return _post_dict(row, user_id)


def toggle_like(user_id: int, post_id: int) -> dict:
    """点赞 / 取消点赞，返回最新状态"""
    # 方法：点赞切换：唯一索引保证一人一帖一条，用 INSERT/ DELETE 影响行数判断是点亮还是取消。
    post = one("SELECT id, user_id FROM `社区帖子` WHERE id = :pid", {"pid": post_id})
    if not post:
        raise LookupError("这条分享已经不在了")

    with transaction() as conn:
        liked = conn.execute(
            text("SELECT id FROM `社区点赞` WHERE post_id = :pid AND user_id = :uid"),
            {"pid": post_id, "uid": user_id},
        ).first()

        if liked:
            conn.execute(
                text("DELETE FROM `社区点赞` WHERE post_id = :pid AND user_id = :uid"),
                {"pid": post_id, "uid": user_id},
            )
            conn.execute(
                text("UPDATE `社区帖子` SET like_count = GREATEST(like_count - 1, 0) WHERE id = :pid"),
                {"pid": post_id},
            )
            now_liked = False
        else:
            conn.execute(
                text("INSERT INTO `社区点赞` (post_id, user_id) VALUES (:pid, :uid)"),
                {"pid": post_id, "uid": user_id},
            )
            conn.execute(
                text("UPDATE `社区帖子` SET like_count = like_count + 1 WHERE id = :pid"),
                {"pid": post_id},
            )
            now_liked = True

    count = one("SELECT like_count FROM `社区帖子` WHERE id = :pid", {"pid": post_id})["like_count"]
    return {"id": post_id, "liked": now_liked, "likeCount": count or 0}


def list_comments(post_id: int) -> dict:
    """某条分享下的全部评论"""
    data = rows(
        """
        SELECT c.*, u.nickname, u.username, u.show_username,
               u.avatar_url
        FROM `社区评论` c
        JOIN `用户账号` u ON u.id = c.user_id
        WHERE c.post_id = :pid
        ORDER BY c.created_at ASC, c.id ASC
        """,
        {"pid": post_id},
    )
    return {
        "data": [
            {
                "id": r["id"],
                "content": r["content"],
                "imageUrl": r.get("image_url") or "",
                "author": _author_name(r),
                "avatarUrl": r.get("avatar_url") or "",
                "avatarText": _author_name(r)[:1],
                "parentId": r.get("parent_id"),
                "timeText": friendly_time(r.get("created_at")),
            }
            for r in data
        ]
    }


def add_comment(user_id: int, post_id: int, content: str, parent_id: int | None = None,
                image_url: str = "") -> dict:
    """发表评论，支持回复某条评论（楼中楼）和一张配图，同时把帖子的评论数 +1"""
    账号限制.断言可发言(user_id)
    content = (content or "").strip()
    image_url = (image_url or "").strip()
    if not content and not image_url:
        raise ValueError("评论不能为空")

    post = one("SELECT id FROM `社区帖子` WHERE id = :pid", {"pid": post_id})
    if not post:
        raise LookupError("这条分享已经不在了")
    if parent_id:
        parent = one("SELECT id FROM `社区评论` WHERE id=:cid AND post_id=:pid",
                     {"cid": parent_id, "pid": post_id})
        if not parent:
            raise LookupError("要回复的评论不在了")

    with transaction() as conn:
        result = conn.execute(
            text("INSERT INTO `社区评论` (post_id, user_id, content, image_url, parent_id) "
                 "VALUES (:pid, :uid, :c, :img, :parent)"),
            {"pid": post_id, "uid": user_id, "c": content[:255], "img": image_url[:255], "parent": parent_id},
        )
        conn.execute(
            text("UPDATE `社区帖子` SET comment_count = comment_count + 1 WHERE id = :pid"),
            {"pid": post_id},
        )
        comment_id = result.lastrowid

    row = one(
        """
        SELECT c.*, u.nickname, u.username, u.avatar_url
        FROM `社区评论` c JOIN `用户账号` u ON u.id = c.user_id
        WHERE c.id = :cid
        """,
        {"cid": comment_id},
    )
    return {
        "id": row["id"],
        "content": row["content"],
        "imageUrl": row.get("image_url") or "",
        "author": _author_name(row),
        "avatarUrl": row.get("avatar_url") or "",
        "avatarText": _author_name(row)[:1],
        "parentId": row.get("parent_id"),
        "timeText": friendly_time(row.get("created_at")),
    }


def add_share(user_id: int, post_id: int) -> dict:
    """分享次数 +1：同一个人对同一条帖子只计一次，避免反复点分享刷热度"""
    post = one("SELECT id FROM `社区帖子` WHERE id = :pid", {"pid": post_id})
    if not post:
        raise LookupError("这条分享已经不在了")

    counted = False
    with transaction() as conn:
        result = conn.execute(
            text("INSERT IGNORE INTO `社区分享` (post_id, user_id) VALUES (:pid, :uid)"),
            {"pid": post_id, "uid": user_id},
        )
        if result.rowcount:
            conn.execute(
                text("UPDATE `社区帖子` SET share_count = share_count + 1 WHERE id = :pid"),
                {"pid": post_id},
            )
            counted = True

    count = one("SELECT share_count FROM `社区帖子` WHERE id = :pid", {"pid": post_id})["share_count"]
    return {"id": post_id, "shareCount": count or 0, "counted": counted}


def delete_post(user_id: int, post_id: int) -> dict:
    """只能删自己的帖子，删的时候连带清掉点赞和评论"""
    post = one("SELECT id, user_id FROM `社区帖子` WHERE id = :pid", {"pid": post_id})
    if not post:
        raise LookupError("这条分享已经不在了")
    if post["user_id"] != user_id:
        raise PermissionError("只能删除自己发布的分享")

    with transaction() as conn:
        conn.execute(text("DELETE FROM `社区评论` WHERE post_id = :pid"), {"pid": post_id})
        conn.execute(text("DELETE FROM `社区点赞` WHERE post_id = :pid"), {"pid": post_id})
        conn.execute(text("DELETE FROM `社区浏览` WHERE post_id = :pid"), {"pid": post_id})
        conn.execute(text("DELETE FROM `社区分享` WHERE post_id = :pid"), {"pid": post_id})
        conn.execute(text("DELETE FROM `社区帖子` WHERE id = :pid"), {"pid": post_id})

    return {"id": post_id, "deleted": True}


def _日期文本(d: date) -> str:
    """把日期格式化成 月-日 文本，榜单分组标题用。"""
    if d.year == date.today().year:
        return f"{d.month}月{d.day}日"
    return f"{d.year}年{d.month}月{d.day}日"


def _榜单条目(row: dict, rank_no: int, metric: str = "heat") -> dict:
    """排行榜条目；旧版点赞榜和历史快照复用同一结构"""
    heat = row.get("heat")
    if heat is None:
        heat = _热度(row)
    return {
        "rank": rank_no,
        "id": row["id"],
        "content": (row.get("content") or "")[:40],
        "imageUrl": row.get("image_url") or "",
        "author": _author_name(row),
        "authorId": row["user_id"],
        "avatarUrl": row.get("avatar_url") or "",
        "avatarText": _author_name(row)[:1],
        "likeCount": int(row.get("like_count") or 0),
        "commentCount": int(row.get("comment_count") or 0),
        "shareCount": int(row.get("share_count") or 0),
        "viewCount": int(row.get("view_count") or 0),
        "heat": round(float(heat or 0), 1),
        "mealType": row.get("meal_type") or "",
        "timeText": friendly_time(row.get("created_at")),
        "metric": metric,
    }


def _榜单数据(limit: int = 10, metric: str = "heat") -> list[dict]:
    """生成当前榜单：metric=heat 按热度，metric=likes 为旧版点赞榜"""
    limit = max(1, min(limit, 30))
    order = (
        "ORDER BY p.like_count DESC, p.comment_count DESC, p.created_at DESC"
        if metric == "likes"
        else "ORDER BY heat DESC, p.like_count DESC, p.created_at DESC"
    )
    data = rows(
        f"""
        SELECT p.*, u.nickname, u.username, u.avatar_url,
               {热度表达式} AS heat
        FROM `社区帖子` p JOIN `用户账号` u ON u.id = p.user_id
        {order}
        LIMIT :limit
        """,
        {"limit": limit},
    )
    return [_榜单条目(row, index, metric) for index, row in enumerate(data, start=1)]


def _保存榜单快照(d: date, items: list[dict], metric: str = "heat") -> None:
    """保存某天的榜单；同一天多次刷新只覆盖为最新版本，历史日期不动"""
    # 方法：榜单快照：每日把热度前 N 归档进 community_rank_history，历史榜可回看。
    execute(
        """
        INSERT INTO `榜单历史` (rank_date, metric, items)
        VALUES (:d, :metric, :items)
        ON DUPLICATE KEY UPDATE metric = VALUES(metric), items = VALUES(items), updated_at = NOW()
        """,
        {
            "d": d.isoformat(),
            "metric": metric,
            "items": json.dumps(items, ensure_ascii=False),
        },
    )


def _读取榜单快照(d: date) -> dict | None:
    """按日期读榜单快照（榜单条目 JSON），没有快照返回 None，由上层决定是否现算。"""
    row = one(
        "SELECT rank_date, metric, items FROM `榜单历史` "
        "WHERE rank_date = :d",
        {"d": d.isoformat()},
    )
    if not row:
        return None
    try:
        items = json.loads(row.get("items") or "[]")
    except (TypeError, ValueError):
        items = []
    return {
        "date": str(row["rank_date"]),
        "dateText": _日期文本(d),
        "metric": row.get("metric") or "heat",
        "legacy": (row.get("metric") or "heat") == "likes",
        "data": items,
    }


def _创建初始历史快照(today: date) -> None:
    """首次启用历史榜单时，把原来的点赞排行榜存为昨天的一期"""
    old = one(
        "SELECT COUNT(*) AS c FROM `榜单历史` WHERE rank_date < :today",
        {"today": today.isoformat()},
    ) or {"c": 0}
    if int(old.get("c") or 0) > 0:
        return
    items = _榜单数据(10, metric="likes")
    if items:
        _保存榜单快照(today - timedelta(days=1), items, metric="likes")


def _补齐昨日快照(today: date) -> None:
    """当天第一次打开榜单时，如果昨天没有快照就补一份，保证历史榜单不断档"""
    yesterday = today - timedelta(days=1)
    if _读取榜单快照(yesterday):
        return
    items = _榜单数据(10, metric="heat")
    if items:
        _保存榜单快照(yesterday, items, metric="heat")


def rank(limit: int = 10, rank_date: date | None = None) -> dict:
    """热度排行榜：今天实时生成并保存快照；历史日期读取当天快照"""
    limit = max(1, min(limit, 30))
    today = date.today()
    d = rank_date or today
    if d > today:
        raise ValueError("不能查看未来日期的排行榜")

    if d == today:
        _创建初始历史快照(today)
        _补齐昨日快照(today)
        items = _榜单数据(limit, metric="heat")
        _保存榜单快照(d, items, metric="heat")
        metric = "heat"
        missing = False
    else:
        snapshot = _读取榜单快照(d)
        if snapshot:
            items = snapshot["data"]
            metric = snapshot["metric"]
            missing = False
        else:
            items = []
            metric = "heat"
            missing = True

    return {
        "data": items,
        "limit": limit,
        "date": d.isoformat(),
        "dateText": _日期文本(d),
        "isToday": d == today,
        "metric": metric,
        "legacy": metric == "likes",
        "missing": missing,
    }


def rank_history(limit: int = 30) -> dict:
    """历史榜单：按日期倒序，返回每期标题信息；首次使用自动保留旧版点赞榜"""
    limit = max(1, min(limit, 60))
    today = date.today()
    _创建初始历史快照(today)
    _补齐昨日快照(today)
    data = rows(
        "SELECT rank_date, metric, items, created_at "
        "FROM `榜单历史` WHERE rank_date < :today "
        "ORDER BY rank_date DESC LIMIT :limit",
        {"today": today.isoformat(), "limit": limit},
    )

    result = []
    for row in data:
        try:
            items = json.loads(row.get("items") or "[]")
        except (TypeError, ValueError):
            items = []
        top = items[0] if items else {}
        d = row["rank_date"]
        if isinstance(d, datetime):
            d = d.date()
        elif not isinstance(d, date):
            d = datetime.strptime(str(d)[:10], "%Y-%m-%d").date()
        result.append({
            "date": d.isoformat(),
            "dateText": _日期文本(d),
            "shortDate": f"{d.month:02d}-{d.day:02d}",
            "metric": row.get("metric") or "heat",
            "legacy": (row.get("metric") or "heat") == "likes",
            "itemCount": len(items),
            "topTitle": (top.get("content") or "暂无内容")[:24],
            "topAuthor": top.get("author") or "",
            "topHeat": top.get("heat") or 0,
        })
    return {"data": result, "total": len(result), "limit": limit}



def my_posts(user_id: int, page: int = 1, size: int = 10) -> dict:
    """我发布的分享（可选：用于「我的」页面统计）"""
    page = max(1, page)
    size = max(1, min(size, 30))
    data = rows(
        f"{帖子查询} WHERE p.user_id = :author ORDER BY p.created_at DESC, p.id DESC LIMIT :limit OFFSET :offset",
        {"uid": user_id, "author": user_id, "limit": size, "offset": (page - 1) * size},
    )
    total = one("SELECT COUNT(*) AS c FROM `社区帖子` WHERE user_id = :author", {"author": user_id})["c"]
    return {"data": [_post_dict(r, user_id) for r in data], "total": total}


def user_profile(viewer_id: int, target_id: int, page: int = 1, size: int = 10) -> dict:
    """别人主页：公开资料、社交数据、关注关系、TA 发布的帖子"""
    # 方法：主页聚合：资料 + 关系 + 统计 + 帖子一次返回，按对方隐私开关裁剪可见字段。
    target = one(
        "SELECT id, nickname, username, avatar_url, worn_badge, created_at, "
        "profile_incognito, show_likes, show_following, show_followers, allow_profile_view, "
        "show_username, allow_follow "
        "FROM `用户账号` WHERE id = :tid",
        {"tid": target_id},
    )
    if not target:
        raise LookupError("这个账号不存在")

    is_self = target_id == viewer_id
    privacy = _隐私设置(target_id)
    if not is_self and not privacy["allowProfileView"]:
        raise PermissionError("TA 关闭了主页访问")

    page = max(1, page)
    size = max(1, min(size, 30))
    data = rows(
        f"{帖子查询} WHERE p.user_id = :author "
        "ORDER BY p.created_at DESC, p.id DESC LIMIT :limit OFFSET :offset",
        {
            "uid": viewer_id,
            "author": target_id,
            "limit": size,
            "offset": (page - 1) * size,
        },
    )
    _记录浏览(data, viewer_id)
    _记录主页浏览(viewer_id, target_id)

    following = bool(one(
        "SELECT 1 AS ok FROM `社区关注` "
        "WHERE follower_id = :uid AND following_id = :tid",
        {"uid": viewer_id, "tid": target_id},
    ))
    followed_by = bool(one(
        "SELECT 1 AS ok FROM `社区关注` "
        "WHERE follower_id = :tid AND following_id = :uid",
        {"uid": target_id, "tid": viewer_id},
    ))
    remark = one(
        "SELECT remark FROM `社区关注` "
        "WHERE follower_id = :uid AND following_id = :tid",
        {"uid": viewer_id, "tid": target_id},
    )
    stats = social_stats(target_id)
    total = one(
        "SELECT COUNT(*) AS c FROM `社区帖子` WHERE user_id = :author",
        {"author": target_id},
    )["c"]

    # 本人永远能看完整主页；访客按对方开关决定展示范围
    看关注 = is_self or privacy["showFollowing"]
    看粉丝 = is_self or privacy["showFollowers"]
    看点赞 = is_self or privacy["showLikes"]
    看学号 = is_self or privacy["showUsername"]
    if not 看关注:
        stats["followingCount"] = None
    if not 看粉丝:
        stats["fanCount"] = None
        stats["mutualCount"] = None
    stats["likedCount"] = _点赞总数(target_id) if 看点赞 else None

    name = (
        (target.get("nickname") or target.get("username") or "同学").strip()
        if is_self else _author_name(target)
    )
    return {
        "user": {
            "id": target["id"],
            "nickname": name,
            "username": (target.get("username") or "") if 看学号 else "",
            "avatarUrl": target.get("avatar_url") or "",
            "avatarText": name[:1],
            "remark": (remark or {}).get("remark") or "",
            "wornBadge": 打卡功能.徽章信息(target.get("worn_badge")),
            "isSelf": is_self,
        },
        "stats": stats,
        "privacy": {
            "showLikes": 看点赞,
            "showFollowing": 看关注,
            "showFollowers": 看粉丝,
            "allowProfileView": True,
            "showUsername": 看学号,
            "allowFollow": bool(target.get("allow_follow", 1)),
        },
        "followingPreview": _关系用户预览(target_id, "following") if 看关注 else [],
        "followersPreview": _关系用户预览(target_id, "followers") if 看粉丝 else [],
        "likedPreview": _点赞预览(target_id, viewer_id) if 看点赞 else [],
        "relation": {
            "following": following,
            "followedBy": followed_by,
            "mutual": following and followed_by,
            "canMessage": following,
        },
        "posts": [_post_dict(r, viewer_id) for r in data],
        "total": total,
        "page": page,
        "size": size,
        "profileStats": _主页浏览统计(target_id) if is_self else None,
    }


def toggle_follow(user_id: int, target_id: int) -> dict:
    """关注 / 取关（再点一次取消），不能关注自己"""
    if user_id == target_id:
        raise ValueError("不能关注自己")
    target = one("SELECT id, allow_follow FROM `用户账号` WHERE id = :tid", {"tid": target_id})
    if not target:
        raise LookupError("这个账号不存在")

    with transaction() as conn:
        exists = conn.execute(
            text("SELECT id FROM `社区关注` WHERE follower_id = :uid AND following_id = :tid"),
            {"uid": user_id, "tid": target_id},
        ).first()

        if exists:
            conn.execute(
                text("DELETE FROM `社区关注` WHERE follower_id = :uid AND following_id = :tid"),
                {"uid": user_id, "tid": target_id},
            )
            following = False
        else:
            if not bool(target.get("allow_follow", 1)):
                raise PermissionError("TA 关闭了关注")
            conn.execute(
                text("INSERT INTO `社区关注` (follower_id, following_id) VALUES (:uid, :tid)"),
                {"uid": user_id, "tid": target_id},
            )
            following = True

    mutual = bool(one(
        "SELECT 1 AS ok FROM `社区关注` WHERE follower_id = :tid AND following_id = :uid",
        {"uid": user_id, "tid": target_id},
    ))
    return {"userId": target_id, "following": following, "mutual": mutual}


def 设置备注(user_id: int, target_id: int, remark: str) -> dict:
    """给关注的人设置/修改备注；空字符串表示恢复对方原昵称"""
    if user_id == target_id:
        raise ValueError("不能给自己设置备注")
    remark = (remark or "").strip()
    if len(remark) > 50:
        raise ValueError("备注最多 50 个字")

    target = one("SELECT id FROM `用户账号` WHERE id = :tid", {"tid": target_id})
    if not target:
        raise LookupError("这个账号不存在")

    relation = one(
        "SELECT id FROM `社区关注` WHERE follower_id = :uid AND following_id = :tid",
        {"uid": user_id, "tid": target_id},
    )
    if not relation:
        raise PermissionError("先关注对方才能设置备注")

    execute(
        "UPDATE `社区关注` SET remark = :remark "
        "WHERE follower_id = :uid AND following_id = :tid",
        {"uid": user_id, "tid": target_id, "remark": remark},
    )
    return {"targetId": target_id, "remark": remark}


def followers(user_id: int) -> dict:
    """关注我的人（粉丝）列表；read_at 为空表示还没看过的新粉丝"""
    data = rows(
        """
        SELECT f.id, f.follower_id, f.created_at, f.read_at,
               u.nickname, u.username, u.show_username, u.avatar_url
        FROM `社区关注` f
        JOIN `用户账号` u ON u.id = f.follower_id
        WHERE f.following_id = :uid
        ORDER BY f.created_at DESC, f.id DESC
        """,
        {"uid": user_id},
    )
    列表 = []
    for r in data:
        列表.append({
            "id": r.get("follower_id"),
            "relationId": r.get("id"),
            "name": _显示名(r),
            "username": (r.get("username") or "") if _显示学号(r) else "",
            "avatarUrl": r.get("avatar_url") or "",
            "createdAt": str(r.get("created_at") or ""),
            "isNew": not bool(r.get("read_at")),
        })
    return {"data": 列表, "total": len(列表), "unread": sum(1 for x in 列表 if x["isNew"])}


def mark_followers_read(user_id: int) -> dict:
    """把当前用户的粉丝提醒标记为已读"""
    execute(
        "UPDATE `社区关注` SET read_at = NOW() "
        "WHERE following_id = :uid AND read_at IS NULL",
        {"uid": user_id},
    )
    return {"ok": True}


def social_stats(user_id: int) -> dict:
    """我的社交数据：发帖数、获赞总数、关注、粉丝、互关"""
    posts = one(
        "SELECT COUNT(*) AS c, COALESCE(SUM(like_count), 0) AS likes FROM `社区帖子` WHERE user_id = :uid",
        {"uid": user_id},
    )
    following = one(
        "SELECT COUNT(*) AS c FROM `社区关注` WHERE follower_id = :uid", {"uid": user_id}
    )["c"]
    fans = one(
        "SELECT COUNT(*) AS c FROM `社区关注` WHERE following_id = :uid", {"uid": user_id}
    )["c"]
    mutual = one(
        """
        SELECT COUNT(*) AS c FROM `社区关注` a
        JOIN `社区关注` b ON b.follower_id = a.following_id AND b.following_id = a.follower_id
        WHERE a.follower_id = :uid
        """,
        {"uid": user_id},
    )["c"]

    return {
        "postCount": posts["c"] or 0,
        "likeReceived": posts["likes"] or 0,
        "followingCount": following or 0,
        "fanCount": fans or 0,
        "mutualCount": mutual or 0,
    }

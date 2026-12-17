"""社区接口：发布今日饮食 / 帖子列表 / 点赞 / 评论 / 分享 / 点赞排行榜 / 配图上传"""
import uuid
from datetime import date as date_cls
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

from ..配置 import PUBLIC_DIR
from ..安全 import current_user_id
from ..数据库连接.连接 import execute, one
from ..功能实现 import 社区功能, 通知功能

router = APIRouter(prefix="/api/community", tags=["community"])

配图目录 = PUBLIC_DIR / "community"
允许后缀 = {".jpg", ".jpeg", ".png", ".webp"}
最大字节 = 5 * 1024 * 1024


class 发布内容(BaseModel):
    content: str = ""
    mealType: str = ""
    dishName: str = ""
    imageUrl: str = ""
    calories: int = 0


class 评论内容(BaseModel):
    content: str = ""
    imageUrl: str = ""
    parentId: int | None = None


class 举报内容(BaseModel):
    targetType: str = "post"
    targetId: int = 0
    reason: str = ""


class 备注内容(BaseModel):
    remark: str = ""


def _文案转错误(exc: Exception) -> HTTPException:
    """把 service 抛的业务异常转成对应的 HTTP 状态码"""
    if isinstance(exc, PermissionError):
        return HTTPException(403, str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(404, str(exc))
    return HTTPException(400, str(exc))


@router.get("/posts")
def get_posts(page: int = 1, size: int = 10, sort: str = "latest", user_id: int = Depends(current_user_id)):
    """帖子列表：sort=latest 最新 / sort=hot 最热"""
    # 方法：帖子列表：分页 + 最新/最热排序，批量补作者名与我的点赞/关注状态，按作者隐私裁剪显示名。
    return 社区功能.list_posts(user_id, page=page, size=size, sort=sort)


@router.post("/posts")
def post_create(body: 发布内容, user_id: int = Depends(current_user_id)):
    """发布今天吃了什么"""
    # 方法：发帖：先断言账号未被禁言（社区发言限制），再校验字数与图片地址后落库。
    try:
        return 社区功能.create_post(
            user_id,
            content=body.content,
            meal_type=body.mealType,
            dish_name=body.dishName,
            image_url=body.imageUrl,
            calories=body.calories,
        )
    except Exception as exc:
        raise _文案转错误(exc)


@router.get("/posts/{post_id}/comments")
def get_comments(post_id: int, user_id: int = Depends(current_user_id)):
    """查某条帖子的评论列表：直接转发 社区功能.list_comments，返回评论树（顶层评论带回复）。"""
    return 社区功能.list_comments(post_id)


@router.post("/posts/{post_id}/comments")
def post_comment(post_id: int, body: 评论内容, user_id: int = Depends(current_user_id)):
    """发表评论或回复：先写 社区评论，再分别给楼主发“评论”通知、给被回复的人发“回复”通知；通知整段用 try 包住，通知失败不能让评论本身失败。"""
    # 方法：评论：断言可发言 + 内容非空 + 长度限制，写评论表并把帖子评论数 +1。
    try:
        result = 社区功能.add_comment(user_id, post_id, body.content, body.parentId, body.imageUrl)
        content_text = body.content or ('[图片]' if body.imageUrl else '')
    except Exception as exc:
        raise _文案转错误(exc)
    try:
        post = one("SELECT user_id, content FROM `社区帖子` WHERE id=:pid", {"pid": post_id}) or {}
        if post.get("user_id"):
            通知功能.创建通知(int(post["user_id"]), "comment", user_id, post_id,
                              result.get("id"), f"评论了你的分享：{content_text[:80]}")
        if body.parentId:
            parent = one("SELECT user_id FROM `社区评论` WHERE id=:cid",
                         {"cid": body.parentId}) or {}
            if parent.get("user_id"):
                通知功能.创建通知(int(parent["user_id"]), "reply", user_id, post_id,
                                  result.get("id"), f"回复了你的评论：{content_text[:80]}")
    except Exception:
        pass
    return result


@router.post("/posts/{post_id}/like")
def post_like(post_id: int, user_id: int = Depends(current_user_id)):
    """点赞 / 再点一次取消"""
    try:
        return 社区功能.toggle_like(user_id, post_id)
    except Exception as exc:
        raise _文案转错误(exc)


@router.post("/posts/{post_id}/share")
def post_share(post_id: int, user_id: int = Depends(current_user_id)):
    """分享次数 +1（同一账号对同一条只计一次）"""
    try:
        return 社区功能.add_share(user_id, post_id)
    except Exception as exc:
        raise _文案转错误(exc)


@router.delete("/posts/{post_id}")
def post_delete(post_id: int, user_id: int = Depends(current_user_id)):
    """删除自己发布的分享"""
    try:
        return 社区功能.delete_post(user_id, post_id)
    except Exception as exc:
        raise _文案转错误(exc)


@router.get("/rank/history")
def get_rank_history(limit: int = 30):
    """历史榜单：按日期倒序，标注每期日期"""
    return 社区功能.rank_history(limit)


@router.get("/rank")
def get_rank(limit: int = 10, date: str | None = None,
             user_id: int = Depends(current_user_id)):
    """热度排行榜：不传 date 为今日实时榜；传历史日期读取当天快照"""
    target = None
    if date:
        try:
            target = date_cls.fromisoformat(date)
        except ValueError:
            raise HTTPException(400, "日期格式应为 YYYY-MM-DD")
    try:
        return 社区功能.rank(limit, target)
    except ValueError as exc:
        raise _文案转错误(exc)


@router.get("/users/{target_id}")
def get_user_profile(target_id: int, page: int = 1, size: int = 10,
                     user_id: int = Depends(current_user_id)):
    """查看别人的主页：公开资料、社交数据、关注关系、帖子"""
    try:
        return 社区功能.user_profile(user_id, target_id, page=page, size=size)
    except Exception as exc:
        raise _文案转错误(exc)


@router.post("/users/{target_id}/follow")
def follow_user(target_id: int, user_id: int = Depends(current_user_id)):
    """关注 / 取关某个同学"""
    try:
        result = 社区功能.toggle_follow(user_id, target_id)
        if result.get("following"):
            通知功能.创建通知(target_id, "follow", user_id, None, None, "关注了你")
        return result
    except Exception as exc:
        raise _文案转错误(exc)


@router.put("/users/{target_id}/remark")
def set_user_remark(target_id: int, body: 备注内容, user_id: int = Depends(current_user_id)):
    """给关注的人设置备注（空字符串恢复原昵称）"""
    try:
        return 社区功能.设置备注(user_id, target_id, body.remark)
    except Exception as exc:
        raise _文案转错误(exc)


@router.get("/social/me")
def social_me(user_id: int = Depends(current_user_id)):
    """我的社交数据：发帖、获赞、关注、粉丝、互关"""
    return 社区功能.social_stats(user_id)


@router.get("/followers")
def get_followers(user_id: int = Depends(current_user_id)):
    """关注我的人；unread 是新粉丝提醒数量"""
    return 社区功能.followers(user_id)


@router.post("/followers/read")
def read_followers(user_id: int = Depends(current_user_id)):
    """打开粉丝列表后清除新粉丝提醒"""
    return 社区功能.mark_followers_read(user_id)


@router.get("/my")
def get_my(page: int = 1, size: int = 10, user_id: int = Depends(current_user_id)):
    """我的分享列表：分页返回本人发过的帖子，个人主页和“我的动态”都用它。"""
    return 社区功能.my_posts(user_id, page=page, size=size)


@router.post("/upload")
async def upload_image(image: UploadFile = File(...), user_id: int = Depends(current_user_id)):
    """上传配图，存到 应用/公开资源/community，返回可直接访问的地址"""
    配图目录.mkdir(parents=True, exist_ok=True)
    后缀 = Path(image.filename or "").suffix.lower()
    if 后缀 not in 允许后缀:
        raise HTTPException(400, "只支持 jpg / png / webp 图片")

    content = await image.read()
    if not content:
        raise HTTPException(400, "图片为空")
    if len(content) > 最大字节:
        raise HTTPException(400, "图片超过 5MB，请压缩后再传")

    文件名 = f"{uuid.uuid4().hex}{后缀}"
    (配图目录 / 文件名).write_bytes(content)
    return {"url": f"/static/community/{文件名}"}


@router.get("/notifications")
def list_notifications(limit: int = 50, user_id: int = Depends(current_user_id)):
    """社区通知列表：评论、回复、关注等消息，按时间倒序取最近 N 条。"""
    return 通知功能.通知列表(user_id, limit)


@router.post("/notifications/read")
def read_notifications(body: dict = None, user_id: int = Depends(current_user_id)):
    """把通知标记为已读：body 里带 id 就只标这一条，不带就全标已读，兼容前端两种调用方式。"""
    notice_id = None
    if isinstance(body, dict):
        try:
            notice_id = int(body.get("id") or 0) or None
        except Exception:
            notice_id = None
    return 通知功能.标记已读(user_id, notice_id)


@router.post("/reports")
def report_content(body: 举报内容, user_id: int = Depends(current_user_id)):
    """举报内容：targetType 只接受 post/comment/user，写入 内容举报 表等管理员处理，原因截断到 300 字。"""
    target_type = body.targetType if body.targetType in ("post", "comment", "user") else "post"
    if not body.targetId:
        raise HTTPException(400, "举报对象不正确")
    execute("""
        INSERT INTO `内容举报` (reporter_id, target_type, target_id, reason)
        VALUES (:uid, :type, :tid, :reason)
    """, {"uid": user_id, "type": target_type, "tid": body.targetId, "reason": body.reason[:300]})
    return {"ok": True, "message": "已提交，管理员会尽快处理"}

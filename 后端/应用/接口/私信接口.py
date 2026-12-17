"""私信接口：会话列表 / 聊天记录 / 发送 / 未读数 / 可私信的人 / 文件与语音上传"""
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from ..配置 import PUBLIC_DIR
from ..安全 import current_user_id
from ..功能实现 import 私信功能

router = APIRouter(prefix="/api/messages", tags=["messages"])
语音目录 = PUBLIC_DIR / "messages"
文件目录 = PUBLIC_DIR / "messages" / "files"
语音后缀 = {".mp3", ".m4a", ".aac", ".wav", ".webm", ".ogg"}
文件后缀 = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
             ".txt", ".csv", ".zip", ".rar", ".7z"}
语音最大字节 = 10 * 1024 * 1024
文件最大字节 = 20 * 1024 * 1024


class MessageBody(BaseModel):
    to: int
    content: str = ""
    msgType: str = "text"


def _转错误(exc: Exception) -> HTTPException:
    """统一异常翻译：service 层抛 PermissionError 表示没权限（403）、LookupError 表示找不到人/消息（404），其余业务异常都按 400 返回，避免前端一律看到 500。"""
    if isinstance(exc, PermissionError):
        return HTTPException(403, str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(404, str(exc))
    return HTTPException(400, str(exc))


@router.get("/conversations")
def list_conversations(limit: int = 50, user_id: int = Depends(current_user_id)):
    """消息页：和谁的对话、最后一条、未读几条"""
    return 私信功能.conversations(user_id, limit)


@router.get("/with/{peer_id}")
def chat_with(peer_id: int, user_id: int = Depends(current_user_id)):
    """进入对话：拉双方全部消息，并把对方发来的标为已读"""
    try:
        return 私信功能.chat_with(user_id, peer_id)
    except Exception as exc:
        raise _转错误(exc)


@router.post("")
def send(body: MessageBody, user_id: int = Depends(current_user_id)):
    """发私信：文字 / 表情 / 图片 / 语音 / 文件 / 定位 / 菜品 / 社区帖子（只能发给已关注的人）"""
    # 方法：发消息：断言可私信（封禁/频次）+ 关注与互关规则 + 消息类型校验，通过后落私信表。
    try:
        return 私信功能.send_message(user_id, body.to, body.content, body.msgType)
    except Exception as exc:
        raise _转错误(exc)


@router.post("/upload-voice")
async def upload_voice(image: UploadFile = File(...), user_id: int = Depends(current_user_id)):
    """上传私信语音，返回 /static/messages/... 地址；图片上传仍走 /community/upload"""
    # 方法：语音上传：校验格式与时长上限，存进公开资源的 messages 目录并返回可播放地址。
    if not image.filename:
        raise HTTPException(400, "语音文件缺少文件名")

    后缀 = Path(image.filename).suffix.lower() or ".mp3"
    if 后缀 not in 语音后缀:
        raise HTTPException(400, "只支持 mp3 / m4a / aac / wav / webm 语音")

    content = await image.read()
    if not content:
        raise HTTPException(400, "语音为空")
    if len(content) > 语音最大字节:
        raise HTTPException(400, "语音超过 10MB，请缩短后重试")

    语音目录.mkdir(parents=True, exist_ok=True)
    文件名 = f"{uuid.uuid4().hex}{后缀}"
    (语音目录 / 文件名).write_bytes(content)
    return {"url": f"/static/messages/{文件名}"}


@router.post("/upload-file")
async def upload_file(image: UploadFile = File(...), name: str = Form(""),
                      user_id: int = Depends(current_user_id)):
    """上传私信文件（PDF / Word / Excel / PPT / TXT / CSV / 压缩包），最大 20MB"""
    if not image.filename and not name:
        raise HTTPException(400, "文件缺少文件名")

    显示名 = Path(name or image.filename or "文件").name
    后缀 = Path(显示名).suffix.lower() or Path(image.filename or "").suffix.lower()
    if 后缀 not in 文件后缀:
        raise HTTPException(400, "只支持 PDF、Word、Excel、PPT、TXT、CSV、ZIP、RAR、7Z 文件")

    content = await image.read()
    if not content:
        raise HTTPException(400, "文件为空")
    if len(content) > 文件最大字节:
        raise HTTPException(400, "文件超过 20MB，请压缩后再发")

    文件目录.mkdir(parents=True, exist_ok=True)
    文件名 = f"{uuid.uuid4().hex}{后缀}"
    (文件目录 / 文件名).write_bytes(content)
    return {
        "url": f"/static/messages/files/{文件名}",
        "name": 显示名,
        "size": len(content),
    }


@router.get("/unread")
def unread(user_id: int = Depends(current_user_id)):
    """未读总数（消息 tab 红点用）"""
    return {"unread": 私信功能.unread_count(user_id)}


@router.get("/users")
def users(keyword: str = "", user_id: int = Depends(current_user_id)):
    """发起新私信时选人"""
    return 私信功能.chat_users(user_id, keyword)

"""订阅消息配置与授权记录"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..安全 import current_user_id
from ..数据库连接.连接 import one
from ..功能实现 import 微信服务, 通知功能

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


class 订阅项(BaseModel):
    templateId: str = ""
    scene: str = "general"
    accepted: bool = False


class 订阅请求(BaseModel):
    items: list[订阅项] = []


@router.get("/config")
def config(user_id: int = Depends(current_user_id)):
    """订阅消息配置：返回微信侧是否具备推送能力（AppID/Secret/模板状态）以及该用户在各个模板上的授权结果，前端据此决定显示哪些提醒开关。"""
    # 方法：订阅配置：返回可用模板与后端是否启用，前端据此决定订阅按钮是否可点。
    state = 微信服务.配置状态()
    subs = {}
    try:
        from ..数据库连接.连接 import rows
        for row in rows("""
            SELECT template_id, scene, accepted FROM `通知订阅`
            WHERE user_id=:uid ORDER BY id DESC
        """, {"uid": user_id}):
            subs[row["template_id"]] = bool(row.get("accepted"))
    # 通知订阅 表在早期版本库里可能不存在，读失败就当没有授权记录，不影响页面打开
    except Exception:
        pass
    return {"data": {**state, "subscriptions": subs}}


@router.post("/subscribe")
def subscribe(body: 订阅请求, user_id: int = Depends(current_user_id)):
    """保存订阅授权：把前端 wx.requestSubscribeMessage 的结果逐条写入 通知订阅 表，模板 ID 为空的项直接跳过，最后返回真正记录了几项。"""
    # 方法：订阅记录：保存用户对每个模板的“要/不要”，后续推送只发给同意的人。
    if not body.items:
        raise HTTPException(400, "没有要保存的订阅项")
    saved = 0
    for item in body.items:
        tid = (item.templateId or "").strip()
        if not tid:
            continue
        通知功能.记录订阅(user_id, tid, item.scene or "general", bool(item.accepted))
        saved += 1
    return {"ok": True, "message": f"已记录 {saved} 项提醒授权", "saved": saved}

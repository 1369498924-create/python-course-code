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
    state = 微信服务.配置状态()
    subs = {}
    try:
        from ..数据库连接.连接 import rows
        for row in rows("""
            SELECT template_id, scene, accepted FROM notification_subscriptions
            WHERE user_id=:uid ORDER BY id DESC
        """, {"uid": user_id}):
            subs[row["template_id"]] = bool(row.get("accepted"))
    except Exception:
        pass
    return {"data": {**state, "subscriptions": subs}}


@router.post("/subscribe")
def subscribe(body: 订阅请求, user_id: int = Depends(current_user_id)):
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

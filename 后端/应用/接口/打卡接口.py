"""营养打卡接口：汇总（连续/累计/徽章）与一键打卡"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..安全 import current_user_id
from ..功能实现 import 打卡功能

router = APIRouter(prefix="/api/checkin", tags=["checkin"])


class WearBadgeBody(BaseModel):
    badgeKey: str = ""


@router.get("/summary")
def checkin_summary(user_id: int = Depends(current_user_id)):
    return {"data": 打卡功能.汇总(user_id)}


@router.post("")
def checkin(user_id: int = Depends(current_user_id)):
    return 打卡功能.打卡(user_id)


@router.put("/badge")
def wear_badge(body: WearBadgeBody, user_id: int = Depends(current_user_id)):
    return 打卡功能.佩戴徽章(user_id, body.badgeKey)


@router.post("/badges/seen")
def badges_seen(user_id: int = Depends(current_user_id)):
    return {"data": {"updated": 打卡功能.标记徽章已展示(user_id)}}

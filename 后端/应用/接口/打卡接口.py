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
    """打卡汇总：连续打卡天数、累计天数、当前佩戴徽章、新获得未展示的徽章，具体算法在 功能实现/打卡功能.汇总，这里只做转发。"""
    return {"data": 打卡功能.汇总(user_id)}


@router.post("")
def checkin(user_id: int = Depends(current_user_id)):
    """一键打卡：写一条今日 打卡记录 并结算当日徽章；今天已经打过则直接返回既有结果，不会重复计天数。"""
    # 方法：打卡编排：调打卡功能的打卡判定与徽章同步，返回连续天数、累计天数和新解锁徽章。
    return 打卡功能.打卡(user_id)


@router.put("/badge")
def wear_badge(body: WearBadgeBody, user_id: int = Depends(current_user_id)):
    """佩戴或取消佩戴某枚已获得的徽章，写入 用户勋章 的佩戴标记，首页头像旁展示用。"""
    return 打卡功能.佩戴徽章(user_id, body.badgeKey)


@router.post("/badges/seen")
def badges_seen(user_id: int = Depends(current_user_id)):
    """把新获得徽章的“已展示”标记落库，避免每次进入打卡页都重复弹获得动画。"""
    return {"data": {"updated": 打卡功能.标记徽章已展示(user_id)}}

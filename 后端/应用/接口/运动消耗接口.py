"""运动消耗：总览 / 参数读写 / 记录 / 删除"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..数据库连接.连接 import execute
from ..安全 import current_user_id
from ..功能实现.运动消耗 import add_log, build_overview, get_settings, save_settings

router = APIRouter(prefix="/api/exercise", tags=["exercise"])


class LogBody(BaseModel):
    type: str
    amount: float | None = None
    durationMin: float | None = None
    reps: float | None = None
    sets: float | None = None
    note: str | None = ""


@router.get("/overview")
def overview(user_id: int = Depends(current_user_id)):
    """运动总览：今日消耗、本周消耗、净摄入（吃进去减运动消耗）、最近记录列表，计算在 功能实现/运动消耗.build_overview。"""
    # 方法：运动总览：调运动消耗的 build_overview，用摄入减消耗算净摄入，并按缺口给出每种运动的完成量。
    return {"data": build_overview(user_id)}


@router.get("/settings")
def settings(user_id: int = Depends(current_user_id)):
    """读取该用户的运动参数（体重、日常活动系数、目标等），这些参数决定消耗估算的基数。"""
    return {"data": get_settings(user_id)}


@router.put("/settings")
def update_settings(body: dict, user_id: int = Depends(current_user_id)):
    """保存运动参数：整包 dict 直接透传给 save_settings，前端只传改动过的键也能用；返回保存后的总览，省一次请求。"""
    save_settings(user_id, body)
    return {"data": build_overview(user_id), "message": "参数已保存"}


@router.post("/logs")
def create_log(body: LogBody, user_id: int = Depends(current_user_id)):
    """新增一条运动记录：type 为运动类型，amount/durationMin/reps/sets 按运动种类选填；参数不合法时把 ValueError 转成 400。"""
    try:
        return add_log(user_id, body.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.delete("/logs/{log_id}")
def delete_log(log_id: int, user_id: int = Depends(current_user_id)):
    """删除本人某条运动记录，带 user_id 条件，删不到别人的数据。"""
    execute("DELETE FROM `运动记录` WHERE id = :id AND user_id = :uid", {"id": log_id, "uid": user_id})
    return {"message": "已删除", "data": build_overview(user_id)}

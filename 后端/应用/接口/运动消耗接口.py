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
    return {"data": build_overview(user_id)}


@router.get("/settings")
def settings(user_id: int = Depends(current_user_id)):
    return {"data": get_settings(user_id)}


@router.put("/settings")
def update_settings(body: dict, user_id: int = Depends(current_user_id)):
    save_settings(user_id, body)
    return {"data": build_overview(user_id), "message": "参数已保存"}


@router.post("/logs")
def create_log(body: LogBody, user_id: int = Depends(current_user_id)):
    try:
        return add_log(user_id, body.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.delete("/logs/{log_id}")
def delete_log(log_id: int, user_id: int = Depends(current_user_id)):
    execute("DELETE FROM exercise_logs WHERE id = :id AND user_id = :uid", {"id": log_id, "uid": user_id})
    return {"message": "已删除", "data": build_overview(user_id)}

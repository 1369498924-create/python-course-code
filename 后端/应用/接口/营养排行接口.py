"""营养排行榜接口：日榜 / 历史日榜 / 总榜"""
from fastapi import APIRouter, Depends, Query

from ..安全 import current_user_id
from ..功能实现 import 营养排行

router = APIRouter(prefix="/api/rank", tags=["rank"])


@router.get("/nutrition")
def nutrition_rank(
    date: str = Query("", max_length=10, description="YYYY-MM-DD，留空为今天"),
    user_id: int = Depends(current_user_id),
):
    return {"data": 营养排行.日榜(date or None, user_id)}


@router.get("/nutrition/history")
def nutrition_rank_history(
    limit: int = Query(30, ge=1, le=90),
    user_id: int = Depends(current_user_id),
):
    return {"data": 营养排行.历史(limit)}


@router.get("/nutrition/total")
def nutrition_rank_total(
    days: int = Query(30, ge=1, le=90),
    user_id: int = Depends(current_user_id),
):
    return {"data": 营养排行.总榜(days, user_id)}

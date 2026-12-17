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
    """今日日榜：按指定日期（默认今天）统计每个用户的营养达成得分并排名，同时返回当前用户的名次；真实计算在 功能实现/营养排行.日榜。"""
    # 方法：日榜接口：直接调营养排行的日榜打分，附当前用户名次。
    return {"data": 营养排行.日榜(date or None, user_id)}


@router.get("/nutrition/history")
def nutrition_rank_history(
    limit: int = Query(30, ge=1, le=90),
    user_id: int = Depends(current_user_id),
):
    """历史日榜：列出最近 N 天（1~90，默认 30）每天的榜单快照，用于排行榜页左右滑动查看往日成绩。"""
    return {"data": 营养排行.历史(limit)}


@router.get("/nutrition/total")
def nutrition_rank_total(
    days: int = Query(30, ge=1, le=90),
    user_id: int = Depends(current_user_id),
):
    """总榜：按最近 N 天（1~90，默认 30）的累计得分排名，衡量长期饮食习惯而不是单日运气。"""
    # 方法：总榜接口：按“每日前 10 再汇总”的口径算累计榜。
    return {"data": 营养排行.总榜(days, user_id)}

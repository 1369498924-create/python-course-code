"""饮食预算接口：今日预算概况、本餐套餐、选择套餐记入"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..安全 import current_user_id
from ..功能实现 import 套餐预算

router = APIRouter(prefix="/api/budget", tags=["budget"])


class ApplyBody(BaseModel):
    mealType: str = "lunch"
    style: str = "balanced"


class BudgetBody(BaseModel):
    budget: float | None = None
    breakfast: float | None = None
    lunch: float | None = None
    dinner: float | None = None


@router.put("")
def set_budget(body: BudgetBody, user_id: int = Depends(current_user_id)):
    """保存餐费预算：总预算和早/午/晚分餐预算都可以只传一部分，值为 None 表示这次不改该项，实际写库在 套餐预算.设置预算。"""
    return 套餐预算.设置预算(
        user_id,
        body.budget,
        breakfast=body.breakfast,
        lunch=body.lunch,
        dinner=body.dinner,
    )


@router.get("/summary")
def budget_summary(mealType: str = "lunch", user_id: int = Depends(current_user_id)):
    """某餐的预算概况：预算金额、已花费、剩余、可选套餐数量，前端预算卡片直接用。"""
    return {"data": 套餐预算.概况(user_id, mealType)}


@router.get("/packages")
def budget_packages(mealType: str = "lunch", user_id: int = Depends(current_user_id)):
    """按预算生成候选套餐：同一餐给出几种搭配风格（均衡/高蛋白/低脂等），每套带总价与总热量。"""
    return {"data": 套餐预算.套餐(user_id, mealType)}


@router.post("/apply")
def budget_apply(body: ApplyBody, user_id: int = Depends(current_user_id)):
    """用户选中某个套餐后调用：把套餐里的菜品拆成 三餐记录 + 餐次明细 写进去，同时返回更新后的预算概况。"""
    return 套餐预算.应用套餐(user_id, body.mealType, body.style)

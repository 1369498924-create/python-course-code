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
    return 套餐预算.设置预算(
        user_id,
        body.budget,
        breakfast=body.breakfast,
        lunch=body.lunch,
        dinner=body.dinner,
    )


@router.get("/summary")
def budget_summary(mealType: str = "lunch", user_id: int = Depends(current_user_id)):
    return {"data": 套餐预算.概况(user_id, mealType)}


@router.get("/packages")
def budget_packages(mealType: str = "lunch", user_id: int = Depends(current_user_id)):
    return {"data": 套餐预算.套餐(user_id, mealType)}


@router.post("/apply")
def budget_apply(body: ApplyBody, user_id: int = Depends(current_user_id)):
    return 套餐预算.应用套餐(user_id, body.mealType, body.style)

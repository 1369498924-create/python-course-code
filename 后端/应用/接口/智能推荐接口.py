"""个性化推荐接口：全天 / 早午晚三餐"""
from fastapi import APIRouter, Depends, Query

from ..安全 import current_user_id
from ..功能实现.个性化推荐 import recommend, recommend_meal
from ..工具函数 import parse_tags

router = APIRouter(prefix="/api/recommendation", tags=["recommendation"])


@router.get("")
def get_recommendation(
    exclude_allergen: str | None = Query(None, alias="excludeAllergen"),
    mealType: str = Query("all"),
    skipMeals: str = Query(""),
    user_id: int = Depends(current_user_id),
):
    allergies = parse_tags(exclude_allergen)
    if mealType in ("breakfast", "lunch", "dinner"):
        return recommend_meal(user_id, mealType, allergies, skipMeals)
    return recommend(user_id, allergies)

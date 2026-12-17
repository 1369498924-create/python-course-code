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
    """智能推荐入口：前端用 mealType 区分全天（all）还是早/午/晚单餐；excludeAllergen 是逗号分隔的忌口标签，解析成列表后透传给 个性化推荐，单餐走 recommend_meal，全天走 recommend。"""
    allergies = parse_tags(exclude_allergen)
    if mealType in ("breakfast", "lunch", "dinner"):
        return recommend_meal(user_id, mealType, allergies, skipMeals)
    return recommend(user_id, allergies)

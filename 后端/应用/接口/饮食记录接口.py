"""饮食记录：列表 / 新增（事务写入明细）/ 删除 / 拍照识别"""
import json
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import text

from ..数据库连接.连接 import execute, one, rows, transaction
from ..安全 import current_user_id
from ..功能实现 import 图像识别
from ..工具函数 import date_of, num, today_str

router = APIRouter(prefix="/api/meals", tags=["meals"])


class MealItem(BaseModel):
    dishName: str | None = None
    name: str | None = None
    portion: float = 1
    calories: float = 0
    protein: float = 0
    carbs: float = 0
    fat: float = 0
    fiber: float = 0
    vitaminA: float = 0
    vitaminC: float = 0
    calcium: float = 0
    iron: float = 0
    sodium: float = 0
    price: float = 0


class MealBody(BaseModel):
    mealType: str = ""
    mealDate: str | None = None
    note: str | None = ""
    items: list[MealItem] = []


@router.get("")
def list_meals(date: str | None = None, user_id: int = Depends(current_user_id)):
    sql = "SELECT * FROM meal_records WHERE user_id = :uid"
    params: dict[str, Any] = {"uid": user_id}
    if date:
        sql += " AND meal_date = :d"
        params["d"] = date
    sql += " ORDER BY created_at DESC, id DESC"

    records = rows(sql, params)
    if not records:
        return {"data": [], "userId": user_id}

    ids = [r["id"] for r in records]
    items = rows(
        f"SELECT * FROM meal_items WHERE meal_record_id IN ({', '.join(str(i) for i in ids)})"
    )
    result = []
    for r in records:
        result.append({
            "id": r["id"], "mealType": r["meal_type"], "mealDate": date_of(r["meal_date"]),
            "totalCalories": r["total_calories"],
            "totalProtein": num(r["total_protein"]), "totalCarbs": num(r["total_carbs"]),
            "totalFat": num(r["total_fat"]), "totalFiber": num(r["total_fiber"]),
            "totalVitaminA": num(r["total_vitamin_a"]), "totalVitaminC": num(r["total_vitamin_c"]),
            "totalCalcium": num(r["total_calcium"]), "totalIron": num(r["total_iron"]),
            "totalSodium": num(r["total_sodium"]), "note": r["note"],
            "totalPrice": num(r.get("total_price")),
            "items": [
                {
                    "dishName": i["dish_name"], "portion": num(i["portion"]),
                    "calories": i["calories"], "protein": num(i["protein"]),
                    "carbs": num(i["carbs"]), "fat": num(i["fat"]), "fiber": num(i["fiber"]),
                    "vitaminA": num(i["vitamin_a"]), "vitaminC": num(i["vitamin_c"]),
                    "calcium": num(i["calcium"]), "iron": num(i["iron"]), "sodium": num(i["sodium"]),
                }
                for i in items if i["meal_record_id"] == r["id"]
            ],
        })
    return {"data": result, "userId": user_id}


@router.post("")
def create_meal(body: MealBody, user_id: int = Depends(current_user_id)):
    if not body.mealType:
        raise HTTPException(400, "请选择餐次")
    if not body.items:
        raise HTTPException(400, "请选择菜品")

    def portion(item: MealItem) -> float:
        p = num(item.portion) or 1
        return max(0.5, min(3, p))

    totals = {
        "calories": sum(num(i.calories) * portion(i) for i in body.items),
        "protein": sum(num(i.protein) * portion(i) for i in body.items),
        "carbs": sum(num(i.carbs) * portion(i) for i in body.items),
        "fat": sum(num(i.fat) * portion(i) for i in body.items),
        "fiber": sum(num(i.fiber) * portion(i) for i in body.items),
        "vitaminA": sum(num(i.vitaminA) * portion(i) for i in body.items),
        "vitaminC": sum(num(i.vitaminC) * portion(i) for i in body.items),
        "calcium": sum(num(i.calcium) * portion(i) for i in body.items),
        "iron": sum(num(i.iron) * portion(i) for i in body.items),
        "sodium": sum(num(i.sodium) * portion(i) for i in body.items),
        "price": sum(num(getattr(i, "price", 0)) * portion(i) for i in body.items),
    }

    try:
        with transaction() as conn:
            record_id = conn.execute(text("""
                INSERT INTO meal_records
                (user_id, meal_type, meal_date, total_calories, total_protein, total_carbs, total_fat,
                 total_fiber, total_vitamin_a, total_vitamin_c, total_calcium, total_iron, total_sodium,
                 total_price, note)
                VALUES (:uid, :type, :d, :cal, :pro, :carb, :fat, :fiber, :va, :vc, :ca, :fe, :na,
                        :price, :note)
            """), {
                "uid": user_id, "type": body.mealType, "d": body.mealDate or today_str(),
                "cal": round(totals["calories"]),
                "pro": round(totals["protein"], 1), "carb": round(totals["carbs"], 1),
                "fat": round(totals["fat"], 1), "fiber": round(totals["fiber"], 1),
                "va": round(totals["vitaminA"], 1), "vc": round(totals["vitaminC"], 1),
                "ca": round(totals["calcium"], 1), "fe": round(totals["iron"], 1),
                "na": round(totals["sodium"], 1), "price": round(totals["price"], 1),
                "note": body.note or "",
            }).lastrowid

            for item in body.items:
                p = portion(item)
                conn.execute(text("""
                    INSERT INTO meal_items
                    (meal_record_id, dish_name, portion, calories, protein, carbs, fat,
                     fiber, vitamin_a, vitamin_c, calcium, iron, sodium)
                    VALUES (:rid, :name, :p, :cal, :pro, :carb, :fat, :fiber, :va, :vc, :ca, :fe, :na)
                """), {
                    "rid": record_id,
                    "name": item.dishName or item.name or "未知菜品",
                    "p": round(p, 1),
                    "cal": round(num(item.calories) * p),
                    "pro": num(item.protein), "carb": num(item.carbs), "fat": num(item.fat),
                    "fiber": round(num(item.fiber) * p, 1),
                    "va": round(num(item.vitaminA) * p, 1),
                    "vc": round(num(item.vitaminC) * p, 1),
                    "ca": round(num(item.calcium) * p, 1),
                    "fe": round(num(item.iron) * p, 1),
                    "na": round(num(item.sodium) * p, 1),
                })
    except Exception as exc:
        raise HTTPException(500, f"保存失败：{exc}")

    return {"id": record_id, "message": "记录成功", "userId": user_id}


@router.delete("/{meal_id}")
def delete_meal(meal_id: int, user_id: int = Depends(current_user_id)):
    result = execute(
        "DELETE FROM meal_records WHERE id = :id AND user_id = :uid",
        {"id": meal_id, "uid": user_id},
    )
    if result["rowcount"] == 0:
        raise HTTPException(404, "记录不存在或不属于当前账号")
    return {"message": "已删除"}


@router.post("/recognize")
async def recognize(image: UploadFile = File(...), user_id: int = Depends(current_user_id)):
    """真模型识别：豆包视觉先识别菜名/份量，命中菜品库用库值，新菜再由大模型估算营养"""
    content = await image.read()
    if not content:
        raise HTTPException(400, "图片为空")
    if len(content) > 12 * 1024 * 1024:
        raise HTTPException(413, "图片太大，请压缩后再试")
    try:
        result = 图像识别.recognize(content)
    except RuntimeError as exc:
        # 模型没装好时明确报错，绝不再随机返回假数据
        raise HTTPException(503, f"识别模型未就绪：{exc}")
    # 留一份识别历史，方便用户之后纠错、复用到常用菜
    try:
        dishes = result.get("dishes") or []
        first = dishes[0] if dishes else {}
        info = execute("""
            INSERT INTO recognition_history
                (user_id, predicted_name, confidence, nutrition_json)
            VALUES (:uid, :name, :conf, :json)
        """, {
            "uid": user_id,
            "name": str(first.get("name") or "")[:100],
            "conf": float(first.get("confidence") or 0),
            "json": json.dumps(result, ensure_ascii=False),
        })
        result["historyId"] = info.get("insert_id")
    except Exception:
        pass
    return result

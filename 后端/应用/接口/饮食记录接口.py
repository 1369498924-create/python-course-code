"""饮食记录：列表 / 新增（事务写入明细）/ 删除 / 拍照识别"""
import json
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import text

from ..数据库连接.连接 import execute, one, rows, transaction
from ..安全 import current_user_id
from ..功能实现 import 图像识别
from ..功能实现.份量估算 import 标准份克, 换算
from ..工具函数 import date_of, num, today_str

router = APIRouter(prefix="/api/meals", tags=["meals"])


class MealItem(BaseModel):
    dishName: str | None = None
    name: str | None = None
    portion: float = 1
    grams: float = 0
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
    """饮食记录列表：可选按日期过滤，先查 三餐记录 再一次性查出这些记录下的全部 餐次明细，在内存里按 meal_record_id 归类，避免每条记录单独查一次库。"""
    # 方法：按日期区间查询：先取主表再按餐次分组，明细挂回对应餐次，前端一次渲染。
    sql = "SELECT * FROM `三餐记录` WHERE user_id = :uid"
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
        f"SELECT * FROM `餐次明细` WHERE meal_record_id IN ({', '.join(str(i) for i in ids)})"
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
    """新增一餐：菜品库营养按每 100 克存，这里按前端给的克重（没给就按标准份×份数）折算成本次实际摄入，先汇总写 三餐记录 拿到自增 id，再逐菜写 餐次明细，两张表在同一个事务里，任一失败整体回滚。"""
    # 方法：写餐事务：主表记餐次与合计，明细逐项按份量折算营养后写子表，两项同一事务提交。
    if not body.mealType:
        raise HTTPException(400, "请选择餐次")
    if not body.items:
        raise HTTPException(400, "请选择菜品")

    def portion(item: MealItem) -> float:
        # 方法：份量换算：复用例分量估算的查表与折算，只返回克重与营养，不写库。
        p = num(item.portion) or 1
        return max(0.5, min(5, p))

    # 菜品库营养按每 100 克存；这里按“克重”折算，不再把 1 份当成 100 克。
    计算项 = []
    for item in body.items:
        name = item.dishName or item.name or "未知菜品"
        row = one("SELECT calories, kind FROM `菜品` WHERE name = :n", {"n": name}) or {}
        per100 = num(row.get("calories")) or num(item.calories)
        kind = str(row.get("kind") or "")
        base_grams = 标准份克(name, kind)
        克 = num(item.grams) or (base_grams * portion(item))
        # 克重兜底在 1~3000 之间，防止前端传 0 或离谱大数把营养算飞
        克 = max(1.0, min(3000.0, 克))
        factor = 克 / 100.0
        份数 = round(克 / base_grams, 2) if base_grams else portion(item)
        计算项.append({"item": item, "name": name, "per100": per100, "grams": 克,
                       "factor": factor, "servings": 份数})

    totals = {
        "calories": sum(x["per100"] * x["factor"] for x in 计算项),
        "protein": sum(num(x["item"].protein) * x["factor"] for x in 计算项),
        "carbs": sum(num(x["item"].carbs) * x["factor"] for x in 计算项),
        "fat": sum(num(x["item"].fat) * x["factor"] for x in 计算项),
        "fiber": sum(num(x["item"].fiber) * x["factor"] for x in 计算项),
        "vitaminA": sum(num(x["item"].vitaminA) * x["factor"] for x in 计算项),
        "vitaminC": sum(num(x["item"].vitaminC) * x["factor"] for x in 计算项),
        "calcium": sum(num(x["item"].calcium) * x["factor"] for x in 计算项),
        "iron": sum(num(x["item"].iron) * x["factor"] for x in 计算项),
        "sodium": sum(num(x["item"].sodium) * x["factor"] for x in 计算项),
        "price": sum(num(getattr(x["item"], "price", 0)) * x["servings"] for x in 计算项),
    }

    try:
        # 主表与明细必须同事务，避免出现有记录没菜品的半截数据
        with transaction() as conn:
            record_id = conn.execute(text("""
                INSERT INTO `三餐记录`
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

            for x in 计算项:
                item = x["item"]
                conn.execute(text("""
                    INSERT INTO `餐次明细`
                    (meal_record_id, dish_name, portion, calories, protein, carbs, fat,
                     fiber, vitamin_a, vitamin_c, calcium, iron, sodium)
                    VALUES (:rid, :name, :p, :cal, :pro, :carb, :fat, :fiber, :va, :vc, :ca, :fe, :na)
                """), {
                    "rid": record_id,
                    "name": x["name"],
                    "p": round(x["servings"], 1),
                    "cal": round(x["per100"] * x["factor"]),
                    "pro": round(num(item.protein) * x["factor"], 1),
                    "carb": round(num(item.carbs) * x["factor"], 1),
                    "fat": round(num(item.fat) * x["factor"], 1),
                    "fiber": round(num(item.fiber) * x["factor"], 1),
                    "va": round(num(item.vitaminA) * x["factor"], 1),
                    "vc": round(num(item.vitaminC) * x["factor"], 1),
                    "ca": round(num(item.calcium) * x["factor"], 1),
                    "fe": round(num(item.iron) * x["factor"], 1),
                    "na": round(num(item.sodium) * x["factor"], 1),
                })
    except Exception as exc:
        raise HTTPException(500, f"保存失败：{exc}")

    return {"id": record_id, "message": "记录成功", "userId": user_id}


@router.delete("/{meal_id}")
def delete_meal(meal_id: int, user_id: int = Depends(current_user_id)):
    """删除本人某餐记录：只删 三餐记录 主表，餐次明细由外键级联或后续清理，rowcount 为 0 说明不是自己的记录。"""
    result = execute(
        "DELETE FROM `三餐记录` WHERE id = :id AND user_id = :uid",
        {"id": meal_id, "uid": user_id},
    )
    if result["rowcount"] == 0:
        raise HTTPException(404, "记录不存在或不属于当前账号")
    return {"message": "已删除"}


@router.post("/recognize")
async def recognize(image: UploadFile = File(...), user_id: int = Depends(current_user_id)):
    """本地图像模型识别菜品，命中菜品库后用库里的真实营养值"""
    # 方法：识别转发：调图像识别链路并把结果整理成菜品列表返回，不在这里做模型推理。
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
            INSERT INTO `识别历史`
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

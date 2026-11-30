"""识别历史 / 纠错 / 常用菜 / 条形码包装食品"""
import json
import time

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..安全 import current_user_id
from ..数据库连接.连接 import execute, one, rows

router = APIRouter(prefix="/api", tags=["food-extra"])


class 纠错请求(BaseModel):
    name: str = ""
    nutrition: dict = {}
    saveFavorite: bool = True


class 常用菜请求(BaseModel):
    dishName: str = ""
    calories: float = 0
    protein: float = 0
    carbs: float = 0
    fat: float = 0
    fiber: float = 0
    sodium: float = 0
    price: float = 0
    source: str = "manual"


@router.get("/recognition/history")
def recognition_history(limit: int = 20, user_id: int = Depends(current_user_id)):
    data = rows("""
        SELECT id, predicted_name, corrected_name, confidence, nutrition_json, created_at
        FROM recognition_history WHERE user_id=:uid
        ORDER BY id DESC LIMIT :limit
    """, {"uid": user_id, "limit": max(1, min(limit, 100))})
    result = []
    for row in data:
        payload = {}
        try:
            payload = json.loads(row.get("nutrition_json") or "{}")
        except Exception:
            payload = {}
        result.append({
            "id": row["id"],
            "predicted_name": row["predicted_name"],
            "corrected_name": row["corrected_name"],
            "confidence": row["confidence"],
            "created_at": row["created_at"],
            "dishes": payload.get("dishes") or [],
        })
    return {"data": result}


@router.put("/recognition/{history_id}/correct")
def correct_recognition(history_id: int, body: 纠错请求, user_id: int = Depends(current_user_id)):
    name = (body.name or "").strip()[:100]
    if not name:
        raise HTTPException(400, "请填写正确的菜名")
    row = one("SELECT * FROM recognition_history WHERE id=:id AND user_id=:uid",
              {"id": history_id, "uid": user_id})
    if not row:
        raise HTTPException(404, "识别记录不存在")
    nutrition = body.nutrition or {}
    payload = {}
    try:
        payload = json.loads(row.get("nutrition_json") or "{}")
    except Exception:
        payload = {}
    execute("""
        UPDATE recognition_history SET corrected_name=:name, nutrition_json=:json
        WHERE id=:id AND user_id=:uid
    """, {"name": name, "json": json.dumps({**payload, "corrected": nutrition}, ensure_ascii=False),
          "id": history_id, "uid": user_id})
    if body.saveFavorite:
        保存常用菜(user_id, name, nutrition, "recognition")
    return {"ok": True, "message": "已更正并记入常用菜"}


def 保存常用菜(user_id: int, name: str, nutrition: dict, source: str) -> None:
    execute("""
        INSERT INTO favorite_dishes
            (user_id, dish_name, calories, protein, carbs, fat, fiber, sodium, price, source)
        VALUES (:uid, :name, :cal, :p, :c, :f, :fi, :na, :pr, :src)
        ON DUPLICATE KEY UPDATE
            calories=VALUES(calories), protein=VALUES(protein), carbs=VALUES(carbs),
            fat=VALUES(fat), fiber=VALUES(fiber), sodium=VALUES(sodium), price=VALUES(price),
            source=VALUES(source), last_used_at=NOW()
    """, {
        "uid": user_id, "name": name[:100],
        "cal": float(nutrition.get("calories") or 0), "p": float(nutrition.get("protein") or 0),
        "c": float(nutrition.get("carbs") or 0), "f": float(nutrition.get("fat") or 0),
        "fi": float(nutrition.get("fiber") or 0), "na": float(nutrition.get("sodium") or 0),
        "pr": float(nutrition.get("price") or 0), "src": source[:24],
    })


@router.get("/favorites")
def list_favorites(user_id: int = Depends(current_user_id)):
    return {"data": rows("""
        SELECT id, dish_name, calories, protein, carbs, fat, fiber, sodium, price, source, use_count, last_used_at
        FROM favorite_dishes WHERE user_id=:uid ORDER BY last_used_at DESC
    """, {"uid": user_id})}


@router.post("/favorites")
def add_favorite(body: 常用菜请求, user_id: int = Depends(current_user_id)):
    name = (body.dishName or "").strip()[:100]
    if not name:
        raise HTTPException(400, "请填写菜名")
    保存常用菜(user_id, name, body.dict(), body.source or "manual")
    return {"ok": True, "message": "已加入常用菜"}


@router.delete("/favorites/{favorite_id}")
def delete_favorite(favorite_id: int, user_id: int = Depends(current_user_id)):
    result = execute("DELETE FROM favorite_dishes WHERE id=:id AND user_id=:uid",
                     {"id": favorite_id, "uid": user_id})
    if not result["rowcount"]:
        raise HTTPException(404, "常用菜不存在")
    return {"ok": True, "message": "已移除"}


def _归一化条码营养(p: dict) -> dict:
    n = p.get("nutriments") or {}

    def g(key, default=0):
        try:
            return round(float(n.get(key) or default), 1)
        except Exception:
            return default

    return {
        "calories": g("energy-kcal_100g"),
        "protein": g("proteins_100g"), "carbs": g("carbohydrates_100g"),
        "fat": g("fat_100g"), "fiber": g("fiber_100g"), "sodium": g("sodium_100g"),
    }


@router.get("/barcode/{code}")
def barcode(code: str, user_id: int = Depends(current_user_id)):
    code = "".join(ch for ch in code if ch.isdigit())[:40]
    if len(code) < 8:
        raise HTTPException(400, "条形码格式不正确")
    cached = one("SELECT * FROM barcode_products WHERE barcode=:code", {"code": code})
    if cached:
        try:
            nutrition = json.loads(cached.get("nutrition_json") or "{}")
        except Exception:
            nutrition = {}
        return {"data": {
            "barcode": code, "name": cached.get("product_name"),
            "brand": cached.get("brand"), "nutrition": nutrition,
            "image": cached.get("image_url"), "source": cached.get("source"),
        }, "cached": True}
    # 本地没有时，回源到 OpenFoodFacts；国内商品覆盖有限，查不到就明确提示手动输入
    try:
        with httpx.Client(timeout=10) as client:
            resp = client.get(
                f"https://world.openfoodfacts.org/api/v2/product/{code}.json",
                headers={"User-Agent": "CanteenNutritionAssistant/2.0"},
            )
            data = resp.json() if resp.status_code == 200 else {}
    except Exception:
        data = {}
    product = data.get("product") if isinstance(data, dict) else None
    if not isinstance(product, dict):
        raise HTTPException(404, "条码库暂未收录，请手动输入食品名和营养")
    nutrition = _归一化条码营养(product)
    name = str(product.get("product_name_zh") or product.get("product_name") or "")[:160]
    brand = str(product.get("brands") or "")[:120]
    image = str(product.get("image_front_url") or product.get("image_url") or "")[:255]
    execute("""
        INSERT INTO barcode_products (barcode, product_name, brand, nutrition_json, image_url, source)
        VALUES (:code, :name, :brand, :json, :image, 'openfoodfacts')
        ON DUPLICATE KEY UPDATE product_name=VALUES(product_name), brand=VALUES(brand),
            nutrition_json=VALUES(nutrition_json), image_url=VALUES(image_url), updated_at=NOW()
    """, {"code": code, "name": name, "brand": brand,
          "json": json.dumps(nutrition, ensure_ascii=False), "image": image})
    return {"data": {"barcode": code, "name": name, "brand": brand, "nutrition": nutrition,
                     "image": image, "source": "openfoodfacts"}, "cached": False}

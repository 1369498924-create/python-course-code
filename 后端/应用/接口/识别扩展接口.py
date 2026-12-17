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
    """识别历史：取最近 N 条（1~100）识别记录，把 nutrition_json 里的 dishes 数组解出来一起返回，前端历史列表和纠错入口都用它。"""
    data = rows("""
        SELECT id, predicted_name, corrected_name, confidence, nutrition_json, created_at
        FROM `识别历史` WHERE user_id=:uid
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
    """纠正识别结果：把用户填的正确菜名写进 corrected_name，人工修正的营养以 corrected 字段合进 nutrition_json 保留原始识别结果；saveFavorite 为真时顺带写入常用菜。"""
    # 方法：识别纠错：把用户改后的菜名与营养写回记录，同时沉淀成纠正样本供后续训练与常用菜。
    name = (body.name or "").strip()[:100]
    if not name:
        raise HTTPException(400, "请填写正确的菜名")
    row = one("SELECT * FROM `识别历史` WHERE id=:id AND user_id=:uid",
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
        UPDATE `识别历史` SET corrected_name=:name, nutrition_json=:json
        WHERE id=:id AND user_id=:uid
    """, {"name": name, "json": json.dumps({**payload, "corrected": nutrition}, ensure_ascii=False),
          "id": history_id, "uid": user_id})
    if body.saveFavorite:
        保存常用菜(user_id, name, nutrition, "recognition")
    return {"ok": True, "message": "已更正并记入常用菜"}


def 保存常用菜(user_id: int, name: str, nutrition: dict, source: str) -> None:
    """写 收藏菜品 表：以菜品名去重，重复时用新营养覆盖并刷新 last_used_at，拍照识别、纠错、手动添加三处共用这一个入口。"""
    execute("""
        INSERT INTO `收藏菜品`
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
    """我的常用菜列表：按最近使用时间倒序，记录页选菜时置顶展示。"""
    return {"data": rows("""
        SELECT id, dish_name, calories, protein, carbs, fat, fiber, sodium, price, source, use_count, last_used_at
        FROM `收藏菜品` WHERE user_id=:uid ORDER BY last_used_at DESC
    """, {"uid": user_id})}


@router.post("/favorites")
def add_favorite(body: 常用菜请求, user_id: int = Depends(current_user_id)):
    """手动把一道菜加进常用菜，菜名为空直接 400。"""
    name = (body.dishName or "").strip()[:100]
    if not name:
        raise HTTPException(400, "请填写菜名")
    保存常用菜(user_id, name, body.dict(), body.source or "manual")
    return {"ok": True, "message": "已加入常用菜"}


@router.delete("/favorites/{favorite_id}")
def delete_favorite(favorite_id: int, user_id: int = Depends(current_user_id)):
    """从常用菜里移除一条，带 user_id 条件防止删别人的。"""
    result = execute("DELETE FROM `收藏菜品` WHERE id=:id AND user_id=:uid",
                     {"id": favorite_id, "uid": user_id})
    if not result["rowcount"]:
        raise HTTPException(404, "常用菜不存在")
    return {"ok": True, "message": "已移除"}


def _归一化条码营养(p: dict) -> dict:
    """把 OpenFoodFacts 返回的 nutriments（按每 100 克）整理成本项目统一的 6 个营养键，缺失字段按 0 处理，脏数据不抛异常。"""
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
    """条形码查包装食品：先查 条码食品 本地缓存，命中直接返回；未命中回源 OpenFoodFacts，取到产品后写入缓存供下次秒回；国内商品覆盖有限，查不到时明确返回 404 让用户手动输入。"""
    # 方法：条码营养归一化：把包装食品营养成分表换算成每 100g 口径，再按实际克重折算。
    code = "".join(ch for ch in code if ch.isdigit())[:40]
    if len(code) < 8:
        raise HTTPException(400, "条形码格式不正确")
    cached = one("SELECT * FROM `条码食品` WHERE barcode=:code", {"code": code})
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
        INSERT INTO `条码食品` (barcode, product_name, brand, nutrition_json, image_url, source)
        VALUES (:code, :name, :brand, :json, :image, 'openfoodfacts')
        ON DUPLICATE KEY UPDATE product_name=VALUES(product_name), brand=VALUES(brand),
            nutrition_json=VALUES(nutrition_json), image_url=VALUES(image_url), updated_at=NOW()
    """, {"code": code, "name": name, "brand": brand,
          "json": json.dumps(nutrition, ensure_ascii=False), "image": image})
    return {"data": {"barcode": code, "name": name, "brand": brand, "nutrition": nutrition,
                     "image": image, "source": "openfoodfacts"}, "cached": False}

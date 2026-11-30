"""后台管理接口：管理员登录会话 + 审计 + 原有审核/清理能力"""
import hmac
import json
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from ..配置 import ADMIN_KEY, ADMIN_PASSWORD, ADMIN_SESSION_HOURS, DATA_DIR
from ..数据库连接.连接 import execute, one, rows, transaction
from ..安全 import create_admin_token, decode_admin_token

login_router = APIRouter(prefix="/api/admin", tags=["admin"])

_登录失败: dict[str, list[float]] = defaultdict(list)


def admin_auth(request: Request) -> dict:
    """管理端支持两种凭证：网页登录得到的 Bearer token，或脚本使用的强密钥。"""
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        return decode_admin_token(auth[7:].strip())
    key = request.headers.get("x-admin-key", "")
    if ADMIN_KEY and key and hmac.compare_digest(key, ADMIN_KEY):
        return {"role": "admin", "sub": "admin"}
    raise HTTPException(401, "请先登录管理端")


router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_auth)])


def 记录审计(action: str, target: str = "", detail: str = "") -> None:
    try:
        execute("""
            INSERT INTO admin_audit_logs (action, target, detail, operator)
            VALUES (:action, :target, :detail, 'admin')
        """, {"action": action[:48], "target": target[:120], "detail": detail[:500]})
    except Exception:
        pass


class AdminLoginBody(BaseModel):
    password: str = ""


@login_router.post("/login")
def admin_login(body: AdminLoginBody, request: Request):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "后端还没有配置管理密码")
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    _登录失败[ip] = [t for t in _登录失败[ip] if now - t < 900]
    if len(_登录失败[ip]) >= 5:
        raise HTTPException(429, "密码错误次数过多，请 15 分钟后再试")
    if not hmac.compare_digest(body.password or "", ADMIN_PASSWORD):
        _登录失败[ip].append(now)
        raise HTTPException(401, "管理密码错误")
    _登录失败[ip].clear()
    记录审计("login", "admin", "管理端登录")
    return {"token": create_admin_token(), "message": "登录成功", "expiresHours": ADMIN_SESSION_HOURS}


@login_router.get("/audit-logs")
def audit_logs(limit: int = 50, _: dict = Depends(admin_auth)):
    return {"data": rows("""
        SELECT id, action, target, detail, operator, created_at
        FROM admin_audit_logs ORDER BY id DESC LIMIT :limit
    """, {"limit": max(1, min(limit, 200))})}


class 举报处理请求(BaseModel):
    status: str = "resolved"


@router.get("/reports")
def list_reports(status: str = "pending"):
    return {"data": rows("""
        SELECT r.*, u.nickname AS reporter_name
        FROM community_reports r LEFT JOIN users u ON u.id = r.reporter_id
        WHERE (:status = '' OR r.status = :status)
        ORDER BY r.id DESC LIMIT 100
    """, {"status": status})}


@router.put("/reports/{report_id}")
def handle_report(report_id: int, body: 举报处理请求):
    status = body.status if body.status in ("pending", "resolved", "ignored") else "resolved"
    result = execute("""
        UPDATE community_reports SET status=:status, handled_at=NOW()
        WHERE id=:id
    """, {"id": report_id, "status": status})
    if not result["rowcount"]:
        raise HTTPException(404, "举报不存在")
    记录审计("handle-report", str(report_id), status)
    return {"ok": True, "message": "已处理"}


@router.get("/overview")
def overview():

    stat = {
        "users": one("SELECT COUNT(*) AS c FROM users")["c"],
        "meals": one("SELECT COUNT(*) AS c FROM meal_records")["c"],
        "items": one("SELECT COUNT(*) AS c FROM meal_items")["c"],
        "dishes": one("SELECT COUNT(*) AS c FROM dishes")["c"],
        "pendingSubmissions": one(
            "SELECT COUNT(*) AS c FROM dish_submissions WHERE status = 'pending'"
        )["c"],
    }
    users = rows("""
        SELECT u.id, u.username, u.nickname, u.created_at,
               (SELECT COUNT(*) FROM meal_records r WHERE r.user_id = u.id) AS mealCount,
               (SELECT MAX(r.meal_date) FROM meal_records r WHERE r.user_id = u.id) AS lastDate,
               (SELECT COALESCE(SUM(r.total_calories),0) FROM meal_records r WHERE r.user_id = u.id) AS totalCalories
        FROM users u ORDER BY u.id
    """)
    cats = rows("SELECT category, COUNT(*) AS c FROM dishes GROUP BY category ORDER BY c DESC")

    buckets = [("0-100", 0, 100), ("100-200", 100, 200), ("200-300", 200, 300),
               ("300-400", 300, 400), ("400-500", 400, 500), ("500+", 500, 99999)]
    calorie = [one("SELECT COUNT(*) AS c FROM dishes WHERE calories >= :a AND calories < :b",
                   {"a": b[1], "b": b[2]})["c"] for b in buckets]
    top = rows("""SELECT dish_name AS name, COUNT(*) AS count, SUM(calories) AS calories
                  FROM meal_items GROUP BY dish_name ORDER BY count DESC LIMIT 10""")

    return {
        "ok": True,
        "stat": stat,
        "users": [{**u, "createdAt": str(u["created_at"]), "lastDate": str(u["lastDate"])[:10] if u["lastDate"] else None}
                  for u in users],
        "categories": {"labels": [c["category"] for c in cats], "data": [c["c"] for c in cats]},
        "calorieDist": {"labels": [b[0] for b in buckets], "data": calorie},
        "topDishes": [{"name": t["name"], "count": t["count"], "calories": float(t["calories"] or 0)} for t in top],
    }


@router.post("/clear-meals")
def clear_meals():
    count = one("SELECT COUNT(*) AS c FROM meal_records")["c"]
    execute("DELETE FROM meal_items")
    execute("DELETE FROM meal_records")
    return {"ok": True, "message": f"已清空全部用餐记录（{count} 条）"}


@router.post("/clear-user-meals")
async def clear_user_meals_body(request: Request):
    """后台页面用 POST body {userId} 调用"""
    user_id = 0
    if request.query_params.get("userId"):
        user_id = int(request.query_params["userId"])
    else:
        try:
            payload = await request.json()
            user_id = int(payload.get("userId") or 0)
        except Exception:
            user_id = 0
    if not user_id:
        raise HTTPException(400, "缺少 userId")
    return _clear_user_meals(user_id)


@router.post("/clear-user-meals/{user_id}")
def clear_user_meals(user_id: int):
    return _clear_user_meals(user_id)


def _clear_user_meals(user_id: int) -> dict:
    with transaction() as conn:
        conn.execute(text("""
            DELETE mi FROM meal_items mi
            JOIN meal_records mr ON mi.meal_record_id = mr.id
            WHERE mr.user_id = :uid
        """), {"uid": user_id})
    result = execute("DELETE FROM meal_records WHERE user_id = :uid", {"uid": user_id})
    return {"ok": True, "message": f"已清空用户 {user_id} 的记录（{result['rowcount']} 条）"}


def _清空数据表(表名: str) -> None:
    """只清空当前数据库里真实存在的表，避免后台重置时因缺表报错"""
    exists = one(
        "SELECT COUNT(*) AS c FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_name = :t",
        {"t": 表名},
    )
    if exists and exists["c"]:
        execute(f"DELETE FROM {表名}")


@router.post("/clear-users")
def clear_users():
    count = one("SELECT COUNT(*) AS c FROM users")["c"]
    # 社区、私信、打卡、补偿、运动、评测、装修都跟账号绑定；只删 users 会留下孤儿数据
    for 表 in ("community_shares", "community_views", "community_comments",
               "community_likes", "community_follows", "community_posts",
               "community_rank_history", "private_messages", "checkin_records", "user_badges",
               "profile_views", "nutrition_plans", "assessment_records",
               "exercise_logs", "exercise_settings", "dish_submissions",
               "meal_items", "meal_records", "user_profiles", "users"):
        _清空数据表(表)
    return {"ok": True, "message": f"已清空 {count} 个账号及全部记录"}


@router.post("/reset")
def reset():
    count = one("SELECT COUNT(*) AS c FROM users")["c"]
    for 表 in ("community_shares", "community_views", "community_comments",
               "community_likes", "community_follows", "community_posts",
               "community_rank_history", "private_messages", "checkin_records", "user_badges",
               "profile_views", "nutrition_plans", "assessment_records",
               "exercise_logs", "exercise_settings", "dish_submissions",
               "meal_items", "meal_records", "user_profiles", "users"):
        _清空数据表(表)
    return {"ok": True, "message": f"已恢复初始状态（清空 {count} 个账号），请重新注册"}


@router.post("/reseed-dishes")
def reseed():
    """用 应用/数据/菜品完整数据.json 恢复菜品库（含维生素、钙铁钠、分类标签等全部字段）"""
    path = DATA_DIR / "菜品完整数据.json"
    if not path.exists():
        path = DATA_DIR / "菜品初始数据.json"
    with open(path, encoding="utf-8") as f:
        dishes = json.load(f)

    execute("DELETE FROM dishes")
    inserted = 0
    for d in dishes:
        execute("""INSERT INTO dishes
                   (name, category, canteen, calories, protein, carbs, fat, fiber, price,
                    tags, recommendation_score, vitamin_a, vitamin_c, calcium, iron,
                    sodium, kind, nutri_tags)
                   VALUES (:n, :cat, :c, :cal, :pro, :carb, :fat, :fib, :price, :tags,
                           :score, :va, :vc, :ca, :fe, :na, :kind, :ntags)""", {
            "n": d["name"], "cat": d["category"], "c": d.get("canteen", "一食堂"),
            "cal": int(float(d.get("calories", 0))), "pro": float(d.get("protein", 0)),
            "carb": float(d.get("carbs", 0)), "fat": float(d.get("fat", 0)),
            "fib": float(d.get("fiber", 0)), "price": float(d.get("price", 0)),
            "tags": json.dumps(d.get("tags", []), ensure_ascii=False),
            "score": float(d.get("recommendation_score", 80)),
            "va": float(d.get("vitamin_a", 0)), "vc": float(d.get("vitamin_c", 0)),
            "ca": float(d.get("calcium", 0)), "fe": float(d.get("iron", 0)),
            "na": float(d.get("sodium", 0)), "kind": d.get("kind") or "",
            "ntags": ",".join(d.get("nutri_tags", []) if isinstance(d.get("nutri_tags"), list)
                              else [str(d.get("nutri_tags") or "")]),
        })
        inserted += 1

    # 只插入基础字段会把过敏原/特殊人群标签、胆固醇和拼音清空；重导后补一遍，
    # 否则后台点一次“恢复菜品库”，菜单过滤和拼音搜索就会全部失效。
    try:
        from .菜品查询接口 import 初始化菜品数据
        初始化菜品数据()
        note = "，标签、微量营养素和拼音已补全"
    except Exception as exc:
        note = f"，但标签/营养素补全失败：{exc}"

    return {"ok": True, "message": f"菜品库已重新导入 {inserted} 道菜（含微量营养素）{note}"}


class 新增菜品请求(BaseModel):
    """后台新增单个菜品；只校验必填与数值范围，标签/拼音由菜品模块自动补"""
    name: str = ""
    category: str = "荤菜"
    canteen: str = "一食堂"
    calories: float = 0
    protein: float = 0
    carbs: float = 0
    fat: float = 0
    fiber: float = 0
    sodium: float = 0
    price: float = 0
    kind: str = ""
    tags: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    special_tags: list[str] = Field(default_factory=list)
    nutri_tags: list[str] = Field(default_factory=list)
    vitamin_a: float = 0
    vitamin_c: float = 0
    calcium: float = 0
    iron: float = 0
    image_url: str = ""
    cholesterol: float = 0
    potassium: float = 0
    magnesium: float = 0
    zinc: float = 0
    phosphorus: float = 0


允许分类 = {"荤菜", "素菜", "主食", "汤品", "小吃"}
允许种类 = {"肉蛋", "蔬果", "面食", "汤羹", "五谷", "零食", "粥类", "泥糊"}
分类默认种类 = {
    "荤菜": "肉蛋", "素菜": "蔬果", "主食": "面食",
    "汤品": "汤羹", "小吃": "零食",
}


@router.post("/dishes")
def add_dish(body: 新增菜品请求):
    """新增一道菜：入库后自动推断过敏原/特殊标签、估算微量营养素、生成拼音"""

    name = (body.name or "").strip()
    if not name:
        raise HTTPException(400, "菜名不能为空")
    if len(name) > 60:
        raise HTTPException(400, "菜名不能超过 60 个字")
    if body.category not in 允许分类:
        raise HTTPException(400, f"分类只能是：{'、'.join(sorted(允许分类))}")
    kind = (body.kind or "").strip() or 分类默认种类.get(body.category, "肉蛋")
    if kind not in 允许种类:
        raise HTTPException(400, f"种类只能是：{'、'.join(sorted(允许种类))}")

    for 字段, 值, 下限, 上限 in (
        ("热量", body.calories, 0, 2000),
        ("蛋白质", body.protein, 0, 500),
        ("碳水", body.carbs, 0, 500),
        ("脂肪", body.fat, 0, 500),
        ("膳食纤维", body.fiber, 0, 200),
        ("钠", body.sodium, 0, 5000),
        ("价格", body.price, 0, 500),
        ("维生素A", body.vitamin_a, 0, 5000),
        ("维生素C", body.vitamin_c, 0, 5000),
        ("钙", body.calcium, 0, 5000),
        ("铁", body.iron, 0, 500),
        ("胆固醇", body.cholesterol, 0, 5000),
        ("钾", body.potassium, 0, 10000),
        ("镁", body.magnesium, 0, 2000),
        ("锌", body.zinc, 0, 200),
        ("磷", body.phosphorus, 0, 5000),
    ):
        if 值 < 下限 or 值 > 上限:
            raise HTTPException(400, f"{字段}需要在 {下限} 到 {上限} 之间")

    image_url = (body.image_url or "").strip()
    if image_url and not (image_url.startswith("/static/community/") or image_url.startswith("http://") or image_url.startswith("https://")):
        raise HTTPException(400, "菜品图片地址不正确，请重新上传")
    if len(image_url) > 255:
        raise HTTPException(400, "菜品图片地址太长")

    if one("SELECT id FROM dishes WHERE name = :n ORDER BY id LIMIT 1", {"n": name}):
        raise HTTPException(400, f"菜品「{name}」已经存在，不要重复添加")

    from .菜品查询接口 import _拼音, _推断标签, _估计营养, to_item

    raw = {
        "name": name, "category": body.category, "kind": kind,
        "carbs": body.carbs, "fat": body.fat, "sodium": body.sodium,
        "fiber": body.fiber, "protein": body.protein,
    }
    推断过敏原, 推断特殊 = _推断标签(raw)
    估计 = _估计营养(raw)

    def 去重(items):
        return [x.strip() for x in items if x and x.strip()]

    allergens = list(dict.fromkeys(去重(body.allergens) + 推断过敏原))
    special = list(dict.fromkeys(去重(body.special_tags) + 推断特殊))
    tags = 去重(body.tags)
    nutri_tags = 去重(body.nutri_tags) or [t for t in tags if t in ("高蛋白", "低脂", "高纤维", "低糖", "低钠")]
    拼音, 首字母 = _拼音(name)

    execute("""
        INSERT INTO dishes
        (name, category, canteen, calories, protein, carbs, fat, fiber, price,
         tags, recommendation_score, vitamin_a, vitamin_c, calcium, iron, sodium,
         kind, nutri_tags, allergens, special_tags, cholesterol, potassium,
         magnesium, zinc, phosphorus, pinyin, pinyin_initials, image_url)
        VALUES
        (:name, :category, :canteen, :calories, :protein, :carbs, :fat, :fiber, :price,
         :tags, 80, :va, :vc, :ca, :fe, :sodium,
         :kind, :nutri_tags, :allergens, :special_tags, :cholesterol, :potassium,
         :magnesium, :zinc, :phosphorus, :pinyin, :pinyin_initials, :image_url)
    """, {
        "name": name, "category": body.category, "canteen": ((body.canteen or "").strip() or "一食堂")[:30],
        "calories": int(body.calories), "protein": body.protein, "carbs": body.carbs,
        "fat": body.fat, "fiber": body.fiber, "price": body.price,
        "tags": json.dumps(tags, ensure_ascii=False),
        "va": body.vitamin_a, "vc": body.vitamin_c, "ca": body.calcium, "fe": body.iron,
        "sodium": body.sodium, "kind": kind,
        "nutri_tags": ",".join(nutri_tags),
        "allergens": json.dumps(allergens, ensure_ascii=False),
        "special_tags": json.dumps(special, ensure_ascii=False),
        "cholesterol": body.cholesterol or 估计["cholesterol"],
        "potassium": body.potassium or 估计["potassium"],
        "magnesium": body.magnesium or 估计["magnesium"],
        "zinc": body.zinc or 估计["zinc"],
        "phosphorus": body.phosphorus or 估计["phosphorus"],
        "pinyin": 拼音, "pinyin_initials": 首字母, "image_url": image_url,
    })

    row = one("SELECT * FROM dishes WHERE name = :n ORDER BY id DESC LIMIT 1", {"n": name})
    return {"ok": True, "message": f"已新增菜品：{name}", "dish": to_item(row)}


@router.get("/dish-submissions")
def list_dish_submissions(status: str = "pending"):
    """后台查看用户提交的待审核菜品；status 可传 pending / approved / rejected / all"""
    from .菜品查询接口 import 确保提交表, to_submission
    确保提交表()
    status = status if status in {"pending", "approved", "rejected", "all"} else "pending"
    where = "" if status == "all" else "WHERE s.status = :status"
    items = rows(f"""
        SELECT s.*, u.username, u.nickname
        FROM dish_submissions s
        LEFT JOIN users u ON u.id = s.user_id
        {where}
        ORDER BY CASE s.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, s.id DESC
    """, {} if status == "all" else {"status": status})
    counts = {
        "pending": one("SELECT COUNT(*) AS c FROM dish_submissions WHERE status='pending'")["c"],
        "approved": one("SELECT COUNT(*) AS c FROM dish_submissions WHERE status='approved'")["c"],
        "rejected": one("SELECT COUNT(*) AS c FROM dish_submissions WHERE status='rejected'")["c"],
    }
    return {"data": [to_submission(item) for item in items], "counts": counts}


class 驳回菜品请求(BaseModel):
    reason: str = ""


class 审核通过请求(BaseModel):
    """管理员审核时可顺手修正用户填错的字段；不传就按原提交入库"""
    name: str | None = None
    category: str | None = None
    kind: str | None = None
    canteen: str | None = None
    calories: float | None = None
    protein: float | None = None
    carbs: float | None = None
    fat: float | None = None
    fiber: float | None = None
    sodium: float | None = None
    price: float | None = None
    image_url: str | None = None
    vitamin_a: float | None = None
    vitamin_c: float | None = None
    calcium: float | None = None
    iron: float | None = None
    cholesterol: float | None = None
    potassium: float | None = None
    magnesium: float | None = None
    zinc: float | None = None
    phosphorus: float | None = None
    tags: list[str] | None = None
    allergens: list[str] | None = None
    special_tags: list[str] | None = None


@router.post("/dish-submissions/{submission_id}/approve")
def approve_dish_submission(submission_id: int, overrides: 审核通过请求 | None = None):
    """审核通过：可带管理员修正后的字段入库，再标记这条提交已通过"""
    from .菜品查询接口 import 确保提交表, _提交标签
    确保提交表()
    item = one("SELECT * FROM dish_submissions WHERE id = :id", {"id": submission_id})
    if not item:
        raise HTTPException(404, "提交记录不存在")
    if item.get("status") != "pending":
        raise HTTPException(400, "这条提交已经处理过了")

    def 取(字段: str, 默认):
        value = getattr(overrides, 字段, None) if overrides else None
        return 默认 if value is None else value

    def 标签(字段: str):
        value = getattr(overrides, 字段, None) if overrides else None
        return value if value is not None else _提交标签(item.get(字段))

    try:
        菜品 = 新增菜品请求(
            name=取("name", item.get("name") or ""),
            category=取("category", item.get("category") or "荤菜"),
            canteen=取("canteen", item.get("canteen") or "一食堂"),
            calories=取("calories", float(item.get("calories") or 0)),
            protein=取("protein", float(item.get("protein") or 0)),
            carbs=取("carbs", float(item.get("carbs") or 0)),
            fat=取("fat", float(item.get("fat") or 0)),
            fiber=取("fiber", float(item.get("fiber") or 0)),
            sodium=取("sodium", float(item.get("sodium") or 0)),
            price=取("price", float(item.get("price") or 0)),
            kind=取("kind", item.get("kind") or ""),
            image_url=取("image_url", item.get("image_url") or ""),
            vitamin_a=取("vitamin_a", float(item.get("vitamin_a") or 0)),
            vitamin_c=取("vitamin_c", float(item.get("vitamin_c") or 0)),
            calcium=取("calcium", float(item.get("calcium") or 0)),
            iron=取("iron", float(item.get("iron") or 0)),
            cholesterol=取("cholesterol", float(item.get("cholesterol") or 0)),
            potassium=取("potassium", float(item.get("potassium") or 0)),
            magnesium=取("magnesium", float(item.get("magnesium") or 0)),
            zinc=取("zinc", float(item.get("zinc") or 0)),
            phosphorus=取("phosphorus", float(item.get("phosphorus") or 0)),
            tags=标签("tags"),
            allergens=标签("allergens"),
            special_tags=标签("special_tags"),
            nutri_tags=标签("tags"),
        )
        result = add_dish(菜品)
    except HTTPException as exc:
        raise HTTPException(400, f"审核通过失败：{exc.detail}")

    dish_id = (result.get("dish") or {}).get("id")
    execute("""
        UPDATE dish_submissions
        SET status='approved', approved_dish_id=:dish_id, reviewed_at=NOW(), reject_reason=''
        WHERE id=:id
    """, {"dish_id": dish_id, "id": submission_id})
    return {"ok": True, "message": f"已通过并入库：{菜品.name}", "dishId": dish_id}


@router.post("/dish-submissions/{submission_id}/reject")
def reject_dish_submission(submission_id: int, body: 驳回菜品请求):
    """审核驳回：保留提交记录和原因，不写菜品库"""
    from .菜品查询接口 import 确保提交表
    确保提交表()
    item = one("SELECT * FROM dish_submissions WHERE id = :id", {"id": submission_id})
    if not item:
        raise HTTPException(404, "提交记录不存在")
    if item.get("status") != "pending":
        raise HTTPException(400, "这条提交已经处理过了")
    reason = (body.reason or "").strip()[:300] or "信息不完整，请补充菜名、价格或营养信息后重新提交"
    execute("""
        UPDATE dish_submissions
        SET status='rejected', reject_reason=:reason, reviewed_at=NOW()
        WHERE id=:id
    """, {"reason": reason, "id": submission_id})
    return {"ok": True, "message": f"已驳回：{item.get('name')}", "reason": reason}


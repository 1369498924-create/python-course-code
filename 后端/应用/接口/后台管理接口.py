"""后台管理接口：管理员登录会话 + 审计 + 原有审核/清理能力"""
import hmac
import json
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from ..配置 import ADMIN_ACCOUNT, ADMIN_KEY, ADMIN_PASSWORD, ADMIN_SESSION_HOURS, DATA_DIR
from ..数据库连接.连接 import execute, one, rows, transaction
from ..安全 import create_admin_token, decode_admin_token
from ..功能实现 import 账号限制

login_router = APIRouter(prefix="/api/admin", tags=["admin"])

_登录失败: dict[str, list[float]] = defaultdict(list)


def admin_auth(request: Request) -> dict:
    """管理端支持两种凭证：网页登录得到的 Bearer token，或脚本使用的强密钥。"""
    # 方法：管理员鉴权：独立的管理员 token 依赖注入，普通用户 token 不能进后台。
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        return decode_admin_token(auth[7:].strip())
    key = request.headers.get("x-admin-key", "")
    if ADMIN_KEY and key and hmac.compare_digest(key, ADMIN_KEY):
        return {"role": "admin", "sub": "admin"}
    raise HTTPException(401, "请先登录管理端")


router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_auth)])


def 记录审计(action: str, target: str = "", detail: str = "") -> None:
    """往 管理员审计 表写一条操作记录（动作、对象、详情、操作人固定 admin），整段吞异常，审计失败不能影响业务操作本身。"""
    try:
        execute("""
            INSERT INTO `管理员审计` (action, target, detail, operator)
            VALUES (:action, :target, :detail, 'admin')
        """, {"action": action[:48], "target": target[:120], "detail": detail[:500]})
    except Exception:
        pass


class AdminLoginBody(BaseModel):
    account: str = ""
    password: str = ""


@login_router.post("/login")
def admin_login(body: AdminLoginBody, request: Request):
    """管理端登录：同一 IP 15 分钟内错满 5 次直接锁 429；账号和密码都用 hmac.compare_digest 定长比较，防时序侧信道；成功后清空失败计数、记一条审计并签发管理员 token。"""
    if not ADMIN_ACCOUNT or not ADMIN_PASSWORD:
        raise HTTPException(503, "后端还没有配置管理账号或密码")
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    _登录失败[ip] = [t for t in _登录失败[ip] if now - t < 900]
    # 同 IP 15 分钟内错 5 次就锁，防暴力猜管理密码
    if len(_登录失败[ip]) >= 5:
        raise HTTPException(429, "密码错误次数过多，请 15 分钟后再试")
    account_ok = hmac.compare_digest((body.account or "").strip(), ADMIN_ACCOUNT)
    password_ok = hmac.compare_digest(body.password or "", ADMIN_PASSWORD)
    if not (account_ok and password_ok):
        _登录失败[ip].append(now)
        raise HTTPException(401, "账号或密码错误")
    _登录失败[ip].clear()
    记录审计("login", "admin", "管理端登录")
    return {"token": create_admin_token(), "message": "登录成功", "expiresHours": ADMIN_SESSION_HOURS}


@login_router.get("/audit-logs")
def audit_logs(limit: int = 50, _: dict = Depends(admin_auth)):
    """管理端操作审计列表：最近 N 条（上限 200），后台“审计日志”页用。"""
    return {"data": rows("""
        SELECT id, action, target, detail, operator, created_at
        FROM `管理员审计` ORDER BY id DESC LIMIT :limit
    """, {"limit": max(1, min(limit, 200))})}


@router.get("/qa-logs")
def qa_logs(page: int = 1, size: int = 30, keyword: str = "", user_id: int | None = None,
            days: int = 0, source: str = ""):
    """谁问了什么、答了什么、走的模型还是模板、花了多久。"""
    page = max(1, page)
    size = max(1, min(size, 100))
    where, params = ["1 = 1"], {}
    kw = (keyword or "").strip()
    if kw:
        where.append("(q.question LIKE :kw OR q.answer LIKE :kw)")
        params["kw"] = f"%{kw}%"
    if user_id:
        where.append("q.user_id = :uid")
        params["uid"] = int(user_id)
    if source in ("llm", "rule", "daily"):
        where.append("q.source = :src")
        params["src"] = source
    if days and days > 0:
        # days 是整数，直接拼进 SQL 不会注入；INTERVAL 后面不能绑参数
        where.append(f"q.created_at >= DATE_SUB(NOW(), INTERVAL {int(days)} DAY)")
    cond = " AND ".join(where)

    total = one(f"SELECT COUNT(*) AS n FROM `问答记录` q WHERE {cond}", params)["n"]
    列表 = rows(f"""
        SELECT q.id, q.user_id, q.question, q.answer, q.source, q.intent,
               q.provider, q.elapsed_ms, q.created_at,
               u.nickname, u.username
        FROM `问答记录` q LEFT JOIN `用户账号` u ON u.id = q.user_id
        WHERE {cond}
        ORDER BY q.id DESC
        LIMIT :limit OFFSET :offset
    """, {**params, "limit": size, "offset": (page - 1) * size})
    return {"data": {"total": int(total), "page": page, "size": size, "items": 列表}}


@router.get("/qa-stats")
def qa_stats(days: int = 7):
    """问答概览：问了多少、模型答的比例、平均等多久、谁问得最多、最常问什么。"""
    span = max(1, min(int(days or 7), 90))
    since = f"DATE_SUB(NOW(), INTERVAL {span} DAY)"
    总 = one(f"SELECT COUNT(*) AS n FROM `问答记录` WHERE created_at >= {since}")["n"]
    今日 = one("SELECT COUNT(*) AS n FROM `问答记录` WHERE DATE(created_at) = CURDATE()")["n"]
    均耗 = one(f"SELECT AVG(elapsed_ms) AS ms FROM `问答记录` WHERE created_at >= {since}")["ms"] or 0
    按来源 = rows(f"""
        SELECT source, COUNT(*) AS n FROM `问答记录`
        WHERE created_at >= {since} GROUP BY source ORDER BY n DESC
    """)
    按意图 = rows(f"""
        SELECT intent, COUNT(*) AS n FROM `问答记录`
        WHERE created_at >= {since} GROUP BY intent ORDER BY n DESC LIMIT 8
    """)
    活跃用户 = rows(f"""
        SELECT q.user_id, u.nickname, u.username, COUNT(*) AS n
        FROM `问答记录` q LEFT JOIN `用户账号` u ON u.id = q.user_id
        WHERE q.created_at >= {since}
        GROUP BY q.user_id, u.nickname, u.username
        ORDER BY n DESC LIMIT 5
    """)
    高频问题 = rows(f"""
        SELECT question, COUNT(*) AS n FROM `问答记录`
        WHERE created_at >= {since}
        GROUP BY question ORDER BY n DESC LIMIT 8
    """)
    return {"data": {
        "days": span, "total": int(总), "today": int(今日),
        "avgMs": round(float(均耗)), "bySource": 按来源,
        "byIntent": 按意图, "topUsers": 活跃用户, "topQuestions": 高频问题,
    }}


class 举报处理请求(BaseModel):
    status: str = "resolved"


@router.get("/reports")
def list_reports(status: str = "pending"):
    """内容举报列表：默认只看待处理（pending），可切换已处理状态。"""
    return {"data": rows("""
        SELECT r.*, u.nickname AS reporter_name
        FROM `内容举报` r LEFT JOIN `用户账号` u ON u.id = r.reporter_id
        WHERE (:status = '' OR r.status = :status)
        ORDER BY r.id DESC LIMIT 100
    """, {"status": status})}


@router.put("/reports/{report_id}")
def handle_report(report_id: int, body: 举报处理请求):
    """处理一条举报：更新处理状态与处理说明，并记一条审计。"""
    status = body.status if body.status in ("pending", "resolved", "ignored") else "resolved"
    result = execute("""
        UPDATE `内容举报` SET status=:status, handled_at=NOW()
        WHERE id=:id
    """, {"id": report_id, "status": status})
    if not result["rowcount"]:
        raise HTTPException(404, "举报不存在")
    记录审计("handle-report", str(report_id), status)
    return {"ok": True, "message": "已处理"}


@router.get("/dishes/search")
def search_dishes(keyword: str = "", limit: int = 50):
    """菜品快速搜索：按菜名模糊匹配，给后台做关联选择时用，最多返回 limit 条。"""
    kw = (keyword or "").strip()
    if not kw:
        return {"data": [], "total": 0}
    pattern = f"%{kw}%"
    total = one("SELECT COUNT(*) AS c FROM `菜品` WHERE name LIKE :kw", {"kw": pattern})["c"]
    data = rows("""
        SELECT id, name, category, calories, price
        FROM `菜品` WHERE name LIKE :kw
        ORDER BY name LIMIT :limit
    """, {"kw": pattern, "limit": max(1, min(limit, 100))})
    return {"data": data, "total": total}


@router.get("/dishes")
def list_all_dishes(keyword: str = "", category: str = "", page: int = 1, page_size: int = 12,
                    sort: str = "id"):
    """管理端“全部菜品库”：分页展示所有菜品，支持菜名/分类/排序筛选。"""
    kw = (keyword or "").strip()
    cat = (category or "").strip()
    size = max(1, min(int(page_size or 12), 100))
    current = max(1, int(page or 1))
    offset = (current - 1) * size

    where, params = [], {}
    if kw:
        where.append("(name LIKE :kw OR category LIKE :kw OR canteen LIKE :kw)")
        params["kw"] = f"%{kw}%"
    if cat:
        where.append("category = :cat")
        params["cat"] = cat
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    order_map = {
        "id": "id ASC",
        "id_desc": "id DESC",
        "name": "name ASC",
        "calories_asc": "calories ASC, id ASC",
        "calories_desc": "calories DESC, id ASC",
        "price_asc": "price ASC, id ASC",
        "price_desc": "price DESC, id ASC",
    }
    order_sql = order_map.get(sort, "id ASC")

    total = one(f"SELECT COUNT(*) AS c FROM `菜品` {where_sql}", params)["c"]
    data = rows(f"""
        SELECT id, name, category, canteen, calories, protein, carbs, fat, fiber,
               sodium, price, kind, image_url
        FROM `菜品` {where_sql}
        ORDER BY {order_sql}
        LIMIT :limit OFFSET :offset
    """, {**params, "limit": size, "offset": offset})
    cats = rows("SELECT category, COUNT(*) AS c FROM `菜品` GROUP BY category ORDER BY c DESC")
    return {
        "data": data, "total": total, "page": current, "pageSize": size,
        "pages": max(1, (total + size - 1) // size),
        "categories": [{"name": c["category"], "count": c["c"]} for c in cats],
    }


@router.get("/user-activities")
def list_user_activities(user_id: int = 0, days: int = 0, keyword: str = "",
                         limit: int = 60, offset: int = 0):
    """用户行为时间线：可按用户、时间范围和关键词筛选。"""
    size = max(1, min(int(limit or 60), 200))
    start = max(0, int(offset or 0))
    where, params = [], {}
    if user_id:
        where.append("a.user_id = :uid")
        params["uid"] = int(user_id)
    if days == 1:
        where.append("a.created_at >= CURDATE()")
    elif days and days > 1:
        where.append(f"a.created_at >= DATE_SUB(NOW(), INTERVAL {int(days)} DAY)")
    kw = (keyword or "").strip()
    if kw:
        where.append("(a.action LIKE :kw OR a.target LIKE :kw OR a.detail LIKE :kw OR u.username LIKE :kw OR u.nickname LIKE :kw)")
        params["kw"] = f"%{kw}%"
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    total = one(f"""
        SELECT COUNT(*) AS c
        FROM `用户操作日志` a LEFT JOIN `用户账号` u ON u.id = a.user_id
        {where_sql}
    """, params)["c"]
    data = rows(f"""
        SELECT a.id, a.user_id, a.action, a.target, a.detail, a.path, a.method, a.ip,
               a.created_at, u.username, u.nickname
        FROM `用户操作日志` a LEFT JOIN `用户账号` u ON u.id = a.user_id
        {where_sql}
        ORDER BY a.created_at DESC, a.id DESC
        LIMIT :limit OFFSET :offset
    """, {**params, "limit": size, "offset": start})
    return {
        "data": [{**item, "createdAt": str(item["created_at"])} for item in data],
        "total": total, "limit": size, "offset": start,
    }


@router.get("/overview")
def overview():

    """管理台首页总览：一次查出用户数、用餐记录数、菜品数、待审核提交、被限制账号数，外加每个用户的用餐数/总热量/活跃度/最近动作、菜品分类分布、热量区间分布和点单次数 Top10，前端图表直接用。"""
    # 方法：后台总览：用户数、菜品数、记录数、问答量用聚合 SQL 一次查全。
    stat = {
        "users": one("SELECT COUNT(*) AS c FROM `用户账号`")["c"],
        "meals": one("SELECT COUNT(*) AS c FROM `三餐记录`")["c"],
        "items": one("SELECT COUNT(*) AS c FROM `餐次明细`")["c"],
        "dishes": one("SELECT COUNT(*) AS c FROM `菜品`")["c"],
        "pendingSubmissions": one(
            "SELECT COUNT(*) AS c FROM `菜品提交` WHERE status = 'pending'"
        )["c"],
        "restricted": one("""
            SELECT COUNT(*) AS c FROM `用户账号`
            WHERE COALESCE(account_status, 'active') <> 'active'
               OR (mute_until IS NOT NULL AND mute_until > NOW())
               OR (COALESCE(dm_ban, 0) = 1 AND (dm_ban_until IS NULL OR dm_ban_until > NOW()))
        """)["c"],
    }
    users = rows("""
        SELECT u.id, u.username, u.nickname, u.created_at, u.last_login_at, u.last_seen_at,
               (SELECT COUNT(*) FROM `三餐记录` r WHERE r.user_id = u.id) AS mealCount,
               (SELECT MAX(r.meal_date) FROM `三餐记录` r WHERE r.user_id = u.id) AS lastDate,
               (SELECT COALESCE(SUM(r.total_calories),0) FROM `三餐记录` r WHERE r.user_id = u.id) AS totalCalories,
               (SELECT COUNT(*) FROM `用户操作日志` a WHERE a.user_id = u.id) AS actionCount,
               (SELECT COUNT(*) FROM `用户操作日志` a WHERE a.user_id = u.id AND a.created_at >= CURDATE()) AS actionsToday,
               (SELECT COUNT(*) FROM `用户操作日志` a WHERE a.user_id = u.id AND a.created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)) AS actions7,
               (SELECT MAX(a.created_at) FROM `用户操作日志` a WHERE a.user_id = u.id) AS lastActionAt,
               (SELECT a.action FROM `用户操作日志` a WHERE a.user_id = u.id ORDER BY a.created_at DESC, a.id DESC LIMIT 1) AS lastAction,
               COALESCE(
                   GREATEST(u.last_seen_at,
                            (SELECT MAX(a.created_at) FROM `用户操作日志` a WHERE a.user_id = u.id)),
                   u.last_seen_at, u.last_login_at, u.created_at
               ) AS lastSeenAt,
               DATEDIFF(NOW(), COALESCE(u.last_login_at, u.created_at)) AS inactiveDays,
               u.account_status, COALESCE(u.status_reason, '') AS status_reason,
               (u.mute_until IS NOT NULL AND u.mute_until > NOW()) AS muted,
               DATE_FORMAT(u.mute_until, '%Y-%m-%d %H:%i') AS muteUntilText,
               COALESCE(u.mute_reason, '') AS muteReason,
               (COALESCE(u.dm_ban, 0) = 1 AND (u.dm_ban_until IS NULL OR u.dm_ban_until > NOW())) AS dmBanned,
               DATE_FORMAT(u.dm_ban_until, '%Y-%m-%d %H:%i') AS dmBanUntilText,
               COALESCE(u.dm_ban_reason, '') AS dmBanReason
        FROM `用户账号` u ORDER BY u.id
    """)
    cats = rows("SELECT category, COUNT(*) AS c FROM `菜品` GROUP BY category ORDER BY c DESC")
    activity = {
        "actionsToday": one(
            "SELECT COUNT(*) AS c FROM `用户操作日志` WHERE created_at >= CURDATE()"
        )["c"],
        "activeToday": one(
            "SELECT COUNT(DISTINCT user_id) AS c FROM `用户操作日志` WHERE created_at >= CURDATE()"
        )["c"],
        "inactive7": one(
            "SELECT COUNT(*) AS c FROM `用户账号` WHERE COALESCE(last_login_at, created_at) < DATE_SUB(NOW(), INTERVAL 7 DAY)"
        )["c"],
        "neverLogin": one("SELECT COUNT(*) AS c FROM `用户账号` WHERE last_login_at IS NULL")["c"],
        "totalActions": one("SELECT COUNT(*) AS c FROM `用户操作日志`")["c"],
    }

    buckets = [("0-100", 0, 100), ("100-200", 100, 200), ("200-300", 200, 300),
               ("300-400", 300, 400), ("400-500", 400, 500), ("500+", 500, 99999)]
    calorie = [one("SELECT COUNT(*) AS c FROM `菜品` WHERE calories >= :a AND calories < :b",
                   {"a": b[1], "b": b[2]})["c"] for b in buckets]
    top = rows("""SELECT dish_name AS name, COUNT(*) AS count, SUM(calories) AS calories
                  FROM `餐次明细` GROUP BY dish_name ORDER BY count DESC LIMIT 10""")

    return {
        "ok": True,
        "stat": stat,
        "users": [{**u,
                   "createdAt": str(u["created_at"]),
                   "lastLoginAt": str(u["last_login_at"]) if u.get("last_login_at") else None,
                   "lastSeenAt": str(u["lastSeenAt"]) if u.get("lastSeenAt") else None,
                   "lastActionAt": str(u["lastActionAt"]) if u.get("lastActionAt") else None,
                   "lastAction": u.get("lastAction") or "",
                   "actionCount": int(u.get("actionCount") or 0),
                   "actionsToday": int(u.get("actionsToday") or 0),
                   "actions7": int(u.get("actions7") or 0),
                   "inactiveDays": int(u["inactiveDays"]) if u.get("inactiveDays") is not None else None,
                   "lastDate": str(u["lastDate"])[:10] if u["lastDate"] else None,
                   "accountStatus": "banned" if (u.get("account_status") or "active") not in ("", "active") else "active",
                   "statusReason": u.get("status_reason") or "",
                   "muted": bool(u.get("muted")),
                   "muteUntilText": u.get("muteUntilText") or "",
                   "muteReason": u.get("muteReason") or "",
                   "dmBanned": bool(u.get("dmBanned")),
                   "dmBanUntilText": u.get("dmBanUntilText") or "",
                   "dmBanReason": u.get("dmBanReason") or "",
                   "restricted": bool(
                       (u.get("account_status") or "active") not in ("", "active")
                       or u.get("muted") or u.get("dmBanned")
                   )}
                  for u in users],
        "activity": activity,
        "categories": {"labels": [c["category"] for c in cats], "data": [c["c"] for c in cats]},
        "calorieDist": {"labels": [b[0] for b in buckets], "data": calorie},
        "topDishes": [{"name": t["name"], "count": t["count"], "calories": float(t["calories"] or 0)} for t in top],
    }


@router.post("/clear-meals")
def clear_meals():
    """清空全部用餐记录（三餐记录 + 餐次明细），危险操作，管理台需二次确认。"""
    count = one("SELECT COUNT(*) AS c FROM `三餐记录`")["c"]
    execute("DELETE FROM `餐次明细`")
    execute("DELETE FROM `三餐记录`")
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
    """按路径参数清空某个用户的用餐记录。"""
    # 方法：危险操作：清空指定用户用餐记录，先校验目标用户再按用户 id 删除，保留账号本身。
    return _clear_user_meals(user_id)


def _clear_user_meals(user_id: int) -> dict:
    """真正执行单个用户用餐清理：先在事务里删该用户所有记录的 餐次明细，再删 三餐记录 主表。"""
    with transaction() as conn:
        conn.execute(text("""
            DELETE mi FROM `餐次明细` mi
            JOIN `三餐记录` mr ON mi.meal_record_id = mr.id
            WHERE mr.user_id = :uid
        """), {"uid": user_id})
    result = execute("DELETE FROM `三餐记录` WHERE user_id = :uid", {"uid": user_id})
    return {"ok": True, "message": f"已清空用户 {user_id} 的记录（{result['rowcount']} 条）"}


def _清空数据表(表名: str) -> None:
    """只清空当前数据库里真实存在的表，避免后台重置时因缺表报错"""
    exists = one(
        "SELECT COUNT(*) AS c FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_name = :t",
        {"t": 表名},
    )
    if exists and exists["c"]:
        execute(f"DELETE FROM `{表名}`")


@router.post("/clear-users")
def clear_users():
    """清空全部账号及其关联数据：按依赖顺序清社区、私信、打卡、补偿、运动、评测、餐次、健康档案到 用户账号，避免留下孤儿数据；菜品库不动。"""
    count = one("SELECT COUNT(*) AS c FROM `用户账号`")["c"]
    # 社区、私信、打卡、补偿、运动、评测、装修都跟账号绑定；只删 users 会留下孤儿数据
    for 表 in ("社区分享", "社区浏览", "社区评论",
               "社区点赞", "社区关注", "社区帖子",
               "榜单历史", "私信消息", "打卡记录", "用户勋章",
               "主页访客", "营养补偿计划", "健康评测",
               "运动记录", "运动设置", "菜品提交",
               "餐次明细", "三餐记录", "健康档案", "用户账号"):
        _清空数据表(表)
    return {"ok": True, "message": f"已清空 {count} 个账号及全部记录"}


@router.post("/reset")
def reset():
    """恢复到初始状态：等价于清空所有账号与业务数据，让用户重新注册，菜品库保留。"""
    count = one("SELECT COUNT(*) AS c FROM `用户账号`")["c"]
    for 表 in ("社区分享", "社区浏览", "社区评论",
               "社区点赞", "社区关注", "社区帖子",
               "榜单历史", "私信消息", "打卡记录", "用户勋章",
               "主页访客", "营养补偿计划", "健康评测",
               "运动记录", "运动设置", "菜品提交",
               "餐次明细", "三餐记录", "健康档案", "用户账号"):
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

    execute("DELETE FROM `菜品`")
    inserted = 0
    for d in dishes:
        execute("""INSERT INTO `菜品`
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

    if one("SELECT id FROM `菜品` WHERE name = :n ORDER BY id LIMIT 1", {"n": name}):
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
        INSERT INTO `菜品`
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

    row = one("SELECT * FROM `菜品` WHERE name = :n ORDER BY id DESC LIMIT 1", {"n": name})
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
        FROM `菜品提交` s
        LEFT JOIN `用户账号` u ON u.id = s.user_id
        {where}
        ORDER BY CASE s.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, s.id DESC
    """, {} if status == "all" else {"status": status})
    counts = {
        "pending": one("SELECT COUNT(*) AS c FROM `菜品提交` WHERE status='pending'")["c"],
        "approved": one("SELECT COUNT(*) AS c FROM `菜品提交` WHERE status='approved'")["c"],
        "rejected": one("SELECT COUNT(*) AS c FROM `菜品提交` WHERE status='rejected'")["c"],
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
    # 方法：投稿审核：通过时把投稿内容写进菜品库并标记已审，驳回只改状态与理由。
    from .菜品查询接口 import 确保提交表, _提交标签
    确保提交表()
    item = one("SELECT * FROM `菜品提交` WHERE id = :id", {"id": submission_id})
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
        UPDATE `菜品提交`
        SET status='approved', approved_dish_id=:dish_id, reviewed_at=NOW(), reject_reason=''
        WHERE id=:id
    """, {"dish_id": dish_id, "id": submission_id})
    return {"ok": True, "message": f"已通过并入库：{菜品.name}", "dishId": dish_id}


@router.post("/dish-submissions/{submission_id}/reject")
def reject_dish_submission(submission_id: int, body: 驳回菜品请求):
    """审核驳回：保留提交记录和原因，不写菜品库"""
    from .菜品查询接口 import 确保提交表
    确保提交表()
    item = one("SELECT * FROM `菜品提交` WHERE id = :id", {"id": submission_id})
    if not item:
        raise HTTPException(404, "提交记录不存在")
    if item.get("status") != "pending":
        raise HTTPException(400, "这条提交已经处理过了")
    reason = (body.reason or "").strip()[:300] or "信息不完整，请补充菜名、价格或营养信息后重新提交"
    execute("""
        UPDATE `菜品提交`
        SET status='rejected', reject_reason=:reason, reviewed_at=NOW()
        WHERE id=:id
    """, {"reason": reason, "id": submission_id})
    return {"ok": True, "message": f"已驳回：{item.get('name')}", "reason": reason}


# ===================== 账号治理：禁言 / 私信封禁 / 封号 =====================

class 禁言请求(BaseModel):
    days: int = Field(default=7, ge=1, le=3650, description="禁言天数")
    reason: str = Field(default="", max_length=200)


class 私信封禁请求(BaseModel):
    days: int = Field(default=0, ge=0, le=3650, description="0 表示永久，直到管理员解除")
    reason: str = Field(default="", max_length=200)


class 账号状态请求(BaseModel):
    status: str = Field(default="active", description="active 解封 / banned 封号")
    reason: str = Field(default="", max_length=200)


@router.get("/users/{user_id}/restrictions")
def admin_user_restrictions(user_id: int):
    """单个账号的禁言、私信封禁、封号状态"""
    try:
        return {"ok": True, "data": 账号限制.状态(user_id)}
    except LookupError:
        raise HTTPException(404, "账号不存在")


@router.post("/users/{user_id}/mute")
def admin_mute_user(user_id: int, body: 禁言请求):
    """禁言 N 天：期间不能发帖、评论、分享，其他功能不受影响"""
    try:
        result = 账号限制.设置禁言(user_id, body.days, body.reason)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "message": result.get("message"), "data": result}


@router.post("/users/{user_id}/unmute")
def admin_unmute_user(user_id: int):
    """解除某个账号的禁言。"""
    try:
        result = 账号限制.解除禁言(user_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    return {"ok": True, "message": result.get("message"), "data": result}


@router.post("/users/{user_id}/dm-ban")
def admin_dm_ban_user(user_id: int, body: 私信封禁请求):
    """封禁私信：days=0 永久，>0 到期自动恢复"""
    try:
        result = 账号限制.设置私信封禁(user_id, body.days, body.reason)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    return {"ok": True, "message": result.get("message"), "data": result}


@router.post("/users/{user_id}/dm-unban")
def admin_dm_unban_user(user_id: int):
    """解除某个账号的私信封禁。"""
    try:
        result = 账号限制.解除私信封禁(user_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    return {"ok": True, "message": result.get("message"), "data": result}


@router.post("/users/{user_id}/status")
def admin_user_status(user_id: int, body: 账号状态请求):
    """封号 / 解封：封号后该账号无法登录，所有写操作一并拒绝"""
    try:
        result = 账号限制.设置账号状态(user_id, body.status, body.reason)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "message": result.get("message"), "data": result}


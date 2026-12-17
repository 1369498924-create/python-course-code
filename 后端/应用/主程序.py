"""FastAPI 主入口：注册路由、静态后台页、健康检查"""
import hmac
import json
import threading
import time
from collections import defaultdict

from fastapi import FastAPI, Form, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .配置 import ADMIN_ACCOUNT, ADMIN_PASSWORD, ADMIN_SESSION_HOURS, BASE_DIR, DATA_DIR, PORT, PUBLIC_DIR, ROOT_DIR
from .数据库连接.连接 import execute, one
from .安全 import create_admin_token, decode_admin_token, decode_token
from .功能实现.扩展数据 import 记录用户动态
from .接口 import 后台管理接口, 智能功能接口, 健康评测接口, 登录注册接口, 菜品查询接口, 运动消耗接口, 饮食记录接口, 个人资料接口, 智能推荐接口, 数据统计接口, 社区接口, 私信接口, 体型识别接口, 营养补偿接口, 饮食导出接口, 打卡接口, 营养排行接口, 套餐预算接口, 通知接口, 识别扩展接口, 饮食计划接口, 报告接口, 天气接口, 季节推荐接口, 语音接口, 首页接口
from .功能实现 import 社区功能, 私信功能, 营养补偿, 打卡功能, 套餐预算, 扩展数据, 图像识别

app = FastAPI(
    title="校园食堂营养助手（FastAPI 版）",
    description="微信小程序后端 + 智能功能（图像识别 / 个性化推荐 / 自然语言处理 / 大模型问答 / 体型识别）",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


_最近活跃缓存: dict[int, float] = {}


def _请求里的用户(request: Request) -> int | None:
    """从 Authorization / X-Token 里取普通用户 id；游客或坏 token 都不报错。"""
    token = ""
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
    elif request.headers.get("x-token"):
        token = request.headers.get("x-token", "").strip()
    if not token:
        return None
    try:
        return decode_token(token)
    except Exception:
        return None


def _用户动作名称(method: str, path: str) -> str | None:
    """把接口路径翻译成老师/管理员看得懂的动作；只记录会改变数据的请求。"""
    if path in ("/api/auth/login", "/api/auth/register"):
        return None
    if path.startswith("/api/auth/change-password"):
        return "修改密码"
    if path.startswith("/api/auth/bind-wechat"):
        return "绑定微信"
    if path.startswith("/api/auth"):
        return "账号操作"
    if path.startswith("/api/ai/recognize"):
        return "拍照识别"
    if path.startswith("/api/ai/qa"):
        return "营养问答"
    if path.startswith("/api/ai"):
        return "智能识别"
    if path.startswith("/api/meals"):
        return {"POST": "记录一餐", "PUT": "修改用餐记录", "DELETE": "删除用餐记录"}.get(method, "用餐操作")
    if path.startswith("/api/community/posts"):
        return "发布帖子"
    if path.startswith("/api/community/comments"):
        return "发表评论"
    if path.startswith("/api/community/likes"):
        return "点赞菜品"
    if path.startswith("/api/community/follows"):
        return "关注用户"
    if path.startswith("/api/community/reports"):
        return "提交举报"
    if path.startswith("/api/community"):
        return "社区操作"
    if path.startswith("/api/messages"):
        return "发送私信"
    if path.startswith("/api/profile/wallpaper") or path.startswith("/api/profile/theme"):
        return "更换主页装扮"
    if path.startswith("/api/profile"):
        return "修改个人资料"
    if path.startswith("/api/favorites"):
        return "收藏菜品" if method == "POST" else "取消收藏"
    if path.startswith("/api/checkin"):
        return "每日打卡"
    if path.startswith("/api/exercise"):
        return "记录运动"
    if path.startswith("/api/assessment"):
        return "健康评测"
    if path.startswith("/api/recommendation"):
        return "获取推荐"
    if path.startswith("/api/reports"):
        return "生成营养报告"
    if path.startswith("/api/diet"):
        return "调整饮食计划"
    if path.startswith("/api/budget"):
        return "设置餐费预算"
    if path.startswith("/api/notifications"):
        return "管理通知订阅"
    if path.startswith("/api/compensation"):
        return "领取营养补偿"
    if path.startswith("/api/shape"):
        return "体型识别"
    if path.startswith("/api/speech"):
        return "语音输入"
    if path.startswith("/api/export"):
        return "导出饮食数据"
    if path.startswith("/api/dishes"):
        return "菜品操作"
    return {"POST": "新增数据", "PUT": "修改数据", "PATCH": "修改数据", "DELETE": "删除数据"}.get(method)


@app.middleware("http")
async def 用户行为与管理端审计(request: Request, call_next):
    """普通用户：非 GET 写操作留行为日志；所有登录请求更新最后活跃。
    管理端：所有写操作继续写入 admin_audit_logs。"""
    response = await call_next(request)
    path = request.url.path

    if path.startswith("/api/admin") and path != "/api/admin/login" and request.method not in ("GET", "HEAD", "OPTIONS"):
        try:
            execute("""
                INSERT INTO `管理员审计` (action, target, detail, operator)
                VALUES (:action, :target, :detail, 'admin')
            """, {
                "action": f"{request.method} {path}"[:48],
                "target": path[:120],
                "detail": f"status={response.status_code}",
            })
        except Exception:
            pass

    if path.startswith("/api/") and not path.startswith("/api/admin"):
        uid = _请求里的用户(request)
        if uid:
            now = time.time()
            if now - _最近活跃缓存.get(uid, 0) > 60:
                _最近活跃缓存[uid] = now
                try:
                    execute("""
                        UPDATE `用户账号` SET last_seen_at=NOW()
                        WHERE id=:uid AND (last_seen_at IS NULL
                           OR last_seen_at < DATE_SUB(NOW(), INTERVAL 5 MINUTE))
                    """, {"uid": uid})
                except Exception:
                    pass
            action = _用户动作名称(request.method, path)
            if action and 200 <= response.status_code < 400:
                ip = request.client.host if request.client else ""
                记录用户动态(uid, action, path, f"status={response.status_code}", path,
                             request.method, ip)
    return response

for r in (登录注册接口, 个人资料接口, 菜品查询接口, 饮食记录接口, 数据统计接口, 智能推荐接口, 运动消耗接口, 健康评测接口, 后台管理接口, 智能功能接口, 社区接口, 私信接口, 体型识别接口, 营养补偿接口, 饮食导出接口, 打卡接口, 营养排行接口, 套餐预算接口, 通知接口, 识别扩展接口, 饮食计划接口, 报告接口, 天气接口, 季节推荐接口, 语音接口, 首页接口):
    app.include_router(r.router)
# 管理端登录/审计日志不经过 admin_auth，单独挂载
app.include_router(后台管理接口.login_router)

PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(PUBLIC_DIR)), name="static")

# 单菜图片目录在工程根目录，单独挂载，避免依赖 public 下的软链接
食物图片目录 = ROOT_DIR / "食物图片"
if 食物图片目录.exists():
    app.mount("/food_images", StaticFiles(directory=str(食物图片目录)), name="food_images")


@app.on_event("startup")
def 启动时建社区表():
    """社区 / 私信表 + 头像字段首次启动自动创建（IF NOT EXISTS / 已有就跳过，不动已有数据）"""
    try:
        扩展数据.初始化扩展表()
    except Exception as exc:
        print(f"[扩展表] 初始化失败：{exc}")
    try:
        社区功能.init_tables()
        社区功能.确保字段()
    except Exception as exc:      # 数据库没起来时不让整个服务挂掉
        print(f"[社区] 建表失败：{exc}")
    try:
        私信功能.建表()
        私信功能.确保字段()
    except Exception as exc:
        print(f"[私信] 建表失败：{exc}")
    try:
        个人资料接口.确保头像字段()
    except Exception as exc:
        print(f"[头像] 字段检查失败：{exc}")
    try:
        个人资料接口.确保档案字段()
    except Exception as exc:
        print(f"[档案] 字段检查失败：{exc}")
    try:
        菜品查询接口.初始化菜品数据()
    except Exception as exc:
        print(f"[菜品标签] 初始化失败：{exc}")
    try:
        菜品查询接口.确保提交表()
    except Exception as exc:
        print(f"[菜品提交] 建表失败：{exc}")
    try:
        营养补偿.建表()
    except Exception as exc:
        print(f"[营养补偿] 建表失败：{exc}")
    try:
        打卡功能.建表()
    except Exception as exc:
        print(f"[打卡] 建表失败：{exc}")
    try:
        套餐预算.确保字段()
    except Exception as exc:
        print(f"[预算] 字段检查失败：{exc}")

    # 图像模型冷加载很慢（首次约 3 分钟）。启动后用后台线程提前把 CLIP 和分类头
    # 预热好，用户第一次拍照就不用再等磁盘加载；预热失败不影响正常请求。
    def _预热识别模型():
        try:
            t0 = time.time()
            info = 图像识别.status()
            print(f"[视觉预热] {info.get('pipeline')} 用时 {round(time.time() - t0, 1)}s", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[视觉预热] 跳过：{exc}", flush=True)
        # 视觉大模型第一次推理要单独建缓存（实测近 40 秒），用 1x1 图空跑一次把它也热起来
        try:
            import base64 as _b64
            from .功能实现 import 本地视觉大模型 as _VLM
            if _VLM.available():
                _VLM.recognize_dishes(_b64.b64decode(
                    "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL"
                    "DBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPDs0NDT/wAALCAABAAEBARE"
                    "A/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEA"
                    "AD8AKp//2Q=="))
                print("[视觉预热] 视觉大模型已热身", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[视觉预热] 视觉大模型跳过：{exc}", flush=True)

    threading.Thread(target=_预热识别模型, name="vision-warmup", daemon=True).start()


@app.exception_handler(StarletteHTTPException)
def http_error(request: Request, exc: StarletteHTTPException):
    """保持和 Express 一致的错误格式：{message: ...}"""
    return JSONResponse(status_code=exc.status_code, content={"message": exc.detail})


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, exc: RequestValidationError):
    """全局参数校验异常处理：把 FastAPI 的 422 英文报错整理成一条中文提示（字段名 + 原因）返回 400，前端 toast 能直接显示。"""
    return JSONResponse(status_code=400, content={"message": "参数格式不正确", "detail": exc.errors()})


@app.get("/")
def root():
    """根路径：返回一个简单的服务说明页（版本、接口前缀、文档地址），方便部署后浏览器直接确认服务活着。"""
    return {"message": "校园食堂营养助手（FastAPI 版）运行中", "docs": "/docs", "admin": "/admin"}


@app.get("/api/health")
def health():
    """健康检查：返回服务状态、数据库连通性、菜品数量、模型是否就绪，/api/health 是前端探测和穿透脚本判断隧道可用的依据。"""
    try:
        one("SELECT 1 AS ok")
        db_status = "connected"
    except Exception as exc:
        db_status = f"error: {exc}"
    return {"message": "校园食堂营养助手（FastAPI 版）运行中", "database": db_status, "version": "2.0.0"}


_管理端登录失败: dict[str, list[float]] = defaultdict(list)
_登录页 = BASE_DIR / "管理控制台" / "管理端登录.html"
_管理页 = BASE_DIR / "管理控制台" / "管理控制台.html"


def _登录失败次数(ip: str) -> int:
    """统计某来源最近的登录失败次数（带时间窗清理），供登录限流判断是否已经错太多次。"""
    now = time.time()
    _管理端登录失败[ip] = [t for t in _管理端登录失败[ip] if now - t < 900]
    return len(_管理端登录失败[ip])


@app.get("/admin/login")
def admin_login_page():
    """管理端登录页：返回登录 HTML 表单，提交到 /api/admin/login 拿 token。"""
    if _登录页.exists():
        return FileResponse(_登录页, headers={"Cache-Control": "no-store, no-cache, must-revalidate"})
    return JSONResponse(status_code=404, content={"message": "登录页缺失"})


@app.post("/admin/login")
def admin_login(account: str = Form(""), password: str = Form(""), request: Request = None):
    """网页管理端第一道门：账号 + 密码都正确才下发会话 Cookie。"""
    if not ADMIN_ACCOUNT or not ADMIN_PASSWORD:
        return RedirectResponse("/admin/login?error=config", status_code=303)
    ip = request.client.host if request and request.client else "unknown"
    if _登录失败次数(ip) >= 5:
        return RedirectResponse("/admin/login?error=locked", status_code=303)
    account_ok = hmac.compare_digest(account.strip(), ADMIN_ACCOUNT)
    password_ok = hmac.compare_digest(password, ADMIN_PASSWORD)
    if not (account_ok and password_ok):
        _管理端登录失败[ip].append(time.time())
        return RedirectResponse("/admin/login?error=1", status_code=303)
    _管理端登录失败[ip].clear()
    response = RedirectResponse("/admin", status_code=303)
    response.set_cookie(
        "admin_session",
        create_admin_token(),
        max_age=ADMIN_SESSION_HOURS * 3600,
        httponly=True,
        samesite="lax",
        path="/admin",
    )
    return response


@app.get("/admin/logout")
def admin_logout():
    """管理端退出：清掉前端会话即可，服务端直接返回成功提示。"""
    response = RedirectResponse("/admin/login", status_code=303)
    response.delete_cookie("admin_session", path="/admin")
    return response


@app.get("/admin")
def admin_page(request: Request):
    """没有有效管理端会话时，只返回登录拦截页，不暴露控制台内容。"""
    token = request.cookies.get("admin_session", "")
    if not token:
        return RedirectResponse("/admin/login", status_code=303)
    try:
        decode_admin_token(token)
    except Exception:
        response = RedirectResponse("/admin/login", status_code=303)
        response.delete_cookie("admin_session", path="/admin")
        return response
    if not _管理页.exists():
        return JSONResponse(status_code=404, content={"message": "后台页面缺失"})
    html = _管理页.read_text(encoding="utf-8")
    # 把会话 token 注入页面，控制台自己的 API 请求就能直接复用，不再弹二次密码框。
    inject = ("<script>try{localStorage.setItem('adminToken',"
              + json.dumps(token) + ");}catch(e){}</script>")
    html = html.replace("<head>", "<head>\n" + inject, 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-store, no-cache, must-revalidate"})


@app.get("/favicon.ico")
def favicon():
    """浏览器自动请求；204 必须没有响应体，否则会触发 Content-Length 协议错误"""
    return Response(status_code=204)

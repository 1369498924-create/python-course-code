"""FastAPI 主入口：注册路由、静态后台页、健康检查"""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .配置 import BASE_DIR, DATA_DIR, PORT, PUBLIC_DIR, ROOT_DIR
from .数据库连接.连接 import execute, one
from .接口 import 后台管理接口, 智能功能接口, 健康评测接口, 登录注册接口, 菜品查询接口, 运动消耗接口, 饮食记录接口, 个人资料接口, 智能推荐接口, 数据统计接口, 社区接口, 私信接口, 体型识别接口, 营养补偿接口, 饮食导出接口, 打卡接口, 营养排行接口, 套餐预算接口, 通知接口, 识别扩展接口, 饮食计划接口, 报告接口, 天气接口, 季节推荐接口, 语音接口
from .功能实现 import 社区功能, 私信功能, 营养补偿, 打卡功能, 套餐预算, 扩展数据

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


@app.middleware("http")
async def 管理端操作审计(request: Request, call_next):
    """管理端所有写操作留痕；失败也记录，便于追溯误操作。"""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/admin") and path != "/api/admin/login" and request.method not in ("GET", "HEAD", "OPTIONS"):
        try:
            execute("""
                INSERT INTO admin_audit_logs (action, target, detail, operator)
                VALUES (:action, :target, :detail, 'admin')
            """, {
                "action": f"{request.method} {path}"[:48],
                "target": path[:120],
                "detail": f"status={response.status_code}",
            })
        except Exception:
            pass
    return response

for r in (登录注册接口, 个人资料接口, 菜品查询接口, 饮食记录接口, 数据统计接口, 智能推荐接口, 运动消耗接口, 健康评测接口, 后台管理接口, 智能功能接口, 社区接口, 私信接口, 体型识别接口, 营养补偿接口, 饮食导出接口, 打卡接口, 营养排行接口, 套餐预算接口, 通知接口, 识别扩展接口, 饮食计划接口, 报告接口, 天气接口, 季节推荐接口, 语音接口):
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


@app.exception_handler(StarletteHTTPException)
def http_error(request: Request, exc: StarletteHTTPException):
    """保持和 Express 一致的错误格式：{message: ...}"""
    return JSONResponse(status_code=exc.status_code, content={"message": exc.detail})


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=400, content={"message": "参数格式不正确", "detail": exc.errors()})


@app.get("/")
def root():
    return {"message": "校园食堂营养助手（FastAPI 版）运行中", "docs": "/docs", "admin": "/admin"}


@app.get("/api/health")
def health():
    try:
        one("SELECT 1 AS ok")
        db_status = "connected"
    except Exception as exc:
        db_status = f"error: {exc}"
    return {"message": "校园食堂营养助手（FastAPI 版）运行中", "database": db_status, "version": "2.0.0"}


@app.get("/admin")
def admin_page():
    page = BASE_DIR / "管理控制台" / "管理控制台.html"
    if page.exists():
        return FileResponse(page)
    return JSONResponse(status_code=404, content={"message": "后台页面缺失"})


@app.get("/favicon.ico")
def favicon():
    """浏览器自动请求；204 必须没有响应体，否则会触发 Content-Length 协议错误"""
    return Response(status_code=204)

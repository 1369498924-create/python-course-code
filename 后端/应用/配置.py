"""全局配置：从 .env 读取，全部有默认值，改配置不用改代码"""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent          # 应用/
ROOT_DIR = BASE_DIR.parent                          # 后端/
DATA_DIR = BASE_DIR / "数据"
PUBLIC_DIR = BASE_DIR / "公开资源"
UPLOAD_DIR = ROOT_DIR / "上传文件"

load_dotenv(ROOT_DIR / ".env")

# ---------- 数据库 ----------
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "root")
DB_NAME = os.getenv("DB_NAME", "canteen")
DATABASE_URL = (
    f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    "?charset=utf8mb4"
)

# ---------- 鉴权 ----------
JWT_SECRET = os.getenv("JWT_SECRET", "").strip() or secrets.token_urlsafe(48)
JWT_EXPIRES_HOURS = int(os.getenv("JWT_EXPIRES_HOURS", "168"))   # 7 天
# 不设弱默认值：没配就不允许管理端登录 / 密钥调用
ADMIN_KEY = os.getenv("ADMIN_KEY", "").strip()
# 管理端登录密码；和旧 x-admin-key 分开，改密不会影响脚本调用
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()
ADMIN_SESSION_HOURS = int(os.getenv("ADMIN_SESSION_HOURS", "8"))
APP_ENV = os.getenv("APP_ENV", "development")

# ---------- 微信小程序 ----------
# 未配置也不影响原有账号密码登录；配置后才能使用微信一键登录和订阅消息
WECHAT_APPID = os.getenv("WECHAT_APPID", "").strip()
WECHAT_SECRET = os.getenv("WECHAT_SECRET", "").strip()
WECHAT_TMPL_CHECKIN = os.getenv("WECHAT_TMPL_CHECKIN", "").strip()
WECHAT_TMPL_STREAK = os.getenv("WECHAT_TMPL_STREAK", "").strip()
WECHAT_TMPL_COMMENT = os.getenv("WECHAT_TMPL_COMMENT", "").strip()
WECHAT_TMPL_FOLLOW = os.getenv("WECHAT_TMPL_FOLLOW", "").strip()
WECHAT_TMPL_REVIEW = os.getenv("WECHAT_TMPL_REVIEW", "").strip()

# ---------- 服务 ----------
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

# ---------- 大模型（OpenAI 兼容接口：豆包 ARK / 通义 / DeepSeek 都行） ----------
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "60"))

# ---------- 图像识别 ----------
# auto = 先用豆包视觉（有 Key 时），失败再退回本地模型；doubao = 只用豆包视觉；
# local = 只用本地 CLIP/MobileNet；off = 关闭
VISION_BACKEND = os.getenv("VISION_BACKEND", "auto")     # auto / doubao / local / off
VISION_MODEL = os.getenv("VISION_MODEL", "").strip() or LLM_MODEL
VISION_TIMEOUT = float(os.getenv("VISION_TIMEOUT", "70"))
VISION_MODEL_DIR = os.getenv("VISION_MODEL_DIR", "")
VISION_CONF_TOP = int(os.getenv("VISION_CONF_TOP", "3"))

UPLOAD_DIR.mkdir(exist_ok=True)

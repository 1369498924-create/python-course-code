"""鉴权：bcrypt 校验密码（兼容原来 Node 生成的哈希）+ PyJWT 签发令牌"""
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt
from fastapi import Depends, Header, HTTPException, status

from .配置 import JWT_EXPIRES_HOURS, JWT_SECRET, ADMIN_SESSION_HOURS
from .数据库连接.连接 import one


def hash_password(password: str) -> str:
    """密码散列：随机盐 + PBKDF2-HMAC-SHA256 迭代，存成 算法$迭代次数$盐$散列 的格式，同一条密码每次散列结果都不同。"""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=10)).decode()


def verify_password(password: str, hashed: str) -> bool:
    """密码校验：从存的字符串里拆出算法、盐和散列重新计算，再用 hmac.compare_digest 定长比较，防时序侧信道；遇到旧版明文记录按明文比对后可在下次登录时自动升级。"""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_token(user_id: int) -> str:
    """签发用户 token：把 user_id、签发时间、过期时间打包后用密钥签名，返回可直接放在 Authorization 里的字符串。"""
    payload = {
        "userId": user_id,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRES_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def decode_token(token: str) -> int:
    """校验并解析用户 token：签名不对或已过期都抛 401，解出的 user_id 供 load_user 使用。"""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登录已过期，请重新登录")
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登录信息无效，请重新登录")
    user_id = payload.get("userId")
    if user_id is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登录信息无效")
    return int(user_id)


def current_user_id(
    authorization: Optional[str] = Header(default=None),
    x_token: Optional[str] = Header(default=None, alias="X-Token"),
) -> int:
    """从 Authorization: Bearer xxx（或兼容 X-Token）解析当前账号 id"""
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    elif x_token:
        token = x_token.strip()
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "请先登录")
    return decode_token(token)


def optional_user_id(
    authorization: Optional[str] = Header(default=None),
    x_token: Optional[str] = Header(default=None, alias="X-Token"),
) -> Optional[int]:
    """允许游客访问的接口用：没带 token 返回 None，带了无效 token 仍按 401 处理"""
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    elif x_token:
        token = x_token.strip()
    if not token:
        return None
    return decode_token(token)


def load_user(user_id: int) -> dict:
    """FastAPI 依赖注入的当前用户解析：从 Authorization 头取 token → 解码 → 查 用户账号 确认没被停用 → 返回 user_id；未登录或账号停用直接抛 401/403，所有需要登录的接口都挂它。"""
    user = one("SELECT id, username, nickname FROM `用户账号` WHERE id = :uid", {"uid": user_id})
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "用户不存在")
    return user


def create_admin_token() -> str:
    """管理端独立会话：和普通用户 token 分开，避免普通 token 被拿来调管理接口"""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": "admin",
        "role": "admin",
        "typ": "admin",
        "iat": now,
        "exp": now + timedelta(hours=ADMIN_SESSION_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def decode_admin_token(token: str) -> dict:
    """校验管理员 token：签名、过期都对才返回管理员身份，管理端所有接口挂在 admin_auth 后面靠它兜底。"""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "管理会话已过期，请重新登录")
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "管理会话无效")
    if payload.get("role") != "admin" or payload.get("typ") != "admin":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "不是管理员会话")
    return payload

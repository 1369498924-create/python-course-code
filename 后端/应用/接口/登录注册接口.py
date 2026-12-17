"""注册 / 登录 / 当前账号 / 微信绑定 / 找回密码 / 注销"""
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..配置 import APP_ENV
from ..数据库连接.连接 import execute, one
from ..安全 import (
    create_token, hash_password, current_user_id, verify_password,
)
from ..功能实现 import 微信服务
from ..功能实现.扩展数据 import 记录用户动态

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginBody(BaseModel):
    username: str = ""
    password: str = ""


class WeChatBody(BaseModel):
    code: str = ""
    nickname: str = ""


class ForgotBody(BaseModel):
    username: str = ""


class ResetBody(BaseModel):
    username: str = ""
    code: str = ""
    newPassword: str = ""


class ChangePasswordBody(BaseModel):
    oldPassword: str = ""
    newPassword: str = ""


class DeleteAccountBody(BaseModel):
    password: str = ""


@router.post("/register")
def register(body: LoginBody):
    """注册账号：先校验账号名（非空、≤40 字符、不重复）和密码规则，再写入 用户账号 表并为新用户初始化一条空 健康档案，最后直接签发 token 返回，前端注册完即视为登录。"""
    username = (body.username or "").strip()
    password = _密码检查(body.password or "")
    if not username:
        raise HTTPException(400, "请输入账号")
    if len(username) > 40:
        raise HTTPException(400, "账号不能超过 40 个字符")
    if one("SELECT id FROM `用户账号` WHERE username = :u", {"u": username}):
        raise HTTPException(400, "账号已存在")

    hashed = hash_password(password)
    result = execute(
        "INSERT INTO `用户账号` (username, password, nickname) VALUES (:u, :p, :n)",
        {"u": username, "p": hashed, "n": username},
    )
    user_id = result["insert_id"]
    execute("INSERT IGNORE INTO `健康档案` (user_id) VALUES (:uid)", {"uid": user_id})
    _记录登录(user_id, "注册账号", "创建账号并首次登录")
    print(f"[auth] 注册 id={user_id} {username}")

    return {"token": create_token(user_id), "user": {"id": user_id, "username": username, "nickname": username}}


@router.post("/login")
def login(body: LoginBody):
    """账号密码登录：按账号名查 用户账号，用 安全.verify_password 校验散列密码；若 account_status 不是 active 则按运营/管理员停用处理并带出停用原因，成功则更新登录时间并签发 token。"""
    # 方法：账号登录：PBKDF2 + 盐校验密码，成功后签发 token 并记一次登录日志。
    username = (body.username or "").strip()
    password = body.password or ""
    user = one("SELECT * FROM `用户账号` WHERE username = :u", {"u": username})
    if not user or not verify_password(password, user["password"]):
        raise HTTPException(400, "账号或密码错误")
    if user.get("account_status") not in (None, "", "active"):
        原因 = (user.get("status_reason") or "").strip()
        raise HTTPException(403, f"账号已被停用，请联系管理员{('：' + 原因) if 原因 else ''}")
    _记录登录(user["id"], "登录", "账号密码登录")
    print(f"[auth] 登录 id={user['id']} {username}")
    return {
        "token": create_token(user["id"]),
        "user": {"id": user["id"], "username": user["username"], "nickname": user["nickname"] or username,
                 "hasWechat": bool(user.get("wechat_openid"))},
    }


@router.get("/wechat-status")
def wechat_status():
    """前端据此决定是否展示微信一键登录：只看 AppID/Secret，订阅模板缺不影响登录"""
    state = 微信服务.配置状态()
    return {
        "enabled": bool(state.get("loginEnabled")),
        "notifyEnabled": bool(state.get("notifyEnabled")),
        "missing": state.get("missing", []),
    }


@router.get("/me")
def me(user_id: int = Depends(current_user_id)):
    """返回当前登录用户的基本信息，并统计该用户已有多少条 三餐记录（前端首页用来判断是否新用户、是否要引导记录第一餐）。"""
    user = one("SELECT id, username, nickname FROM `用户账号` WHERE id = :uid", {"uid": user_id})
    if not user:
        raise HTTPException(404, "用户不存在")
    count = one("SELECT COUNT(*) AS c FROM `三餐记录` WHERE user_id = :uid", {"uid": user_id})
    return {"data": {**user, "mealCount": count["c"]}}


def _密码检查(password: str) -> str:
    """统一的密码规则校验：去掉首尾空格后要求 6~64 位，不合格直接抛 400。注册、重置密码、修改密码三处共用，保证规则一致。"""
    value = (password or "").strip()
    if len(value) < 6:
        raise HTTPException(400, "密码至少 6 位")
    if len(value) > 64:
        raise HTTPException(400, "密码不能超过 64 位")
    return value


def _账号公开信息(user: dict) -> dict:
    """把 用户账号 的数据库行裁剪成允许下发前端的字段，刻意不含 password 和 wechat_openid，只给一个 hasWechat 布尔，避免 openid 泄露。"""
    return {
        "id": user["id"], "username": user["username"],
        "nickname": user.get("nickname") or user["username"],
        "hasWechat": bool(user.get("wechat_openid")),
    }


def _微信会话(code: str) -> dict:
    """把 微信服务.code换openid 的调用包一层：微信侧报错（未配置 AppID、code 失效等）统一转成 503，前端据此提示“微信登录暂不可用”。"""
    try:
        return 微信服务.code换openid(code)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))


def _创建微信账号(openid: str, unionid: str, nickname: str) -> dict:
    # 用 openid 后 10 位生成一个不会撞车的账号名；用户以后可以自己改昵称
    """首次微信登录自动建号：账号名取 wx_ + openid 后 10 位，重名时追加序号；初始密码用 secrets.token_urlsafe 随机生成（用户不需要知道），同时写入 wechat_openid/unionid 并建空 健康档案。"""
    base = "wx_" + openid[-10:]
    username = base
    for i in range(2, 30):
        if not one("SELECT id FROM `用户账号` WHERE username=:u", {"u": username}):
            break
        username = f"{base}{i}"
    password = secrets.token_urlsafe(24)
    result = execute(
        "INSERT INTO `用户账号` (username, password, nickname, wechat_openid, wechat_unionid) "
        "VALUES (:u, :p, :n, :openid, :unionid)",
        {"u": username, "p": hash_password(password), "n": (nickname or "微信同学")[:40],
         "openid": openid, "unionid": unionid or None},
    )
    uid = result["insert_id"]
    execute("INSERT IGNORE INTO `健康档案` (user_id) VALUES (:uid)", {"uid": uid})
    user = one("SELECT * FROM `用户账号` WHERE id=:uid", {"uid": uid})
    return user or {}


def _记录登录(user_id: int, action: str = "登录", detail: str = "账号密码登录") -> None:
    """登录/注册成功后统一调用：刷新 用户账号 的 last_login_at、last_seen_at，并往 用户操作日志 写一条动态。整段用 try 包住，日志写失败不影响登录。"""
    try:
        execute("UPDATE `用户账号` SET last_login_at=NOW(), last_seen_at=NOW() WHERE id=:uid", {"uid": user_id})
        记录用户动态(user_id, action, "个人账号", detail, "/api/auth/login", "POST")
    except Exception:
        pass


@router.post("/wechat-login")
def wechat_login(body: WeChatBody):
    """小程序 wx.login 拿到 code 后换 openid；没有 openid 自动建号。"""
    # 方法：微信登录：code 换 openid，老用户直接登录、新用户自动建号，返回同一套 token 结构。
    session = _微信会话(body.code)
    openid, unionid = session["openid"], session.get("unionid") or ""
    user = one("SELECT * FROM `用户账号` WHERE wechat_openid=:openid", {"openid": openid})
    is_new = False
    if not user:
        user = _创建微信账号(openid, unionid, body.nickname)
        is_new = True
    if user.get("account_status") not in (None, "", "active"):
        原因 = (user.get("status_reason") or "").strip()
        raise HTTPException(403, f"账号已被停用，请联系管理员{('：' + 原因) if 原因 else ''}")
    _记录登录(user["id"], "微信登录", "微信注册并登录" if is_new else "微信一键登录")
    return {
        "token": create_token(user["id"]),
        "user": _账号公开信息(user),
        "isNew": is_new,
    }


@router.post("/bind-wechat")
def bind_wechat(body: WeChatBody, user_id: int = Depends(current_user_id)):
    """已登录账号绑定微信：先看该 openid 是否已被别的账号占用（占用返回 409），再回写 wechat_openid/wechat_unionid，实现“账号密码账号”与“微信一键登录”打通到同一个用户。"""
    session = _微信会话(body.code)
    openid, unionid = session["openid"], session.get("unionid") or ""
    exists = one("SELECT id FROM `用户账号` WHERE wechat_openid=:openid", {"openid": openid})
    if exists and int(exists["id"]) != int(user_id):
        raise HTTPException(409, "这个微信已经绑定到另一个账号了")
    execute("UPDATE `用户账号` SET wechat_openid=:openid, wechat_unionid=:unionid WHERE id=:uid",
            {"openid": openid, "unionid": unionid or None, "uid": user_id})
    return {"ok": True, "message": "微信已绑定", "hasWechat": True}


@router.get("/bindings")
def bindings(user_id: int = Depends(current_user_id)):
    """查询当前账号的绑定情况，只返回账号名和 hasWechat，供“隐私与设置”页展示绑定状态。"""
    user = one("SELECT username, wechat_openid FROM `用户账号` WHERE id=:uid", {"uid": user_id}) or {}
    return {"data": {"username": user.get("username") or "", "hasWechat": bool(user.get("wechat_openid"))}}


@router.post("/forgot-password")
def forgot_password(body: ForgotBody):
    """没有短信/邮件通道时，开发环境把验证码直接返回给前端；正式环境只返回通用提示。"""
    username = (body.username or "").strip()
    user = one("SELECT id FROM `用户账号` WHERE username=:u", {"u": username})
    if user:
        # 生成 6 位数字验证码；写库时存散列，明文只用于开发环境回显
        code = f"{secrets.randbelow(900000) + 100000}"
        execute("""
            UPDATE `用户账号` SET password_reset_code=:code, password_reset_expires=:exp,
                   password_reset_attempts=0
            WHERE id=:uid
        """, {
            "code": hash_password(code), "exp": datetime.now() + timedelta(minutes=10),
            "uid": user["id"],
        })
        result = {"ok": True, "message": "验证码已生成，10 分钟内有效"}
        # 没有短信/邮件通道，非生产环境把验证码直接回给前端，方便自测找回密码
        if APP_ENV != "production":
            result["debugCode"] = code
        return result
    # 不暴露账号是否存在
    return {"ok": True, "message": "如果账号存在，验证码已生成"}


@router.post("/reset-password")
def reset_password(body: ResetBody):
    """用验证码重置密码：依次校验验证码尝试次数（≤5 次）、10 分钟有效期、验证码散列比对；验证码错一次就把 password_reset_attempts 加 1，成功后清空验证码字段并改写密码。"""
    username = (body.username or "").strip()
    new_password = _密码检查(body.newPassword)
    user = one("SELECT * FROM `用户账号` WHERE username=:u", {"u": username})
    if not user:
        raise HTTPException(400, "验证码无效")
    if int(user.get("password_reset_attempts") or 0) >= 5:
        raise HTTPException(429, "尝试次数过多，请重新获取验证码")
    expires = user.get("password_reset_expires")
    if not expires or expires < datetime.now():
        raise HTTPException(400, "验证码已过期，请重新获取")
    if not verify_password((body.code or "").strip(), user.get("password_reset_code") or ""):
        execute("UPDATE `用户账号` SET password_reset_attempts=password_reset_attempts+1 WHERE id=:uid",
                {"uid": user["id"]})
        raise HTTPException(400, "验证码不正确")
    execute("""
        UPDATE `用户账号` SET password=:p, password_reset_code=NULL,
               password_reset_expires=NULL, password_reset_attempts=0
        WHERE id=:uid
    """, {"p": hash_password(new_password), "uid": user["id"]})
    return {"ok": True, "message": "密码已重置，请用新密码登录"}


@router.post("/change-password")
def change_password(body: ChangePasswordBody, user_id: int = Depends(current_user_id)):
    """已登录状态下修改密码：必须先校验原密码，再按同一套密码规则校验新密码。"""
    # 方法：改密码：先校验原密码，再按新盐重算 PBKDF2 摘要写库。
    user = one("SELECT password FROM `用户账号` WHERE id=:uid", {"uid": user_id})
    if not user or not verify_password(body.oldPassword or "", user["password"]):
        raise HTTPException(400, "原密码不正确")
    new_password = _密码检查(body.newPassword)
    execute("UPDATE `用户账号` SET password=:p WHERE id=:uid",
            {"p": hash_password(new_password), "uid": user_id})
    return {"ok": True, "message": "密码已修改"}


@router.delete("/account")
def delete_account(body: DeleteAccountBody, user_id: int = Depends(current_user_id)):
    """注销账号：必须再次输入密码，删除该账号的关联数据。"""
    # 方法：注销：校验密码后按用户 id 级联清理相关数据并把账号置为已注销。
    user = one("SELECT password FROM `用户账号` WHERE id=:uid", {"uid": user_id})
    if not user or not verify_password(body.password or "", user["password"]):
        raise HTTPException(400, "密码不正确，无法注销账号")
    # 注销账号要按外键依赖顺序逐表清理该用户的业务数据
    tables = [
        "餐次明细", "三餐记录", "打卡记录", "用户勋章", "健康评测",
        "运动记录", "运动设置", "营养补偿计划", "菜品提交",
        "社区点赞", "社区评论", "社区帖子", "社区关注",
        "社区分享", "社区浏览", "榜单历史", "主页访客",
        "私信消息", "社区通知", "识别历史",
        "收藏菜品", "饮食计划", "通知订阅", "通知日志",
    ]
    for table in tables:
        try:
            if table == "餐次明细":
                execute("""
                    DELETE mi FROM `餐次明细` mi JOIN `三餐记录` mr ON mr.id=mi.meal_record_id
                    WHERE mr.user_id=:uid
                """, {"uid": user_id})
            else:
                execute(f"DELETE FROM `{table}` WHERE user_id=:uid", {"uid": user_id})
        except Exception:
            # 某张表不存在时不影响注销主流程
            pass
    execute("DELETE FROM `健康档案` WHERE user_id=:uid", {"uid": user_id})
    execute("DELETE FROM `用户账号` WHERE id=:uid", {"uid": user_id})
    return {"ok": True, "message": "账号已注销"}

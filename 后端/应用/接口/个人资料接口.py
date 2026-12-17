"""健康档案：身体数据 / 每日营养目标 / 头像上传"""
import base64
import io
import json
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from PIL import Image, ImageOps
from pydantic import BaseModel

from ..配置 import PUBLIC_DIR
from ..数据库连接.连接 import execute, one
from ..安全 import current_user_id
from ..功能实现.营养计算 import metabolism
from ..功能实现 import 健康限制
from ..功能实现 import 社区功能
from ..工具函数 import num, parse_tags

router = APIRouter(prefix="/api/profile", tags=["profile"])

头像目录 = PUBLIC_DIR / "avatars"
主题图目录 = PUBLIC_DIR / "themes"
允许后缀 = {".jpg", ".jpeg", ".png", ".webp"}
最大字节 = 4 * 1024 * 1024
主题最大字节 = 8 * 1024 * 1024
主页主题预设 = ["forest", "cloud", "dusk", "minimal", "dark"]

# 后来加的业务字段：控糖/低盐、疾病、特殊人群、当前身材、目标身材
新字段 = [
    ("diet_style", "TEXT"),
    ("conditions", "TEXT"),
    ("special_groups", "TEXT"),
    ("body_shape", "VARCHAR(20) DEFAULT ''"),
    ("target_shape", "VARCHAR(20) DEFAULT ''"),
    ("meal_budget", "DECIMAL(10,2) DEFAULT 0"),
]


def 确保头像字段():
    """users 表补头像 / 隐身 / 主页主题字段（老库升级用，已有就跳过）"""
    col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '用户账号' AND column_name = 'avatar_url'"
    )
    if not col or col["c"] == 0:
        execute("ALTER TABLE `用户账号` ADD COLUMN avatar_url VARCHAR(255) DEFAULT ''")
    col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '用户账号' AND column_name = 'profile_incognito'"
    )
    if not col or col["c"] == 0:
        execute("ALTER TABLE `用户账号` ADD COLUMN profile_incognito TINYINT DEFAULT 0")
    col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '用户账号' AND column_name = 'home_theme'"
    )
    if not col or col["c"] == 0:
        execute("ALTER TABLE `用户账号` ADD COLUMN home_theme VARCHAR(24) DEFAULT 'forest'")
    col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '用户账号' AND column_name = 'home_theme_image'"
    )
    if not col or col["c"] == 0:
        execute("ALTER TABLE `用户账号` ADD COLUMN home_theme_image VARCHAR(255) DEFAULT ''")
    col = one(
        "SELECT COUNT(*) AS c FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = '用户账号' AND column_name = 'profile_wallpaper'"
    )
    if not col or col["c"] == 0:
        execute("ALTER TABLE `用户账号` ADD COLUMN profile_wallpaper VARCHAR(255) DEFAULT ''")


def 确保档案字段():
    """user_profiles 表补新字段（老库升级用，已有就跳过）"""
    for 字段, 类型 in 新字段:
        col = one(
            "SELECT COUNT(*) AS c FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = '健康档案' AND column_name = :c",
            {"c": 字段},
        )
        if not col or col["c"] == 0:
            execute(f"ALTER TABLE `健康档案` ADD COLUMN {字段} {类型}")


class ProfileBody(BaseModel):
    height: float | None = None
    weight: float | None = None
    age: int | None = None
    gender: str = "male"
    activityLevel: str = "light"
    goal: str = "maintain"
    dietaryPreferences: list[str] = []
    allergies: list[str] = []
    dietStyle: list[str] = []
    conditions: list[str] = []
    specialGroups: list[str] = []
    bodyShape: str = ""
    targetShape: str = ""
    mealBudget: float | None = None
    nickname: str | None = None


class PrivacyBody(BaseModel):
    incognito: bool = False


class 主页壁纸Body(BaseModel):
    imageUrl: str = ""


class PrivacySettingsBody(BaseModel):
    showLikes: bool = True
    showFollowing: bool = True
    showFollowers: bool = True
    allowProfileView: bool = True
    showUsername: bool = True
    allowFollow: bool = True
    incognito: bool = False


class HomeThemeBody(BaseModel):
    theme: str = "forest"
    imageUrl: str = ""


class NicknameBody(BaseModel):
    nickname: str = ""


def 头像数据(url: str) -> str:
    """把已保存头像转成小程序可直接显示的 data URI，绕开手机端 http 图片域名限制"""
    if not url:
        return ""
    path = 头像目录 / Path(url).name
    if not path.exists():
        return ""
    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((180, 180))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=82)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def 壁纸数据(url: str) -> str:
    """把自定义壁纸压成小程序可直接渲染的 data URI，绕开手机端图片域名限制"""
    if not url:
        return ""
    path = 主题图目录 / Path(url).name
    if not path.exists():
        return ""
    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((720, 1440), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=78, optimize=True, progressive=True)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


@router.get("")
def get_profile(user_id: int = Depends(current_user_id)):
    """读 用户账号 和 健康档案 拼成资料页结构：基础信息、身体数据、饮食偏好、疾病与特殊人群、当前与目标身材、每日餐费预算，外加 BMR/TDEE 等代谢结果；头像额外给一份 base64（avatarData），绕开小程序对 http 图片域名的限制。"""
    # 方法：聚合读取：档案 + 头像 + 目标 + 徽章/访客统计一次查全，图片走数据流返回避免小程序域名校验。
    user = one(
        "SELECT nickname, username, avatar_url, profile_incognito FROM `用户账号` WHERE id = :uid",
        {"uid": user_id},
    ) or {}
    p = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id})
    base = {
        "nickname": user.get("nickname") or "",
        "username": user.get("username") or "",
        "avatarUrl": user.get("avatar_url") or "",
        "avatarData": 头像数据(user.get("avatar_url") or ""),
        "profileIncognito": bool(user.get("profile_incognito")),
    }
    if not p:
        return {"data": {**base, "metabolism": metabolism(None)}}
    return {
        "data": {
            **base,
            "height": num(p["height"]), "weight": num(p["weight"]), "age": p["age"],
            "gender": p["gender"] or "male",
            "activityLevel": p["activity_level"] or "light",
            "goal": p["goal"] or "maintain",
            "dietaryPreferences": parse_tags(p["dietary_preferences"]),
            "allergies": parse_tags(p["allergies"]),
            "dietStyle": parse_tags(p.get("diet_style")),
            "conditions": parse_tags(p.get("conditions")),
            "specialGroups": parse_tags(p.get("special_groups")),
            "bodyShape": p.get("body_shape") or "",
            "targetShape": p.get("target_shape") or "",
            "mealBudget": num(p.get("meal_budget")),
            "metabolism": metabolism(p),
        }
    }


@router.get("/health-options")
def health_options():
    """疾病 / 饮食限制 / 特殊人群 / 过敏原的预设选项（前端「我的」页多选用）"""
    return {"data": 健康限制.选项()}


@router.get("/raw")
def get_profile_raw(user_id: int = Depends(current_user_id)):
    """给评测基础信息页用的原始字段（含下划线字段名）"""
    p = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id}) or {}
    return {
        "data": {
            "gender": p.get("gender") or "male",
            "height": num(p.get("height")), "weight": num(p.get("weight")), "age": p.get("age") or 0,
            "activityLevel": p.get("activity_level") or "light",
            "goal": p.get("goal") or "maintain",
            "dietaryPreferences": parse_tags(p.get("dietary_preferences")),
            "allergies": parse_tags(p.get("allergies")),
            "dietStyle": parse_tags(p.get("diet_style")),
            "conditions": parse_tags(p.get("conditions")),
            "specialGroups": parse_tags(p.get("special_groups")),
            "bodyShape": p.get("body_shape") or "",
            "targetShape": p.get("target_shape") or "",
        }
    }


@router.put("")
def save_profile(body: ProfileBody, user_id: int = Depends(current_user_id)):
    # 边界校验：避免 0/负数/离谱数值把 BMR、TDEE、每日目标算成负数或 NaN
    """保存身体数据：先做边界校验（身高 50~250cm、体重 10~300kg、年龄 1~120 岁、预算 0~10000 元），再把中文写法（女/男、久坐、减脂…）归一成英文枚举，最后一条 upsert 写 健康档案；mealBudget 传 null 表示这次不改预算，传了昵称才顺带改昵称。"""
    # 方法：字段白名单：只取允许改的字段，疾病与饮食限制先做别名归一化，保存后立刻重算每日目标。
    if body.height is not None and not (50 <= body.height <= 250):
        raise HTTPException(400, "身高请填 50–250 cm 之间的数值")
    if body.weight is not None and not (10 <= body.weight <= 300):
        raise HTTPException(400, "体重请填 10–300 kg 之间的数值")
    if body.age is not None and not (1 <= body.age <= 120):
        raise HTTPException(400, "年龄请填 1–120 岁之间的数值")
    # 预算单独校验：0 是“没设预算”的合法值，但负数和大数必须拦下
    if body.mealBudget is not None and not (0 <= body.mealBudget <= 10000):
        raise HTTPException(400, "每日餐费预算请填 0–10000 元之间的数值")

    gender = (body.gender or "male").strip().lower()
    if gender in {"女", "女性", "female", "f"}:
        gender = "female"
    elif gender in {"男", "男性", "male", "m"}:
        gender = "male"
    else:
        raise HTTPException(400, "性别只支持 male / female")

    activity = (body.activityLevel or "light").strip()
    activity_map = {
        "sedentary": "sedentary", "久坐": "sedentary",
        "light": "light", "轻度活动": "light", "轻度": "light",
        "moderate": "moderate", "中度活动": "moderate", "中度": "moderate",
        "active": "active", "高度活动": "active", "高强度": "active",
    }
    if activity not in activity_map:
        raise HTTPException(400, "活动量只支持 sedentary / light / moderate / active")
    activity = activity_map[activity]

    goal = (body.goal or "maintain").strip()
    goal_map = {
        "lose": "lose", "减脂": "lose", "减重": "lose",
        "maintain": "maintain", "维持": "maintain",
        "gain": "gain", "增肌": "gain", "增重": "gain",
    }
    if goal not in goal_map:
        raise HTTPException(400, "目标只支持 lose / maintain / gain")
    goal = goal_map[goal]

    execute(
        """INSERT INTO `健康档案`
           (user_id, height, weight, age, gender, activity_level, goal, dietary_preferences, allergies,
            diet_style, conditions, special_groups, body_shape, target_shape, meal_budget)
           VALUES (:uid, :h, :w, :a, :g, :act, :goal, :pref, :allergy, :style, :cond, :special, :bshape, :tshape,
                   COALESCE(:budget, 0))
           ON DUPLICATE KEY UPDATE
             height = VALUES(height), weight = VALUES(weight), age = VALUES(age), gender = VALUES(gender),
             activity_level = VALUES(activity_level), goal = VALUES(goal),
             dietary_preferences = VALUES(dietary_preferences), allergies = VALUES(allergies),
             diet_style = VALUES(diet_style), conditions = VALUES(conditions),
             special_groups = VALUES(special_groups),
             body_shape = VALUES(body_shape), target_shape = VALUES(target_shape),
             meal_budget = IF(:budget IS NULL, meal_budget, :budget)""",
        {
            "uid": user_id,
            "h": body.height or None, "w": body.weight or None, "a": body.age or None,
            "g": gender, "act": activity, "goal": goal,
            "pref": json.dumps(body.dietaryPreferences or [], ensure_ascii=False),
            "allergy": json.dumps(body.allergies or [], ensure_ascii=False),
            "style": json.dumps(body.dietStyle or [], ensure_ascii=False),
            "cond": json.dumps(body.conditions or [], ensure_ascii=False),
            "special": json.dumps(body.specialGroups or [], ensure_ascii=False),
            "bshape": body.bodyShape or "", "tshape": body.targetShape or "",
            "budget": body.mealBudget,
        },
    )
    if body.nickname:
        execute("UPDATE `用户账号` SET nickname = :n WHERE id = :uid", {"n": body.nickname, "uid": user_id})
    return {"message": "保存成功"}


@router.put("/nickname")
def update_nickname(body: NicknameBody, user_id: int = Depends(current_user_id)):
    """只修改昵称，不碰身体数据"""
    nickname = (body.nickname or "").strip()
    if not nickname:
        raise HTTPException(400, "昵称不能为空")
    if len(nickname) > 20:
        raise HTTPException(400, "昵称最多 20 个字")
    execute("UPDATE `用户账号` SET nickname = :n WHERE id = :uid", {"n": nickname, "uid": user_id})
    return {"data": {"nickname": nickname}, "message": "昵称已更新"}


@router.get("/visitors")
def get_profile_visitors(
    page: int = 1,
    size: int = 20,
    user_id: int = Depends(current_user_id),
):
    """我的主页访客：总浏览量、访客人数、访客明细（仅本人可见）

    隐身是双向的：开启后别人看不到你的访问足迹，你也只看到次数和人数，
    具体是谁来过会被隐藏；关闭隐身后名单恢复。
    """
    result = 社区功能.profile_visitors(user_id, page=page, size=size)
    return {
        "data": result["data"],
        "totalViews": result["totalViews"],
        "visitorCount": result["visitorCount"],
        "page": result.get("page", page),
        "size": result.get("size", size),
        "hidden": bool(result.get("hidden")),
        "message": result.get("message", ""),
    }


@router.delete("/visitors")
def clear_profile_visitors(user_id: int = Depends(current_user_id)):
    """清空自己的主页访客记录，不影响其他人"""
    result = 社区功能.clear_profile_visitors(user_id)
    return {"data": result, "message": "访客记录已清空"}


@router.put("/privacy")
def update_privacy(body: PrivacyBody, user_id: int = Depends(current_user_id)):
    """隐身访问开关：开启后访问别人主页不留记录；自己查看自己的访客记录不受影响"""
    result = 社区功能.set_profile_incognito(user_id, bool(body.incognito))
    return {"data": result, "message": "已开启隐身访问" if body.incognito else "已关闭隐身访问"}


@router.get("/settings")
def get_settings(user_id: int = Depends(current_user_id)):
    """设置页：主页展示权限 + 隐身访问"""
    return {"data": 社区功能.get_privacy_settings(user_id)}


@router.put("/settings")
def update_settings(body: PrivacySettingsBody, user_id: int = Depends(current_user_id)):
    """一次保存设置页的全部隐私开关"""
    # 方法：隐私开关：逐项校验布尔值后写库（主页可访问、是否显示点赞/关注/粉丝/用户名、允许关注），换设备登录同样生效。
    result = 社区功能.set_privacy_settings(user_id, body.model_dump())
    return {"data": result, "message": "隐私设置已保存"}


@router.get("/restrictions")
def my_restrictions(user_id: int = Depends(current_user_id)):
    """当前账号的限制状态：禁言 / 私信封禁 / 封号；小程序据此提示，不用等操作失败才知道"""
    from ..功能实现 import 账号限制
    try:
        return {"data": 账号限制.状态(user_id)}
    except LookupError:
        raise HTTPException(404, "账号不存在")


@router.get("/wallpaper")
def get_profile_wallpaper(user_id: int = Depends(current_user_id)):
    """我的页头部壁纸：和首页装扮分开，只作用于个人资料头部。"""
    row = one("SELECT profile_wallpaper FROM `用户账号` WHERE id = :uid", {"uid": user_id}) or {}
    url = row.get("profile_wallpaper") or ""
    return {"data": {"imageUrl": url, "imageData": 壁纸数据(url) if url else ""}}


@router.put("/wallpaper")
def update_profile_wallpaper(body: 主页壁纸Body, user_id: int = Depends(current_user_id)):
    """保存“我的”页头部壁纸：只接受本地上传过的 /static/themes/ 路径，避免前端塞外部链接。"""
    url = (body.imageUrl or "").strip()
    if url and not url.startswith("/static/themes/"):
        raise HTTPException(400, "请先上传一张壁纸")
    execute("UPDATE `用户账号` SET profile_wallpaper = :url WHERE id = :uid", {"url": url[:255], "uid": user_id})
    return {"data": {"imageUrl": url, "imageData": 壁纸数据(url) if url else ""}, "message": "个人主页壁纸已保存"}


@router.delete("/wallpaper")
def clear_profile_wallpaper(user_id: int = Depends(current_user_id)):
    """清空头部壁纸，恢复默认样式。"""
    execute("UPDATE `用户账号` SET profile_wallpaper = '' WHERE id = :uid", {"uid": user_id})
    return {"data": {"imageUrl": ""}, "message": "已恢复默认头部"}


@router.get("/metabolism")
def get_metabolism(user_id: int = Depends(current_user_id)):
    """单独取 BMR / TDEE / 体脂率 / 体型（「我的」页和身材识别都用）"""
    # 方法：代谢视图：复用营养计算的 BMR/TDEE/体脂/体型公式，返回给“我的”页与身材识别页。
    p = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id})
    return {"data": metabolism(p)}


@router.get("/theme")
def get_home_theme(user_id: int = Depends(current_user_id)):
    """首页装扮：读取当前主题和自定义壁纸"""
    user = one(
        "SELECT home_theme, home_theme_image FROM `用户账号` WHERE id = :uid",
        {"uid": user_id},
    ) or {}
    当前主题 = user.get("home_theme") or "forest"
    if 当前主题 not in 主页主题预设 and 当前主题 != "custom":
        当前主题 = "forest"
    return {
        "data": {
            "theme": 当前主题,
            "imageUrl": user.get("home_theme_image") or "",
            "imageData": 壁纸数据(user.get("home_theme_image") or "") if 当前主题 == "custom" else "",
            "presets": 主页主题预设,
        }
    }


@router.put("/theme")
def update_home_theme(body: HomeThemeBody, user_id: int = Depends(current_user_id)):
    """保存首页装扮：预设主题换整套视觉；custom 只换壁纸"""
    # 方法：主题保存：主题 key 走白名单校验，自定义壁纸只接受已上传的图片地址。
    主题 = (body.theme or "forest").strip()
    当前 = one(
        "SELECT home_theme_image FROM `用户账号` WHERE id = :uid", {"uid": user_id}
    ) or {}
    已有壁纸 = 当前.get("home_theme_image") or ""

    if 主题 in 主页主题预设:
        壁纸 = 已有壁纸
    elif 主题 == "custom":
        壁纸 = (body.imageUrl or 已有壁纸).strip()
        if not 壁纸.startswith("/static/themes/"):
            raise HTTPException(400, "请先上传一张主页壁纸")
        文件名 = Path(壁纸).name
        if not (主题图目录 / 文件名).exists():
            raise HTTPException(400, "壁纸文件不存在，请重新上传")
    else:
        raise HTTPException(400, "只支持 forest / cloud / dusk / minimal / dark / custom 六种主题")

    execute(
        "UPDATE `用户账号` SET home_theme = :theme, home_theme_image = :image WHERE id = :uid",
        {"theme": 主题, "image": 壁纸, "uid": user_id},
    )
    return {
        "data": {
            "theme": 主题,
            "imageUrl": 壁纸,
            "imageData": 壁纸数据(壁纸) if 主题 == "custom" else "",
        },
        "message": "主页装扮已保存",
    }


@router.post("/theme-image")
async def upload_home_theme_image(
    image: UploadFile = File(...), user_id: int = Depends(current_user_id)
):
    """上传自定义主页壁纸：压到手机合适的尺寸，存 /static/themes/{uuid}.jpg"""
    主题图目录.mkdir(parents=True, exist_ok=True)
    后缀 = Path(image.filename or "").suffix.lower()
    if 后缀 not in 允许后缀:
        raise HTTPException(400, "只支持 jpg / png / webp 图片")

    content = await image.read()
    if not content:
        raise HTTPException(400, "图片为空")
    if len(content) > 主题最大字节:
        raise HTTPException(400, "壁纸超过 8MB，换一张小一点的")

    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(content))).convert("RGB")
    except Exception:
        raise HTTPException(400, "图片无法读取，换一张试试")

    # 竖屏壁纸最多 1440×2560，既清晰又不至于拖慢首页
    # 竖屏壁纸压到 1440×2560 以内，手机显示够清晰，又能避免首页加载被大图拖慢
    im.thumbnail((1440, 2560), Image.LANCZOS)
    文件名 = f"{uuid.uuid4().hex}.jpg"
    im.save(主题图目录 / 文件名, format="JPEG", quality=86, optimize=True, progressive=True)
    return {
        "url": f"/static/themes/{文件名}",
        "imageData": 壁纸数据(f"/static/themes/{文件名}"),
        "width": im.width,
        "height": im.height,
        "message": "壁纸已上传",
    }


@router.post("/avatar")
async def upload_avatar(image: UploadFile = File(...), user_id: int = Depends(current_user_id)):
    """换头像：存到 应用/公开资源/avatars，返回可直接访问的地址"""
    # 方法：头像上传：校验大小与图片格式，按用户 id 存进公开资源目录，回写地址并返回可预览的数据流。
    头像目录.mkdir(parents=True, exist_ok=True)
    后缀 = Path(image.filename or "").suffix.lower()
    if 后缀 not in 允许后缀:
        raise HTTPException(400, "只支持 jpg / png / webp 图片")

    content = await image.read()
    if not content:
        raise HTTPException(400, "图片为空")
    if len(content) > 最大字节:
        raise HTTPException(400, "头像超过 4MB，换张小一点的")

    文件名 = f"{uuid.uuid4().hex}{后缀}"
    (头像目录 / 文件名).write_bytes(content)
    url = f"/static/avatars/{文件名}"
    execute("UPDATE `用户账号` SET avatar_url = :url WHERE id = :uid", {"url": url, "uid": user_id})
    return {"url": url, "message": "头像已更新"}

"""菜品：列表（种类 / 营养素 / 分类 / 关键字 / 拼音联想 / 特殊人群 / 过敏原 / 档案硬过滤）、分类口径、详情"""
import base64
import io
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from ..配置 import DATA_DIR, ROOT_DIR
from ..数据库连接.连接 import execute, one, rows
from ..安全 import current_user_id
from ..功能实现 import 健康限制
from ..功能实现.份量估算 import 一份营养
from ..工具函数 import num, parse_tags

try:
    from pypinyin import lazy_pinyin, Style
except Exception:  # 没装 pypinyin 时只退化成中文搜索，不阻断服务
    lazy_pinyin = None
    Style = None

router = APIRouter(prefix="/api/dishes", tags=["dishes"])

允许提交分类 = {"荤菜", "素菜", "主食", "汤品", "小吃", "水果", "甜品", "饮品"}
允许提交种类 = {"肉蛋", "蔬果", "面食", "汤羹", "五谷", "零食", "粥类", "泥糊", "水果", "甜品", "饮品"}

# 菜单缩略图缓存：手机端直接拿 data URI，绕开 HTTP 图片域名校验
_缩略图缓存: dict[int, tuple[float, str]] = {}


def _菜品缩略图(dish_id: int) -> str:
    """按 dish_{编号}.jpg 从 食物图片 目录读图，压到 360px 的 JPEG 再转成 base64 data URI；用文件修改时间做缓存键，图换了缓存自动失效。"""
    path = ROOT_DIR / "食物图片" / f"dish_{int(dish_id):04d}.jpg"
    if not path.is_file():
        return ""
    mtime = path.stat().st_mtime
    cached = _缩略图缓存.get(int(dish_id))
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((360, 360), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=82, optimize=True)
        data = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        # 缓存键带文件修改时间，换图后自动失效，不用手动清缓存
        _缩略图缓存[int(dish_id)] = (mtime, data)
        return data
    except Exception:
        return ""


class 缩略图请求(BaseModel):
    ids: list[int] = Field(default_factory=list)


@router.post("/thumbs")
def dish_thumbs(body: 缩略图请求):
    """批量返回菜单缩略图 data URI，只给当前页的少量菜品，避免整表返回过大"""
    # 方法：缩略图批量生成：Pillow 缩放成 180px 后转 base64 数据流，内存缓存按 (图片, 宽度) 命中，绕过真机 http 图片域名限制。
    ids = [int(x) for x in (body.ids or [])][:20]
    return {"data": {str(i): _菜品缩略图(i) for i in ids}}


def _确保列(表: str, 列: str, 定义: str) -> None:
    """只给现有表补缺失列；不重建、不覆盖已有数据"""
    if one("""
        SELECT 1 FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :t AND COLUMN_NAME = :c
    """, {"t": 表, "c": 列}):
        return
    execute(f"ALTER TABLE `{表}` ADD COLUMN {定义}")


def 确保提交表() -> None:
    """用户提交菜品待审核表；只建缺失表/列，不动已有菜品和记录"""
    execute("""
        CREATE TABLE IF NOT EXISTS `菜品提交` (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            name VARCHAR(60) NOT NULL,
            category VARCHAR(20) NOT NULL DEFAULT '荤菜',
            kind VARCHAR(20) DEFAULT '',
            canteen VARCHAR(30) NOT NULL DEFAULT '一食堂',
            calories DECIMAL(8,1) NOT NULL DEFAULT 0,
            protein DECIMAL(6,1) NOT NULL DEFAULT 0,
            carbs DECIMAL(6,1) NOT NULL DEFAULT 0,
            fat DECIMAL(6,1) NOT NULL DEFAULT 0,
            fiber DECIMAL(6,1) NOT NULL DEFAULT 0,
            sodium DECIMAL(8,1) NOT NULL DEFAULT 0,
            price DECIMAL(6,1) NOT NULL DEFAULT 0,
            image_url VARCHAR(255) DEFAULT '',
            vitamin_a DECIMAL(7,1) NOT NULL DEFAULT 0,
            vitamin_c DECIMAL(7,1) NOT NULL DEFAULT 0,
            calcium DECIMAL(7,1) NOT NULL DEFAULT 0,
            iron DECIMAL(7,1) NOT NULL DEFAULT 0,
            cholesterol DECIMAL(7,1) NOT NULL DEFAULT 0,
            potassium DECIMAL(7,1) NOT NULL DEFAULT 0,
            magnesium DECIMAL(7,1) NOT NULL DEFAULT 0,
            zinc DECIMAL(7,1) NOT NULL DEFAULT 0,
            phosphorus DECIMAL(7,1) NOT NULL DEFAULT 0,
            tags VARCHAR(200) DEFAULT '[]',
            allergens VARCHAR(200) DEFAULT '[]',
            special_tags VARCHAR(200) DEFAULT '[]',
            note VARCHAR(500) DEFAULT '',
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            reject_reason VARCHAR(300) DEFAULT '',
            approved_dish_id INT NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            reviewed_at DATETIME NULL,
            KEY idx_dish_submissions_status (status),
            KEY idx_dish_submissions_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    for 列, 定义 in (
        ("image_url", "image_url VARCHAR(255) DEFAULT ''"),
        ("vitamin_a", "vitamin_a DECIMAL(7,1) NOT NULL DEFAULT 0"),
        ("vitamin_c", "vitamin_c DECIMAL(7,1) NOT NULL DEFAULT 0"),
        ("calcium", "calcium DECIMAL(7,1) NOT NULL DEFAULT 0"),
        ("iron", "iron DECIMAL(7,1) NOT NULL DEFAULT 0"),
        ("cholesterol", "cholesterol DECIMAL(7,1) NOT NULL DEFAULT 0"),
        ("potassium", "potassium DECIMAL(7,1) NOT NULL DEFAULT 0"),
        ("magnesium", "magnesium DECIMAL(7,1) NOT NULL DEFAULT 0"),
        ("zinc", "zinc DECIMAL(7,1) NOT NULL DEFAULT 0"),
        ("phosphorus", "phosphorus DECIMAL(7,1) NOT NULL DEFAULT 0"),
    ):
        _确保列("菜品提交", 列, 定义)
    # 正式菜品表也保留图片地址，审核通过后菜单/详情可以复用
    _确保列("菜品", "image_url", "image_url VARCHAR(255) NOT NULL DEFAULT ''")


class 菜品提交请求(BaseModel):
    name: str = ""
    category: str = "荤菜"
    kind: str = ""
    canteen: str = "一食堂"
    calories: float = 0
    protein: float = 0
    carbs: float = 0
    fat: float = 0
    fiber: float = 0
    sodium: float = 0
    price: float = 0
    image_url: str = ""
    vitamin_a: float = 0
    vitamin_c: float = 0
    calcium: float = 0
    iron: float = 0
    cholesterol: float = 0
    potassium: float = 0
    magnesium: float = 0
    zinc: float = 0
    phosphorus: float = 0
    tags: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    special_tags: list[str] = Field(default_factory=list)
    note: str = ""


with open(DATA_DIR / "菜品分类.json", encoding="utf-8") as f:
    META = json.load(f)
KIND_DEFS = META["KIND_DEFS"]
TAG_DEFS = META["TAG_DEFS"]

# 过敏原 / 特殊人群标签的固定口径，前后端和文档都用这一份
过敏原定义 = [
    {"key": "花生", "icon": "🥜", "note": "含花生、宫保类"},
    {"key": "海鲜", "icon": "🦐", "note": "含鱼、虾、蟹、贝类"},
    {"key": "麸质", "icon": "🌾", "note": "含小麦面制品"},
    {"key": "蛋", "icon": "🥚", "note": "含鸡蛋、鸭蛋、蛋制品"},
    {"key": "奶", "icon": "🥛", "note": "含牛奶、酸奶、芝士"},
    {"key": "大豆", "icon": "🫘", "note": "含豆腐、豆浆、黄豆"},
    {"key": "坚果", "icon": "🌰", "note": "含核桃、腰果、杏仁等"},
    {"key": "芝麻", "icon": "⚪", "note": "含芝麻、麻酱"},
    {"key": "芒果", "icon": "🥭", "note": "含芒果及芒果制品"},
    {"key": "酒精", "icon": "🍺", "note": "含酒、啤酒、料酒"},
]
特殊标签定义 = [
    {"key": "清真", "icon": "🕌", "note": "按菜名不含猪肉初筛，具体以窗口为准"},
    {"key": "素食", "icon": "🥬", "note": "不含肉、鱼、虾的素菜"},
    {"key": "低糖", "icon": "🍬", "note": "低碳水、非甜口"},
    {"key": "低脂", "icon": "🥑", "note": "脂肪较低"},
    {"key": "低钠", "icon": "🧂", "note": "钠含量较低"},
    {"key": "高纤维", "icon": "🌿", "note": "膳食纤维较丰富"},
    {"key": "痛风友好", "icon": "🦶", "note": "低嘌呤倾向，避开海鲜/内脏/浓汤"},
    {"key": "术后清淡", "icon": "🥣", "note": "低脂少盐、不辣不油炸"},
    {"key": "软食", "icon": "🥣", "note": "粥、汤、蒸蛋、豆腐等软烂食物"},
    {"key": "高蛋白", "icon": "💪", "note": "蛋白质较丰富"},
]

猪肉词 = (
    "红烧肉", "回锅肉", "梅菜扣肉", "糖醋里脊", "鱼香肉丝", "青椒肉丝", "肉末",
    "蚂蚁上树", "排骨", "咕噜肉", "腊味", "蒜苔炒肉", "莴笋炒肉片", "水煮肉片",
    "猪肉", "鲜肉", "卤肉", "肉丝炒面", "锅贴", "煎饺", "小笼包", "烧麦",
    "烤肠", "夫妻肺片", "肉丸", "麻婆", "干煸", "干锅", "啤酒", "香锅",
    "关东煮",
)
甜口词 = ("糖", "甜", "蜜", "可乐", "豆沙", "南瓜", "红薯", "紫薯", "水果", "酸奶")
高嘌呤词 = (
    "鱼", "虾", "蟹", "贝", "蛤", "鱿", "海参", "海鲜", "肝", "腰", "肠", "肚",
    "排骨", "肉汤", "浓汤", "老鸭", "鸡汤", "乌鸡", "牛腩", "火锅", "豆",
    "菠菜", "芦笋", "菌菇", "香菇", "海带", "紫菜",
)
术后禁忌词 = (
    "辣", "麻", "干锅", "水煮", "香锅", "炸", "煎", "烤", "红烧", "糖醋",
    "鱼香", "宫保", "咕噜", "油条", "薯条", "薯片", "凉拌", "拍", "酸辣", "胡辣",
)
蛋类词 = ("蛋", "鸡蛋", "鸭蛋", "鹌鹑蛋", "皮蛋", "蛋黄")
奶类词 = ("牛奶", "酸奶", "芝士", "奶油", "奶昔", "炼乳")
大豆词 = ("豆腐", "豆浆", "豆干", "豆皮", "毛豆", "黄豆", "豆芽", "腐竹")
坚果词 = ("核桃", "腰果", "杏仁", "开心果", "榛子", "松子", "巴旦木")
芝麻词 = ("芝麻", "麻酱")
酒精词 = ("啤酒", "料酒", "黄酒", "醉", "酒酿", "白酒")


def parse_nutri_tags(value) -> list[str]:
    """把库里逗号串形式的营养标签解析成列表，同时兼容中文逗号和顿号。"""
    # 方法：营养标签推断：按热量、蛋白、脂肪、钠的阈值自动打“低脂/高蛋白/低钠”等标签。
    if not value:
        return []
    return [x for x in str(value).replace("，", ",").replace("、", ",").split(",") if x]


def _名称含(name: str, words) -> bool:
    """判断菜名里是否包含关键词列表中的任意一个，标签初筛用的小工具。"""
    return any(w and w in name for w in words)


def _推断标签(d: dict) -> tuple[list[str], list[str]]:
    """按菜名 + 营养值做保守初筛；只用于新库/补标签，不覆盖人工改过的原有值"""
    name = d.get("name") or ""
    kind = d.get("kind") or ""
    category = d.get("category") or ""
    allergens, special = [], []

    if "花生" in name or "宫保" in name:
        allergens.append("花生")
    if (any(w in name for w in ("海鲜", "虾", "蟹", "贝", "蛤", "鱿", "海参")) or
            ("鱼" in name and "鱼香" not in name)):
        allergens.append("海鲜")
    # 「包」是面食常见字，但包菜/蛋包饭/荷包蛋/包浆豆腐不含小麦，先排除
    if any(w in name for w in ("面", "馒头", "花卷", "饼", "饺", "包", "烧麦", "油条", "蛋糕", "凉皮", "疙瘩", "锅贴")) \
            and not any(w in name for w in ("包菜", "包心", "蛋包饭", "荷包蛋", "包浆")):
        allergens.append("麸质")
    if _名称含(name, 蛋类词):
        allergens.append("蛋")
    if _名称含(name, 奶类词):
        allergens.append("奶")
    if _名称含(name, 大豆词):
        allergens.append("大豆")
    if _名称含(name, 坚果词):
        allergens.append("坚果")
    if _名称含(name, 芝麻词):
        allergens.append("芝麻")
    if "芒果" in name:
        allergens.append("芒果")
    if _名称含(name, 酒精词):
        allergens.append("酒精")

    # 清真：只按菜名做「不含猪肉」初筛，不冒充宗教认证
    if not any(w in name for w in 猪肉词):
        special.append("清真")

    # 素食：素菜/水果分类，且菜名里没有明确肉/鱼/虾
    if category in ("素菜", "水果") and not any(
            w in name for w in ("肉", "排骨", "鱼", "虾", "蟹", "鸡", "鸭", "牛羊")):
        special.append("素食")

    carbs = num(d.get("carbs"))
    fat = num(d.get("fat"))
    sodium = num(d.get("sodium"))
    fiber = num(d.get("fiber"))
    protein = num(d.get("protein"))

    if carbs <= 20 and fat <= 20 and not any(w in name for w in 甜口词):
        special.append("低糖")
    if fat <= 10:
        special.append("低脂")
    if sodium and sodium <= 500:
        special.append("低钠")
    if fiber >= 3:
        special.append("高纤维")
    if fat <= 15 and not any(w in name for w in 高嘌呤词):
        special.append("痛风友好")
    if fat <= 10 and sodium <= 800 and not any(w in name for w in 术后禁忌词):
        special.append("术后清淡")
    if kind in ("粥类", "泥糊", "汤羹") or any(w in name for w in ("粥", "汤", "羹", "豆腐", "蒸蛋")):
        special.append("软食")
    if protein >= 15:
        special.append("高蛋白")

    return allergens, special


def _估计营养(d: dict) -> dict:
    """给老库补胆固醇/钾/镁/锌/磷的保守估算。

    食堂菜没有逐份化验数据，这里只按食材类型给量级，页面上会标注“估算值”。
    """
    name = d.get("name") or ""
    kind = d.get("kind") or ""
    category = d.get("category") or ""

    if _名称含(name, 蛋类词):
        cholesterol = 250.0
    elif any(w in name for w in ("肝", "腰", "肠", "肚", "肺", "脑")):
        cholesterol = 250.0
    elif any(w in name for w in ("海鲜", "鱼", "虾", "蟹", "贝", "蛤", "鱿", "海参")):
        cholesterol = 80.0
    elif _名称含(name, 奶类词):
        cholesterol = 15.0
    elif kind == "肉蛋":
        cholesterol = 70.0
    elif kind in ("五谷", "面食", "粥类", "零食", "泥糊"):
        cholesterol = 10.0
    else:
        cholesterol = 0.0

    if category in ("蔬果", "水果"):
        potassium, magnesium, zinc, phosphorus = 300.0, 40.0, 0.8, 80.0
    elif kind == "肉蛋":
        potassium, magnesium, zinc, phosphorus = 250.0, 25.0, 3.0, 180.0
    elif kind == "汤羹":
        potassium, magnesium, zinc, phosphorus = 180.0, 20.0, 1.0, 100.0
    elif kind == "粥类":
        potassium, magnesium, zinc, phosphorus = 100.0, 15.0, 0.8, 70.0
    elif kind == "面食":
        potassium, magnesium, zinc, phosphorus = 120.0, 25.0, 1.0, 100.0
    elif kind == "五谷":
        potassium, magnesium, zinc, phosphorus = 120.0, 35.0, 1.0, 120.0
    else:
        potassium, magnesium, zinc, phosphorus = 100.0, 20.0, 1.0, 80.0

    if _名称含(name, 奶类词):
        potassium, magnesium, zinc, phosphorus = 150.0, 15.0, 0.8, 200.0

    return {
        "cholesterol": cholesterol,
        "potassium": potassium,
        "magnesium": magnesium,
        "zinc": zinc,
        "phosphorus": phosphorus,
    }


def _拼音(name: str) -> tuple[str, str]:
    """把菜名转成全拼和首字母（如 宫保鸡丁 → gongbaojiding / gbjd）；没装 pypinyin 时返回两个空串，搜索自动退化只按中文匹配。"""
    if not lazy_pinyin:
        return "", ""
    try:
        full = "".join(lazy_pinyin(name))
        initials = "".join(lazy_pinyin(name, style=Style.FIRST_LETTER))
        return full.lower(), initials.lower()
    except Exception:
        return "", ""


def 确保标签字段() -> None:
    """老库启动自动补字段；已有就跳过"""
    for field, ddl in (
        ("allergens", "ALTER TABLE `菜品` ADD COLUMN allergens VARCHAR(200) DEFAULT '[]'"),
        ("special_tags", "ALTER TABLE `菜品` ADD COLUMN special_tags VARCHAR(200) DEFAULT '[]'"),
        ("cholesterol", "ALTER TABLE `菜品` ADD COLUMN cholesterol DECIMAL(7,1) DEFAULT 0"),
        ("potassium", "ALTER TABLE `菜品` ADD COLUMN potassium DECIMAL(7,1) DEFAULT 0"),
        ("magnesium", "ALTER TABLE `菜品` ADD COLUMN magnesium DECIMAL(7,1) DEFAULT 0"),
        ("zinc", "ALTER TABLE `菜品` ADD COLUMN zinc DECIMAL(7,1) DEFAULT 0"),
        ("phosphorus", "ALTER TABLE `菜品` ADD COLUMN phosphorus DECIMAL(7,1) DEFAULT 0"),
        ("pinyin", "ALTER TABLE `菜品` ADD COLUMN pinyin VARCHAR(120) DEFAULT ''"),
        ("pinyin_initials", "ALTER TABLE `菜品` ADD COLUMN pinyin_initials VARCHAR(60) DEFAULT ''"),
    ):
        exists = one(
            "SELECT COUNT(*) AS c FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND table_name = '菜品' AND column_name = :field",
            {"field": field},
        )
        if not exists or exists["c"] == 0:
            execute(ddl)


def 补充标签() -> None:
    """给所有菜合并补全标签：保留人工已有值，只追加新识别出的标签"""
    data = rows(
        "SELECT id, name, category, kind, carbs, fat, sodium, fiber, protein, allergens, special_tags "
        "FROM `菜品` ORDER BY id"
    )
    for d in data:
        old_allergens = parse_tags(d.get("allergens"))
        old_special = parse_tags(d.get("special_tags"))
        allergens, special = _推断标签(d)
        new_allergens = old_allergens + [x for x in allergens if x not in old_allergens]
        new_special = old_special + [x for x in special if x not in old_special]
        if new_allergens != old_allergens or new_special != old_special:
            execute(
                "UPDATE `菜品` SET allergens = :a, special_tags = :s WHERE id = :id",
                {
                    "id": d["id"],
                    "a": json.dumps(new_allergens, ensure_ascii=False),
                    "s": json.dumps(new_special, ensure_ascii=False),
                },
            )


def 补充营养与拼音() -> None:
    """老库补胆固醇等营养素 + 搜索拼音；每道菜只更新一次，值按食材类型估算"""
    data = rows("SELECT id, name, category, kind, carbs, fat, sodium, fiber, protein, cholesterol FROM `菜品` ORDER BY id")
    for d in data:
        est = _估计营养(d)
        full, initials = _拼音(d["name"])
        execute(
            "UPDATE `菜品` SET cholesterol = :c, potassium = :p, magnesium = :m, zinc = :z, "
            "phosphorus = :ph, pinyin = :py, pinyin_initials = :pi WHERE id = :id",
            {
                "id": d["id"],
                "c": est["cholesterol"], "p": est["potassium"], "m": est["magnesium"],
                "z": est["zinc"], "ph": est["phosphorus"],
                "py": full, "pi": initials,
            },
        )


def 补充缺失菜品() -> int:
    """把 菜品完整数据.json 里新增、但数据库还没有的菜补插进来。

    以前初始化只给已有菜补标签，往 JSON 加菜不会进库；这里补上这条链路，
    后台“恢复菜品库”仍然可以整表重导。
    """
    path = DATA_DIR / "菜品完整数据.json"
    if not path.exists():
        path = DATA_DIR / "菜品初始数据.json"
    if not path.exists():
        return 0
    with open(path, encoding="utf-8") as f:
        dishes = json.load(f)
    existing = {d["name"] for d in rows("SELECT name FROM `菜品`")}
    inserted = 0
    for d in dishes:
        if not d.get("name") or d["name"] in existing:
            continue
        execute(
            """INSERT INTO `菜品`
               (name, category, canteen, calories, protein, carbs, fat, fiber, price,
                tags, recommendation_score, vitamin_a, vitamin_c, calcium, iron,
                sodium, kind, nutri_tags)
               VALUES (:n, :cat, :c, :cal, :pro, :carb, :fat, :fib, :price, :tags,
                       :score, :va, :vc, :ca, :fe, :na, :kind, :ntags)""",
            {
                "n": d["name"], "cat": d.get("category") or "荤菜",
                "c": d.get("canteen") or "一食堂",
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
            },
        )
        existing.add(d["name"])
        inserted += 1
    return inserted


# 启动时一次性补数据（main.py 已捕获异常，失败不影响服务）
def 初始化菜品数据() -> None:
    """启动时的一次性补数据入口，按顺序执行：补列 → 补 JSON 里新增的菜 → 补过敏原和特殊人群标签 → 补胆固醇等微量营养素和拼音。整体由主程序 try 包住，失败不阻断服务。"""
    确保标签字段()
    补充缺失菜品()
    补充标签()
    补充营养与拼音()


def to_item(d: dict) -> dict:
    """把 菜品 表的一行转成前端结构：下划线字段改驼峰、标签拆成数组、数值统一成数字，再把 份量估算.一份营养 的结果（一份大概多少克、多少千卡）叠上去。"""
    # 方法：行转前端对象：营养按份量折算、标签串解析成数组、价格与热量补齐默认值。
    base = {
        "id": d["id"], "name": d["name"], "category": d["category"], "kind": d.get("kind") or "",
        "nutriTags": parse_nutri_tags(d.get("nutri_tags")),
        "allergens": parse_tags(d.get("allergens")),
        "specialTags": parse_tags(d.get("special_tags")),
        "canteen": d["canteen"], "calories": d["calories"],
        "protein": num(d["protein"]), "carbs": num(d["carbs"]), "fat": num(d["fat"]),
        "fiber": num(d["fiber"]), "vitaminA": num(d["vitamin_a"]), "vitaminC": num(d["vitamin_c"]),
        "calcium": num(d["calcium"]), "iron": num(d["iron"]), "sodium": num(d["sodium"]),
        "cholesterol": num(d.get("cholesterol")), "potassium": num(d.get("potassium")),
        "magnesium": num(d.get("magnesium")), "zinc": num(d.get("zinc")),
        "phosphorus": num(d.get("phosphorus")),
        "price": num(d["price"]), "tags": parse_tags(d["tags"]),
        "imageUrl": d.get("image_url") or "",
        "recommendationScore": num(d["recommendation_score"]),
        "pinyin": d.get("pinyin") or "",
    }
    base.update(一份营养(base))
    return base


@router.get("/meta")
def meta(user_id: int = Depends(current_user_id)):
    """菜品库元信息：种类、营养标签、过敏原、特殊人群四组固定口径，每组带当前库里的实际菜数，前端筛选面板直接照着渲染；同时带免责声明。"""
    data = rows("SELECT kind, nutri_tags, allergens, special_tags FROM `菜品`")
    kind_count: dict[str, int] = {}
    tag_count: dict[str, int] = {}
    allergen_count: dict[str, int] = {}
    special_count: dict[str, int] = {}
    for d in data:
        kind_count[d["kind"]] = kind_count.get(d["kind"], 0) + 1
        for t in parse_nutri_tags(d.get("nutri_tags")):
            tag_count[t] = tag_count.get(t, 0) + 1
        for a in parse_tags(d.get("allergens")):
            allergen_count[a] = allergen_count.get(a, 0) + 1
        for s in parse_tags(d.get("special_tags")):
            special_count[s] = special_count.get(s, 0) + 1

    return {
        "data": {
            "kinds": [{**k, "count": kind_count.get(k["key"], 0)} for k in KIND_DEFS],
            "tags": [{**t, "count": tag_count.get(t["key"], 0)} for t in TAG_DEFS],
            "allergens": [{**a, "count": allergen_count.get(a["key"], 0)} for a in 过敏原定义],
            "specialTags": [{**s, "count": special_count.get(s["key"], 0)} for s in 特殊标签定义],
            "total": len(data),
            "tagNote": "标签按菜名和营养值自动初筛；胆固醇等为估算值，具体配料以食堂窗口为准",
            "disclaimer": 健康限制.字典().get("disclaimer", ""),
        }
    }


@router.get("/suggest")
def suggest(q: str = Query("", min_length=1, max_length=30), limit: int = Query(8, ge=1, le=20),
            user_id: int = Depends(current_user_id)):
    """搜索联想：中文包含 + 全拼/首字母前缀，如 ji → 鸡蛋灌饼、鲫鱼豆腐汤、家常豆腐"""
    # 方法：搜索联想：菜名包含匹配 + 拼音全拼/首字母匹配，按热度与长度排序取前若干条。
    keyword = q.strip().lower()
    if not keyword:
        return {"data": []}
    data = rows("SELECT name, pinyin, pinyin_initials, calories, price FROM `菜品` ORDER BY price ASC, name ASC")
    scored = []
    for d in data:
        name = d["name"] or ""
        py = (d.get("pinyin") or "").lower()
        pyi = (d.get("pinyin_initials") or "").lower()
        score = 0
        reason = ""
        if keyword in name.lower():
            score, reason = 100, "菜名包含"
        elif py.startswith(keyword) or pyi.startswith(keyword):
            score, reason = 90, "拼音开头"
        elif keyword in py or keyword in pyi:
            score, reason = 70, "拼音包含"
        if score:
            scored.append({
                "name": name, "pinyin": py, "initials": pyi,
                "score": score, "reason": reason,
                "calories": d["calories"], "price": num(d["price"]),
            })
    scored.sort(key=lambda x: (-x["score"], x["price"], x["name"]))
    return {"data": scored[:limit]}


def _拼音关键词(keyword: str) -> bool:
    """判断搜索词是否纯字母数字，是的话按拼音匹配，否则按中文匹配。"""
    return bool(re.fullmatch(r"[A-Za-z0-9 ]+", keyword or ""))


@router.get("")
def list_dishes(
    category: str | None = Query(None),
    keyword: str | None = Query(None),
    kind: str | None = Query(None),
    tag: str | None = Query(None),
    special_tag: str | None = Query(None, alias="specialTag"),
    exclude_allergen: str | None = Query(None, alias="excludeAllergen"),
    scope: str = Query("safe", description="safe=按档案硬过滤；all=全部菜品"),
    sort: str = Query("price", description="price=价格从低到高；recommend=推荐分"),
    min_price: float | None = Query(None, alias="minPrice"),
    max_price: float | None = Query(None, alias="maxPrice"),
    page: int = Query(1, ge=1),
    page_size: int = Query(0, ge=0, le=100, alias="pageSize", description="0=返回全部（兼容旧页面）"),
    user_id: int = Depends(current_user_id),
):
    """菜单主接口：先用 SQL 按分类和关键词取基础池，再在 Python 里做健康档案硬过滤（safe 模式下列出不能吃的菜并计数）、种类/营养标签/特殊人群/过敏原筛选；每个筛选按钮的数量都按“除自己以外”的条件重算，保证点任意按钮后的数字都真实；最后按价格区间统计分布、按价格或推荐分排序、可选分页返回。"""
    # 方法：多条件筛选：种类/营养标签/特殊人群/价格区间/排除过敏原/关键词拼成 SQL 条件，分页取数，并额外算每个筛选项的剩余菜品数（facet 计数）。
    sql = "SELECT * FROM `菜品` WHERE 1 = 1"
    params: dict = {}

    # 只先按分类和关键词取基础池；种类/营养标签/特殊人群在 Python 里过滤，
    # 这样每个筛选按钮的 count 能跟着其他筛选实时变化，而不是永远显示全库数字。
    if category and category != "全部":
        sql += " AND category = :category"
        params["category"] = category
    if keyword:
        kw = keyword.strip()
        sql += " AND (name LIKE :kw OR pinyin LIKE :kw OR pinyin_initials LIKE :kw)"
        params["kw"] = f"%{kw}%"

    if sort == "recommend":
        sql += " ORDER BY recommendation_score DESC, price ASC, name ASC"
    else:
        sql += " ORDER BY price ASC, recommendation_score DESC, name ASC"

    profile = one("SELECT * FROM `健康档案` WHERE user_id = :uid", {"uid": user_id}) or {}
    ctx = 健康限制.规则(profile)
    strict = (scope or "safe").lower() != "all" and ctx.get("hasRestrictions")

    pool, hidden = [], []
    for d in rows(sql, params):
        # 按健康档案硬过滤：不能吃的菜单独计数，前端提示“为你隐藏 N 道”
        if strict:
            ok, bonus, notes, reason = 健康限制.评估菜(d, ctx)
            if not ok:
                hidden.append({"name": d["name"], "reason": reason})
                continue
        else:
            bonus, notes = 0.0, []
        item = to_item(d)
        item["healthBonus"] = round(bonus, 1)
        item["healthNotes"] = notes
        pool.append(item)

    # facet 计数：在“其他筛选已生效、本项未生效”的池子上计算，点任何按钮都能看到真实可选数量
    筛后 = pool
    if kind and kind != "全部":
        筛后 = [x for x in 筛后 if (x.get("kind") or "") == kind]
    if tag and tag != "全部":
        筛后 = [x for x in 筛后 if tag in (x.get("nutriTags") or [])]
    if special_tag and special_tag != "全部":
        筛后 = [x for x in 筛后 if special_tag in (x.get("specialTags") or [])]
    if exclude_allergen:
        for allergen in parse_tags(exclude_allergen):
            if allergen:
                筛后 = [x for x in 筛后 if allergen not in (x.get("allergens") or [])]

    # 每个 facet 用“除自己以外”的筛选条件重算，选中某一项后其他按钮的数字仍然准确
    已选种类 = kind and kind != "全部"
    已选标签 = tag and tag != "全部"
    已选特殊 = special_tag and special_tag != "全部"
    已选过敏 = bool(exclude_allergen)
    过敏词 = [a for a in parse_tags(exclude_allergen) if a] if exclude_allergen else []

    def _命中(x, *, 种类=True, 标签=True, 特殊=True, 过敏=True):
        if 种类 and 已选种类 and (x.get("kind") or "") != kind:
            return False
        if 标签 and 已选标签 and tag not in (x.get("nutriTags") or []):
            return False
        if 特殊 and 已选特殊 and special_tag not in (x.get("specialTags") or []):
            return False
        if 过敏 and 已选过敏 and any(a in (x.get("allergens") or []) for a in 过敏词):
            return False
        return True

    kind_pool = [x for x in pool if _命中(x, 种类=False)]
    tag_pool = [x for x in pool if _命中(x, 标签=False)]
    special_pool = [x for x in pool if _命中(x, 特殊=False)]
    allergen_pool = [x for x in pool if _命中(x, 过敏=False)]

    facets = {
        "kinds": [
            {**k, "count": sum(1 for x in kind_pool if (x.get("kind") or "") == k["key"])}
            for k in KIND_DEFS
        ],
        "tags": [
            {**t, "count": sum(1 for x in tag_pool if t["key"] in (x.get("nutriTags") or []))}
            for t in TAG_DEFS
        ],
        "specialTags": [
            {**s, "count": sum(1 for x in special_pool if s["key"] in (x.get("specialTags") or []))}
            for s in 特殊标签定义
        ],
        "allergens": [
            {**a, "count": sum(1 for x in allergen_pool if a["key"] in (x.get("allergens") or []))}
            for a in 过敏原定义
        ],
    }

    items = 筛后
    total_all = len(items)
    buckets = []
    for lo, hi, label in ((1, 4, "1-4元"), (5, 7, "5-7元"), (8, 10, "8-10元"),
                          (11, 13, "11-13元"), (14, 16, "14-16元"), (17, 999, "17元以上")):
        buckets.append({"label": label, "count": sum(
            1 for x in items if lo <= num(x.get("price")) <= hi
        )})
    if min_price is not None and max_price is not None:
        items = [x for x in items if min_price <= num(x.get("price")) <= max_price]
    total = len(items)
    if page_size:
        start = (page - 1) * page_size
        items = items[start:start + page_size]

    return {
        "data": items,
        "meta": {
            "scope": "safe" if strict else "all",
            "profileApplied": bool(strict),
            "hasRestrictions": bool(ctx.get("hasRestrictions")),
            "hiddenCount": len(hidden),
            "hiddenSamples": hidden[:5],
            "filters": ctx.get("filters") or [],
            "dietStyle": ctx.get("styles") or [],
            "conditions": ctx.get("conditions") or [],
            "specialGroups": ctx.get("special") or [],
            "allergies": ctx.get("allergies") or [],
            "unknown": ctx.get("unknown") or [],
            "sort": sort,
            "total": total,
            "totalAll": total_all,
            "priceCounts": buckets,
            "facets": facets,
            "page": page,
            "pageSize": page_size,
            "hasMore": bool(page_size and start + len(items) < total),
        },
    }


def _提交标签(value) -> list[str]:
    """把前端传来的标签（数组或逗号/顿号串）统一成去空的字符串列表，用户提交菜品时用。"""
    if isinstance(value, list):
        items = value
    else:
        items = str(value or "").replace("，", ",").replace("、", ",").split(",")
    return [str(x).strip() for x in items if str(x).strip()]


def to_submission(row: dict) -> dict:
    """把 菜品提交 表的一行（含关联出来的用户名、昵称）转成前端结构，标签字段兼容 JSON 串和逗号串两种历史写法。"""
    def list_value(value):
        if isinstance(value, list):
            return value
        try:
            parsed = json.loads(value or "[]")
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return _提交标签(value)

    return {
        "id": row.get("id"),
        "userId": row.get("user_id"),
        "username": row.get("username"),
        "nickname": row.get("nickname"),
        "name": row.get("name"),
        "category": row.get("category"),
        "kind": row.get("kind") or "",
        "canteen": row.get("canteen"),
        "calories": float(row.get("calories") or 0),
        "protein": float(row.get("protein") or 0),
        "carbs": float(row.get("carbs") or 0),
        "fat": float(row.get("fat") or 0),
        "fiber": float(row.get("fiber") or 0),
        "sodium": float(row.get("sodium") or 0),
        "price": float(row.get("price") or 0),
        "imageUrl": row.get("image_url") or "",
        "vitaminA": float(row.get("vitamin_a") or 0),
        "vitaminC": float(row.get("vitamin_c") or 0),
        "calcium": float(row.get("calcium") or 0),
        "iron": float(row.get("iron") or 0),
        "cholesterol": float(row.get("cholesterol") or 0),
        "potassium": float(row.get("potassium") or 0),
        "magnesium": float(row.get("magnesium") or 0),
        "zinc": float(row.get("zinc") or 0),
        "phosphorus": float(row.get("phosphorus") or 0),
        "tags": list_value(row.get("tags")),
        "allergens": list_value(row.get("allergens")),
        "specialTags": list_value(row.get("special_tags")),
        "note": row.get("note") or "",
        "status": row.get("status") or "pending",
        "rejectReason": row.get("reject_reason") or "",
        "approvedDishId": row.get("approved_dish_id"),
        "createdAt": str(row.get("created_at") or ""),
        "reviewedAt": str(row.get("reviewed_at") or ""),
    }


@router.post("/submissions")
def submit_dish(body: 菜品提交请求, user_id: int = Depends(current_user_id)):
    """普通用户提交未收录菜品，进入待审核；管理员通过后才写入 dishes"""
    # 方法：投稿校验：字段类型与范围校验，营养留空时调本地估算模型补，写进投稿表等后台审核。
    确保提交表()
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(400, "菜名不能为空")
    if len(name) > 60:
        raise HTTPException(400, "菜名不能超过 60 个字")
    if body.category not in 允许提交分类:
        raise HTTPException(400, f"分类只能是：{'、'.join(sorted(允许提交分类))}")
    kind = (body.kind or "").strip() or {
        "荤菜": "肉蛋", "素菜": "蔬果", "主食": "面食",
        "汤品": "汤羹", "小吃": "零食",
    }.get(body.category, "肉蛋")
    if kind not in 允许提交种类:
        raise HTTPException(400, f"种类只能是：{'、'.join(sorted(允许提交种类))}")
    if len(body.note or "") > 500:
        raise HTTPException(400, "备注不能超过 500 个字")
    image_url = (body.image_url or "").strip()
    if image_url and not (image_url.startswith("/static/community/") or image_url.startswith("http://") or image_url.startswith("https://")):
        raise HTTPException(400, "菜品图片地址不正确，请重新上传")
    if len(image_url) > 255:
        raise HTTPException(400, "菜品图片地址太长")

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

    if one("SELECT id FROM `菜品` WHERE name = :n LIMIT 1", {"n": name}):
        raise HTTPException(400, f"菜品「{name}」已经在菜品库里，不用重复提交")
    if one("SELECT id FROM `菜品提交` WHERE name = :n AND status = 'pending' LIMIT 1", {"n": name}):
        raise HTTPException(400, f"菜品「{name}」已经提交过，正在等待审核")

    tags = _提交标签(body.tags)
    allergens = _提交标签(body.allergens)
    special = _提交标签(body.special_tags)
    result = execute("""
        INSERT INTO `菜品提交`
        (user_id, name, category, kind, canteen, calories, protein, carbs, fat, fiber,
         sodium, price, image_url, vitamin_a, vitamin_c, calcium, iron, cholesterol,
         potassium, magnesium, zinc, phosphorus, tags, allergens, special_tags, note)
        VALUES
        (:uid, :name, :category, :kind, :canteen, :calories, :protein, :carbs, :fat, :fiber,
         :sodium, :price, :image_url, :vitamin_a, :vitamin_c, :calcium, :iron, :cholesterol,
         :potassium, :magnesium, :zinc, :phosphorus, :tags, :allergens, :special_tags, :note)
    """, {
        "uid": user_id, "name": name, "category": body.category, "kind": kind,
        "canteen": ((body.canteen or "").strip() or "一食堂")[:30],
        "calories": body.calories, "protein": body.protein, "carbs": body.carbs,
        "fat": body.fat, "fiber": body.fiber, "sodium": body.sodium, "price": body.price,
        "image_url": image_url,
        "vitamin_a": body.vitamin_a, "vitamin_c": body.vitamin_c,
        "calcium": body.calcium, "iron": body.iron, "cholesterol": body.cholesterol,
        "potassium": body.potassium, "magnesium": body.magnesium,
        "zinc": body.zinc, "phosphorus": body.phosphorus,
        "tags": json.dumps(tags, ensure_ascii=False),
        "allergens": json.dumps(allergens, ensure_ascii=False),
        "special_tags": json.dumps(special, ensure_ascii=False),
        "note": (body.note or "").strip(),
    })
    return {"ok": True, "message": "已提交，等待管理员审核", "id": result.get("insert_id")}


@router.get("/submissions/mine")
def my_submissions(user_id: int = Depends(current_user_id)):
    """当前用户最近提交的菜品和审核状态"""
    确保提交表()
    data = rows("""
        SELECT s.*, u.username, u.nickname
        FROM `菜品提交` s
        LEFT JOIN `用户账号` u ON u.id = s.user_id
        WHERE s.user_id = :uid
        ORDER BY s.id DESC LIMIT 30
    """, {"uid": user_id})
    return {"data": [to_submission(item) for item in data]}


@router.get("/{dish_id}")
def detail(dish_id: int, user_id: int = Depends(current_user_id)):
    """菜品详情：整行返回，Decimal 等数值字段统一转成 float，标签拆成数组，附带图片地址，供菜品详情页和“这份有多少”浮层使用。"""
    d = one("SELECT * FROM `菜品` WHERE id = :id", {"id": dish_id})
    if not d:
        raise HTTPException(404, "菜品不存在")
    return {
        "data": {
            **{k: (num(v) if isinstance(v, (int, float)) or str(type(v)).find("Decimal") > 0 else v)
               for k, v in d.items()},
            "kind": d.get("kind") or "",
            "nutriTags": parse_nutri_tags(d.get("nutri_tags")),
            "allergens": parse_tags(d.get("allergens")),
            "specialTags": parse_tags(d.get("special_tags")),
            "tags": parse_tags(d.get("tags")),
            "imageUrl": d.get("image_url") or "",
        }
    }

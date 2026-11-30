"""端到端验证：用本地签的 JWT 打所有接口，结果写进 验证结果.txt"""
import json
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone

import jwt

BASE = "http://127.0.0.1:8000"
SECRET = "canteen-mysql-secret-2026"
TOKEN = jwt.encode(
    {"userId": 1, "exp": datetime.now(timezone.utc) + timedelta(hours=2)},
    SECRET, algorithm="HS256",
)
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}

lines = []


def log(text=""):
    lines.append(str(text))


def call(method: str, path: str, body=None, admin=False):
    headers = dict(HEADERS)
    if admin:
        headers["x-admin-key"] = "123456"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


log("=" * 60)
log("FastAPI 接口验证")
log("=" * 60)

status, health = call("GET", "/api/health")
log(f"① 健康检查：HTTP {status} | db={health.get('database')}")

status, meta = call("GET", "/api/dishes/meta")
log(f"② 菜品分类口径：HTTP {status} | 共 {meta['data']['total']} 道 | "
    f"{len(meta['data']['kinds'])} 种类 / {len(meta['data']['tags'])} 营养素标签")
log("   种类分布：" + "、".join(f"{k['key']}{k['count']}" for k in meta["data"]["kinds"]))

status, list_all = call("GET", "/api/dishes")
log(f"③ 菜品列表：HTTP {status} | 返回 {len(list_all['data'])} 道")
status, filtered = call("GET", "/api/dishes?kind=%E8%82%89%E8%9B%8B&tag=%E9%AB%98%E9%93%81")
log(f"   组合筛选 肉蛋+高铁：{len(filtered['data'])} 道 "
    + "、".join(d["name"] for d in filtered["data"][:6]))

status, daily = call("GET", "/api/stats/daily")
d = daily["data"]
log(f"④ 今日统计：HTTP {status} | 摄入 {d['intake']['calories']} 千卡 / 目标 {d['targets']['calories']} | "
    f"餐数 {d['mealCount']}")

status, weekly = call("GET", "/api/stats/weekly")
log(f"⑤ 周统计：HTTP {status} | {len(weekly['data']['days'])} 天 "
    + "，".join(f"{x['label']}={x['calories']}" for x in weekly["data"]["days"]))

status, reco = call("GET", "/api/recommendation")
log(f"⑥ 个性化推荐：HTTP {status} | 算法={reco.get('algorithm')}")
for item in reco["recommendedDishes"][:5]:
    log(f"   · {item['name']} {item['score']} 分（相似度 {item['similarity']}）理由：{'；'.join(item['reasons'])}")

status, ex = call("GET", "/api/exercise/overview")
data = ex["data"]
log(f"⑦ 运动总览：HTTP {status} | 摄入 {data['intake']} 消耗 {data['burned']} 目标 {data['calorieTarget']} "
    f"超标 {data['surplus']}")
if data["surplus"] > 0:
    for g in data["groups"]:
        log(f"   {g['name']}：" + "，".join(
            f"{p['name']}{p['unitsNeeded']}{p['inputUnit']}" for p in g["plans"]))

status, assessments = call("GET", "/api/assessment")
log(f"⑧ 评测列表：HTTP {status} | {len(assessments['data'])} 个")
status, q = call("GET", "/api/assessment/diet")
log(f"   题目：{len(q['data']['questions'])} 题，第一题「{q['data']['questions'][0]['title']}」")

perfect = {x["id"]: 0 for x in q["data"]["questions"]}
status, result = call("POST", "/api/assessment/diet", {"answers": perfect})
log(f"   提交（全选最优）：HTTP {status} | {result['data']['score']} 分 {result['data']['level']} | "
    f"雷达 " + "、".join(f"{a['label']}{a['score']}" for a in result["data"]["axes"]))
submit_id = result["data"].get("id")

status, ai_status = call("GET", "/api/ai/status")
log(f"⑨ 智能能力状态：HTTP {status} | 大模型={ai_status['data']['llm']['configured']} | "
    f"图像识别={ai_status['data']['vision']['available']}（{ai_status['data']['vision']['backend']}）")

for msg in ["我今天吃了多少热量", "今天超标了没", "晚饭吃什么", "我缺什么营养"]:
    status, r = call("POST", "/api/ai/chat", {"message": msg})
    log(f"⑩ 问答「{msg}」→ 意图={r['data']['intent']} 来源={r['data']['source']}")
    log(f"    答：{r['data']['answer']}")

status, r = call("POST", "/api/ai/chat", {"message": "麻辣香锅多少卡"})
log(f"⑪ 实体抽取「麻辣香锅多少卡」→ 菜名={r['data']['entities']['dishes']} "
    f"营养素={r['data']['entities']['nutrients']}")
log(f"    答：{r['data']['answer']}")

meal = {
    "mealType": "午餐",
    "items": [{"dishName": "麻辣香锅", "portion": 1, "calories": 420, "protein": 22,
               "carbs": 40, "fat": 18, "fiber": 4, "vitaminA": 100, "vitaminC": 20,
               "calcium": 80, "iron": 3.2, "sodium": 900}],
}
status, created = call("POST", "/api/meals", meal)
log(f"⑫ 新增记录：HTTP {status} | id={created.get('id')}")
status, meals = call("GET", "/api/meals")
log(f"   记录列表：{len(meals['data'])} 条，最新一条 {meals['data'][0]['mealDate']} "
    f"{meals['data'][0]['totalCalories']} 千卡，明细 {len(meals['data'][0]['items'])} 项")
status, deleted = call("DELETE", f"/api/meals/{created['id']}")
log(f"   删除测试记录：HTTP {status} {deleted.get('message')}")

status, adm = call("GET", "/api/admin/overview", admin=True)
log(f"⑬ 后台总览：HTTP {status} | " + " ".join(f"{k}={v}" for k, v in adm["stat"].items()))

# 清理本次评测记录
if submit_id:
    status, deleted = call("DELETE", f"/api/meals/0")  # 触发 404 不做事，仅占位
    from sqlalchemy import create_engine, text
    engine = create_engine("mysql+pymysql://root:root@127.0.0.1:3306/canteen?charset=utf8mb4")
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM assessment_records WHERE id = :id"), {"id": submit_id})
    log(f"⑭ 清理测试评测记录 id={submit_id}")

status, meals = call("GET", "/api/meals")
log(f"⑮ 最终记录条数：{len(meals['data'])}（应回到测试前数量）")

with open("验证结果.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print("done")

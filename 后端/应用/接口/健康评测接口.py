"""健康评测：列表 / 题目 / 提交 / 历史"""
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..数据库连接.连接 import execute, one, rows
from ..安全 import current_user_id
from ..功能实现.健康评测 import ASSESSMENT_MAP, ASSESSMENTS, grade
from ..工具函数 import date_of

router = APIRouter(prefix="/api/assessment", tags=["assessment"])


class AnswerBody(BaseModel):
    answers: dict = {}


@router.get("")
def list_assessments(user_id: int = Depends(current_user_id)):
    """评测列表：把 功能实现/健康评测.ASSESSMENTS 里的题库元信息（名称、副标题、图标、题数、预计分钟）逐个下发，同时统计每个评测有多少人做过、以及当前用户最近一次的成绩。"""
    counts = rows("SELECT assessment_key, COUNT(DISTINCT user_id) AS people FROM `健康评测` GROUP BY assessment_key")
    people = {c["assessment_key"]: c["people"] for c in counts}

    mine = rows("""
        SELECT a.* FROM `健康评测` a
        INNER JOIN (
          SELECT assessment_key, MAX(id) AS max_id FROM `健康评测` WHERE user_id = :uid
          GROUP BY assessment_key
        ) t ON a.id = t.max_id
        WHERE a.user_id = :uid
    """, {"uid": user_id})
    mine_map = {
        m["assessment_key"]: {"score": m["score"], "level": m["level"], "date": date_of(m["created_at"]), "id": m["id"]}
        for m in mine
    }

    return {
        "data": [
            {
                "key": a["key"], "name": a["name"], "subtitle": a["subtitle"], "icon": a["icon"],
                "color": a["color"], "minutes": a["minutes"], "questionCount": len(a["questions"]),
                "people": people.get(a["key"], 0), "latest": mine_map.get(a["key"]),
            }
            for a in ASSESSMENTS
        ]
    }


@router.get("/{key}")
def questions(key: str, user_id: int = Depends(current_user_id)):
    """取某个评测的题目：返回题干和选项（选项只给序号和文案，不带分值），并带出当前用户上次的成绩，方便页面上显示“上次 82 分”。"""
    a = ASSESSMENT_MAP.get(key)
    if not a:
        raise HTTPException(404, "评测不存在")

    mine = rows(
        "SELECT * FROM `健康评测` WHERE user_id = :uid AND assessment_key = :k ORDER BY id DESC LIMIT 1",
        {"uid": user_id, "k": key},
    )
    return {
        "data": {
            "key": a["key"], "name": a["name"], "subtitle": a["subtitle"], "icon": a["icon"],
            "color": a["color"], "minutes": a["minutes"],
            "questions": [
                {"id": q["id"], "title": q["title"],
                 "options": [{"index": i, "label": o["label"]} for i, o in enumerate(q["options"])]}
                for q in a["questions"]
            ],
            "latest": ({"score": mine[0]["score"], "level": mine[0]["level"], "date": date_of(mine[0]["created_at"])}
                       if mine else None),
        }
    }


@router.post("/{key}")
def submit(key: str, body: AnswerBody, user_id: int = Depends(current_user_id)):
    """提交答卷：用 健康评测.grade 按题库分值算分和等级，把原始答案以 JSON 存进 健康评测 表留痕，返回分数、等级和建议。"""
    a = ASSESSMENT_MAP.get(key)
    if not a:
        raise HTTPException(404, "评测不存在")
    if not body.answers:
        raise HTTPException(400, "请先完成答题")

    try:
        result = grade(a, body.answers)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    record = execute(
        "INSERT INTO `健康评测` (user_id, assessment_key, score, level, answers) "
        "VALUES (:uid, :k, :s, :l, :ans)",
        {"uid": user_id, "k": key, "s": result["score"], "l": result["level"],
         "ans": json.dumps(body.answers, ensure_ascii=False)},
    )
    result["id"] = record["insert_id"]
    result["date"] = date_of(__import__("datetime").date.today())
    return {"data": result, "message": f"测评完成：{result['score']} 分（{result['level']}）"}


@router.get("/{key}/history")
def history(key: str, user_id: int = Depends(current_user_id)):
    """某个评测的历史成绩：最近 20 次，用于折线图看自己的变化趋势。"""
    data = rows(
        "SELECT id, score, level, created_at FROM `健康评测` "
        "WHERE user_id = :uid AND assessment_key = :k ORDER BY id DESC LIMIT 20",
        {"uid": user_id, "k": key},
    )
    return {"data": [{"id": r["id"], "score": r["score"], "level": r["level"], "date": date_of(r["created_at"])} for r in data]}

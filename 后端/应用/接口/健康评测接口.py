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
    counts = rows("SELECT assessment_key, COUNT(DISTINCT user_id) AS people FROM assessment_records GROUP BY assessment_key")
    people = {c["assessment_key"]: c["people"] for c in counts}

    mine = rows("""
        SELECT a.* FROM assessment_records a
        INNER JOIN (
          SELECT assessment_key, MAX(id) AS max_id FROM assessment_records WHERE user_id = :uid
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
    a = ASSESSMENT_MAP.get(key)
    if not a:
        raise HTTPException(404, "评测不存在")

    mine = rows(
        "SELECT * FROM assessment_records WHERE user_id = :uid AND assessment_key = :k ORDER BY id DESC LIMIT 1",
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
        "INSERT INTO assessment_records (user_id, assessment_key, score, level, answers) "
        "VALUES (:uid, :k, :s, :l, :ans)",
        {"uid": user_id, "k": key, "s": result["score"], "l": result["level"],
         "ans": json.dumps(body.answers, ensure_ascii=False)},
    )
    result["id"] = record["insert_id"]
    result["date"] = date_of(__import__("datetime").date.today())
    return {"data": result, "message": f"测评完成：{result['score']} 分（{result['level']}）"}


@router.get("/{key}/history")
def history(key: str, user_id: int = Depends(current_user_id)):
    data = rows(
        "SELECT id, score, level, created_at FROM assessment_records "
        "WHERE user_id = :uid AND assessment_key = :k ORDER BY id DESC LIMIT 20",
        {"uid": user_id, "k": key},
    )
    return {"data": [{"id": r["id"], "score": r["score"], "level": r["level"], "date": date_of(r["created_at"])} for r in data]}

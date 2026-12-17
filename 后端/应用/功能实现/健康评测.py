"""健康评测：题库从 健康评测记录.json 读取（与小程序端同一份口径）"""
import json

from ..配置 import DATA_DIR

with open(DATA_DIR / "健康评测记录.json", encoding="utf-8") as f:
    ASSESSMENTS: list[dict] = json.load(f)

ASSESSMENT_MAP = {a["key"]: a for a in ASSESSMENTS}


def level_of(score: float) -> dict:
    """分数转等级：按 60/75/85/95 等分档给出等级名、颜色和一句评价，前端结果页的进度条配色用它。"""
    # 方法：分数分档：按 60/75/85/95 阈值给等级名与配色。
    if score >= 85:
        return {"level": "优秀", "type": "great"}
    if score >= 70:
        return {"level": "良好", "type": "good"}
    if score >= 60:
        return {"level": "一般", "type": "fair"}
    return {"level": "需改善", "type": "poor"}


def risk_of(score: float) -> dict:
    """分数转风险区间：低分提示要重点关注，高分提示保持，给出风险标签供结果页顶部说明。"""
    if score >= 80:
        return {"level": "低", "type": "low"}
    if score >= 60:
        return {"level": "中等", "type": "mid"}
    return {"level": "高", "type": "high"}


def advice_of(assessment: dict, score: float) -> str:
    """按评测类型和得分生成建议文案，把该评测里得分最低的维度挑出来重点说。"""
    t = level_of(score)["type"]
    key = {"great": "excellent", "good": "good", "fair": "fair", "poor": "poor"}[t]
    return assessment.get("advice", {}).get(key, "")


def compute_axes(assessment: dict, answers: dict) -> list[dict]:
    """按每道题的分值算五个维度，得到 0~100 分和风险等级"""
    # 方法：五维得分：同一维度的题目得分取均值归一化到 0~100，画雷达图用。
    axes = []
    for axis in assessment["radar"]:
        total = 0.0
        for qid in axis["qids"]:
            q = next(x for x in assessment["questions"] if x["id"] == qid)
            idx = int(answers.get(qid, 0) or 0)
            if 0 <= idx < len(q["options"]):
                total += float(q["options"][idx]["value"])
        score = round(total / len(axis["qids"]) * 100)
        risk = risk_of(score)
        axes.append({
            "key": axis["key"], "label": axis["label"], "score": score,
            "level": risk["level"], "levelType": risk["type"], "tip": axis["tip"],
        })
    return axes


def grade(assessment: dict, answers: dict) -> dict:
    """提交答卷：校验完整性 → 总分 → 等级 → 建议 → 雷达 → 问题清单"""
    # 方法：总分评级：各维度加权求总分后套等级表。
    questions = assessment["questions"]
    for i, q in enumerate(questions):
        idx = answers.get(q["id"])
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            raise ValueError(f"第 {i + 1} 题还没有作答")
        if idx < 0 or idx >= len(q["options"]):
            raise ValueError(f"第 {i + 1} 题还没有作答")

    total = sum(float(q["options"][int(answers[q["id"]])]["value"]) for q in questions)
    score = round(total / len(questions) * 100)
    level = level_of(score)["level"]
    axes = compute_axes(assessment, answers)
    problems = [
        {"label": a["label"], "score": a["score"], "level": a["level"], "levelType": a["levelType"], "tip": a["tip"]}
        for a in sorted([x for x in axes if x["score"] < 85], key=lambda x: x["score"])
    ]

    return {
        "key": assessment["key"], "name": assessment["name"], "score": score,
        "level": level, "advice": advice_of(assessment, score),
        "axes": axes, "problems": problems,
    }

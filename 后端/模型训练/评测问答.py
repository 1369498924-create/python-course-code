"""评测本地智能问答：逐条调用当前 llama.cpp，检查回答是否包含必须的事实。

用法：python 评测问答.py [输出文件名]
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BACKEND = Path(r"C:\Users\方越\PycharmProjects3\后端")
sys.path.insert(0, str(BACKEND))
from dotenv import load_dotenv  # noqa: E402
load_dotenv(BACKEND / ".env")

from 应用.功能实现 import 大模型问答  # noqa: E402

EVAL = Path(r"D:\本地大模型\models\qa\qa_eval.jsonl")


def main():
    out_name = sys.argv[1] if len(sys.argv) > 1 else "eval_baseline.json"
    items = [json.loads(x) for x in EVAL.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows, total_ms = [], 0.0
    for i, item in enumerate(items, 1):
        started = time.time()
        answer = 大模型问答.chat(item["question"], item["facts"],
                              required=[[m] for m in item["must"]])
        elapsed = (time.time() - started) * 1000
        total_ms += elapsed
        answer = answer or ""
        hit = [m for m in item["must"] if 大模型问答._hit(answer, m)]
        ok = len(hit) == len(item["must"]) and bool(answer)
        rows.append({"category": item["category"], "question": item["question"],
                     "must": item["must"], "hit": hit, "ok": ok,
                     "elapsedMs": round(elapsed), "answer": answer[:260]})
        print(f"[{i}/{len(items)}] {'OK' if ok else 'MISS'} {item['category']} {item['question']} "
              f"{round(elapsed)}ms", flush=True)
    categories = {}
    for r in rows:
        c = categories.setdefault(r["category"], {"n": 0, "ok": 0})
        c["n"] += 1
        c["ok"] += int(r["ok"])
    metrics = {
        "total": len(rows), "ok": sum(r["ok"] for r in rows),
        "accuracy": round(sum(r["ok"] for r in rows) / max(len(rows), 1), 4),
        "avgMs": round(total_ms / max(len(rows), 1)),
        "byCategory": {k: {"n": v["n"], "ok": v["ok"],
                          "accuracy": round(v["ok"] / v["n"], 4)} for k, v in categories.items()},
        "details": rows,
    }
    out = EVAL.parent / out_name
    out.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n准确率 {metrics['accuracy']:.1%} ({metrics['ok']}/{metrics['total']})，"
          f"平均 {metrics['avgMs']}ms，结果 {out}")


if __name__ == "__main__":
    main()

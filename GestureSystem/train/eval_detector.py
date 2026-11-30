# -*- coding: utf-8 -*-
"""
eval_detector.py
================
用 YOLOv5 官方 val.py 在测试集上评估最佳权重，并把控制台输出的指标与速度
解析成 runs/det_real/test_metrics.json，供实验报告直接引用。

用法：
    python train/eval_detector.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
YOLO_REPO = Path(r"C:\Users\方越\Desktop\智能设计与开发课堂代码\yolov5\yolov5")
WEIGHTS = Path(r"C:\hand_ds\runs2\train\det_real\weights\best.pt")
DATA = Path(r"C:\hand_ds\hand_real.yaml")
OUT = PROJECT_ROOT / "runs" / "det_real" / "test_metrics.json"


def main() -> None:
    if not WEIGHTS.is_file():
        raise FileNotFoundError(f"未找到检测权重：{WEIGHTS}")

    cmd = [sys.executable, "val.py", "--data", str(DATA), "--weights", str(WEIGHTS),
           "--imgsz", "480", "--task", "test", "--batch-size", "16", "--device", "0",
           "--project", r"C:\hand_ds\runs2\val", "--name", "det_real_test", "--exist-ok"]
    print("执行：", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, cwd=str(YOLO_REPO), capture_output=True, text=True,
                          encoding="utf-8", errors="ignore")
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    print(out[-2500:], flush=True)

    # 解析 “all  828  2038  P  R  mAP50  mAP50-95” 这一行
    metrics = {}
    m = re.search(r"^\s*all\s+(\d+)\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
                  out, re.MULTILINE)
    if m:
        metrics = {
            "images": int(m.group(1)),
            "instances": int(m.group(2)),
            "precision": float(m.group(3)),
            "recall": float(m.group(4)),
            "map50": float(m.group(5)),
            "map5095": float(m.group(6)),
        }
    s = re.search(r"Speed:\s*([\d.]+)ms pre-process,\s*([\d.]+)ms inference,\s*"
                  r"([\d.]+)ms NMS", out)
    if s:
        metrics.update({"pre_ms": float(s.group(1)), "inf_ms": float(s.group(2)),
                        "nms_ms": float(s.group(3))})

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print("测试集指标已保存：", OUT, metrics, flush=True)


if __name__ == "__main__":
    main()

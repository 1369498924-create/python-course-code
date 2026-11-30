# -*- coding: utf-8 -*-
"""
demo_cli.py
===========
无界面的命令行演示/评测入口（便于批量跑数据、生成报告用的统计结果，也方便服务器部署）。

三种用法：
    # 1) 图片文件夹（可带 0-9 分类子目录，自动统计端到端准确率）
    python demo_cli.py --source folder --path "D:\\data\\GestureAll\\test" --eval

    # 2) 本地视频：逐帧识别并把结果写成视频/截图
    python demo_cli.py --source video --path demo_videos/demo_gesture.mp4 --save-video

    # 3) 摄像头：实时打印识别结果（按 q 退出）
    python demo_cli.py --source camera
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import load_config                     # noqa: E402
from core.image_utils import imwrite_unicode                 # noqa: E402
from core.pipeline import GesturePipeline                    # noqa: E402
from utils.drawing import draw_result                        # noqa: E402
from utils.logger import get_logger, setup_logging           # noqa: E402
from video.source import (CameraSource, ImageFolderSource,   # noqa: E402
                          VideoFileSource)


def build_source(args, cfg):
    """按命令行参数创建视频源。"""
    if args.source == "camera":
        return CameraSource(cfg.video.camera_index, cfg.video.width, cfg.video.height,
                            cfg.video.frame_skip)
    if args.source == "video":
        return VideoFileSource(args.path or cfg.video.video_path,
                               cfg.video.frame_skip, loop=False)
    if args.source == "folder":
        return ImageFolderSource(args.path or cfg.video.folder_path,
                                 cfg.video.frame_skip, loop=False)
    raise ValueError(args.source)


def main() -> None:
    ap = argparse.ArgumentParser(description="手势识别系统命令行演示/评测")
    ap.add_argument("--source", choices=["folder", "video", "camera"], default="folder")
    ap.add_argument("--path", default=None, help="文件夹或视频路径")
    ap.add_argument("--limit", type=int, default=0, help="最多处理多少帧（0 表示不限）")
    ap.add_argument("--eval", action="store_true", help="按子目录标签统计端到端准确率")
    ap.add_argument("--save-dir", default=str(PROJECT_ROOT / "runs" / "cli_demo"),
                    help="标注结果保存目录")
    ap.add_argument("--save-video", action="store_true", help="把标注结果保存为视频")
    ap.add_argument("--save-every", type=int, default=1, help="每隔多少帧保存一张标注图")
    args = ap.parse_args()

    cfg = load_config()
    setup_logging(cfg.logging, PROJECT_ROOT, console=True)
    log = get_logger("cli")

    pipeline = GesturePipeline(cfg)
    src = build_source(args, cfg)
    out_dir = Path(args.save_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    writer = None
    rows = []
    total, correct, has_label = 0, 0, 0
    t_start = time.time()

    while True:
        ok, frame, name = src.read()
        if not ok:
            break
        if args.limit and total >= args.limit:
            break

        result = pipeline.run(frame)
        annotated = draw_result(frame, result, 0.0, name, cfg.pipeline.multi_hand)

        if args.save_video:
            if writer is None:
                vpath = out_dir / "annotated_result.mp4"
                writer = cv2.VideoWriter(str(vpath), cv2.VideoWriter_fourcc(*"mp4v"),
                                         25, (annotated.shape[1], annotated.shape[0]))
            if annotated.shape[1] % 2 == 0 and annotated.shape[0] % 2 == 0:
                writer.write(annotated)
        elif total % max(1, args.save_every) == 0:
            imwrite_unicode(out_dir / f"{total:05d}_{name.replace('/', '_')}.jpg", annotated,
                            [int(cv2.IMWRITE_JPEG_QUALITY), 92])

        # 真值来源：① 图片所在目录名是数字（数据集按 0-9 分子目录）；② 文件名以「数字_」开头
        gt = ""
        if isinstance(src, ImageFolderSource):
            gt = Path(name.split("[")[0].strip()).parent.name
        if not gt.isdigit():
            stem = Path(name.split("[")[0].strip()).name
            gt = stem.split("_")[0] if "_" in stem else ""
        if gt.isdigit():
            has_label += 1
            correct += int(result.primary == gt)

        rows.append({"frame": total, "name": name, "gt": gt,
                     "digits": "|".join(result.digits),
                     "primary": result.primary,
                     "sum": result.sum_text,
                     "det_ms": round(result.detect_ms, 2),
                     "cls_ms": round(result.classify_ms, 2)})
        total += 1
        if total % 20 == 0:
            log.info("已处理 %d 帧，当前 %s", total, result.primary)

    if writer is not None:
        writer.release()
    src.release()

    elapsed = time.time() - t_start
    summary = {
        "source": args.source,
        "frames": total,
        "elapsed_s": round(elapsed, 2),
        "avg_fps": round(total / elapsed, 2) if elapsed else 0,
        "avg_det_ms": round(float(np.mean([r["det_ms"] for r in rows])), 2) if rows else 0,
        "avg_cls_ms": round(float(np.mean([r["cls_ms"] for r in rows])), 2) if rows else 0,
        "labeled_frames": has_label,
        "end_to_end_acc": round(correct / has_label, 4) if has_label else None,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    with open(out_dir / "results.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["frame"])
        w.writeheader()
        w.writerows(rows)

    log.info("完成：%d 帧，用时 %.1fs（%.2f fps）", total, elapsed, summary["avg_fps"])
    if summary["end_to_end_acc"] is not None:
        log.info("端到端识别准确率：%.2f%%（%d/%d）",
                 summary["end_to_end_acc"] * 100, correct, has_label)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

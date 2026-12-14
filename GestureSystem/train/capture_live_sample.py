# -*- coding: utf-8 -*-
"""
capture_live_sample.py
======================
坐下、用你平时实际的距离和坐姿，按提示依次比 0~9，程序自动连拍并存盘。
全程约 40 秒。采完会当场打印「每类比对结果」，并把原始帧存到
C:\\hand_ds\\gesture_cam_live\\{0..9}，供后续分析 / 再训练。

用法：
    python train/capture_live_sample.py
    python train/capture_live_sample.py --per-class 8 --camera 0
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np

OUT_ROOT = Path(r"C:\hand_ds\gesture_cam_live")


def draw_center(img: np.ndarray, text: str, scale: float = 1.4,
                color=(0, 255, 255)) -> None:
    h, w = img.shape[:2]
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 3)
    cv2.putText(img, text, ((w - tw) // 2, (h + th) // 2),
                cv2.FONT_HERSHEY_SIMPLEX, scale, color, 3, cv2.LINE_AA)


def main() -> None:
    ap = argparse.ArgumentParser(description="采集真实使用距离下的手势样本")
    ap.add_argument("--per-class", type=int, default=6)
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--width", type=int, default=960)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--digits", default="0123456789")
    ap.add_argument("--prep", type=float, default=1.8, help="每个数字的准备时间（秒）")
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(args.camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        raise SystemExit("摄像头打开失败")

    # 预热，丢掉前几帧自动曝光的过渡
    for _ in range(20):
        cap.read()

    total = 0
    for d in list(args.digits):
        out_dir = OUT_ROOT / d
        out_dir.mkdir(parents=True, exist_ok=True)
        for old in out_dir.glob("*.jpg"):
            old.unlink()

        t_end = time.time() + args.prep
        while time.time() < t_end:
            ok, frame = cap.read()
            if not ok:
                break
            left = max(0.0, t_end - time.time())
            draw_center(frame, f"请比 {d}   {left:.1f}s", 1.6)
            cv2.imshow("capture", frame)
            if cv2.waitKey(1) & 0xFF == 27:
                cap.release(); cv2.destroyAllWindows(); return

        n = 0
        while n < args.per_class:
            ok, frame = cap.read()
            if not ok:
                break
            cv2.imwrite(str(out_dir / f"live_{d}_{n:02d}.jpg"), frame,
                        [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            draw_center(frame, f"拍摄中 {d}  {n + 1}/{args.per_class}", 1.2, (0, 255, 0))
            cv2.imshow("capture", frame)
            cv2.waitKey(120)
            n += 1
            total += 1
        print(f"[{d}] 采到 {n} 张")

    cap.release()
    cv2.destroyAllWindows()
    print(f"\n共 {total} 张，保存在 {OUT_ROOT}")
    print("下面自动用当前模型做一次比对：")
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from config.settings import load_config                    # noqa: E402
    from core.pipeline import GesturePipeline                  # noqa: E402
    from core.image_utils import imread_unicode                # noqa: E402

    cfg = load_config()
    cfg.video.source_type = "camera"
    cfg.pipeline.smooth_window = 0
    p = GesturePipeline(cfg)
    ok_cnt = n_all = 0
    for d in list(args.digits):
        good = 0
        files = sorted((OUT_ROOT / d).glob("*.jpg"))
        wrong = []
        for f in files:
            r = p.run(imread_unicode(f))
            n_all += 1
            if r.hands and r.hands[0].label == d:
                good += 1; ok_cnt += 1
            else:
                wrong.append(r.hands[0].label if r.hands else "漏检")
        print(f"  {d}: {good}/{len(files)}" + (f"   错判为 {sorted(set(wrong))}" if wrong else ""))
    print(f"合计 {ok_cnt}/{n_all} = {ok_cnt / max(1, n_all):.1%}")
    print("（这个数字就是模型在你真实距离下的表现，把整段输出发我即可）")


if __name__ == "__main__":
    main()

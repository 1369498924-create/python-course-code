# -*- coding: utf-8 -*-
"""
calibrate_camera.py
===================
用你自己的手，为「摄像头识别」采集一小份校准数据（0-9 各若干张），约 2 分钟。

为什么需要它：分类器原来只见过课程 GestureAll 数据集里的手（紧致裁剪、尺寸统一、
同一批人的手），而摄像头里看到的是「你的手 + 你的房间 + 你的光照 + 检测框裁出来的
偏松区域」，两者分布差得比较远，所以 2/3/4/6/7/8/9 这类手指姿态细的数字最容易错。
采一份你自己的手势，再花 2 分钟微调，就能把域差距补上。

用法（在 GestureSystem 目录下）：
    python train/calibrate_camera.py                  # 默认摄像头 0，每类 40 张
    python train/calibrate_camera.py --camera 1 --per-digit 30
操作：
    跟着屏幕提示比手势即可，程序会自动连拍；按 SPACE 跳过当前数字，ESC 退出。

输出：
    C:\\hand_ds\\gesture_cam\\<0-9>\\*.jpg      —— 手部裁剪图（后续微调用）
    runs\\calib\\montage.jpg                     —— 采集结果拼图，便于检查
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import load_config                     # noqa: E402
from core.image_utils import imwrite_unicode                # noqa: E402
from core.pipeline import GesturePipeline                   # noqa: E402
from utils.logger import setup_logging                      # noqa: E402

FONT_CANDIDATES = [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf",
                   r"C:\Windows\Fonts\msyhbd.ttc"]


def get_font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def draw_text(img: np.ndarray, items: list[tuple[str, tuple[int, int], int,
                                                 tuple[int, int, int]]]) -> np.ndarray:
    """在 BGR 图上画中文文字（PIL 渲染，支持中文）。"""
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(pil)
    for text, xy, size, color in items:
        d.text(xy, text, font=get_font(size), fill=color)
    return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)


def main() -> None:
    ap = argparse.ArgumentParser(description="摄像头手势校准数据采集")
    ap.add_argument("--camera", type=int, default=None, help="摄像头序号（默认取 config）")
    ap.add_argument("--per-digit", type=int, default=40, help="每个数字采集多少张")
    ap.add_argument("--digits", default="0,1,2,3,4,5,6,7,8,9", help="只采这些数字（调试用）")
    ap.add_argument("--out", default=r"C:\hand_ds\gesture_cam", help="输出目录")
    ap.add_argument("--conf", type=float, default=None, help="检测置信度阈值（默认取 config）")
    ap.add_argument("--center-fallback", action="store_true",
                    help="检测不到手时，把画面正中央的方形区域当作手保存（用于捏拳这类闭合手型）")
    ap.add_argument("--no-window", action="store_true", help="不开预览窗口（调试用）")
    args = ap.parse_args()

    setup_logging(load_config().logging, ROOT, console=True)
    cfg = load_config()
    if args.conf is not None:
        cfg.detector.conf_thres = args.conf
    cam_index = cfg.video.camera_index if args.camera is None else args.camera
    cfg.video.source_type = "folder"          # 让管线用通用模型，避免自评循环
    pipe = GesturePipeline(cfg)

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(cam_index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(cam_index)
    if not cap.isOpened():
        print(f"[错误] 摄像头 {cam_index} 打不开，检查是否被其他程序占用")
        return
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 960)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    win = "Gesture Calibration"
    if not args.no_window:
        cv2.namedWindow(win, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(win, 960, 720)

    saved: dict[int, list[Path]] = {d: [] for d in range(10)}
    digit_list = [int(x) for x in args.digits.split(",") if x.strip().isdigit()]
    frame_dir = out_root / "_frames"          # 整帧 + YOLO 标签，后续可继续微调检测器
    print("开始采集：跟着窗口提示比手势，程序会自动连拍。SPACE 跳过当前数字，ESC 退出。")

    def put(frame, lines):
        if args.no_window:
            return frame
        return draw_text(frame, lines)

    aborted = False
    for digit in digit_list:
        d_dir = out_root / str(digit)
        d_dir.mkdir(parents=True, exist_ok=True)
        need = args.per_digit
        # 准备阶段：给 2 秒摆好手势
        t_prep = time.time()
        while time.time() - t_prep < 2.0:
            ok, frame = cap.read()
            if not ok:
                continue
            res = pipe.run(frame)
            frame = put(frame, [
                (f"准备：请比出数字 {digit}", (20, 20), 40, (0, 255, 255)),
                ("2 秒后自动连拍，保持手势别动", (20, 80), 26, (255, 255, 255)),
                (f"当前识别：{res.primary}", (20, 130), 30, (0, 255, 0)),
            ])
            if not args.no_window:
                cv2.imshow(win, frame)
                if cv2.waitKey(1) & 0xFF == 27:
                    aborted = True
                    break
        if aborted:
            break

        # 连拍阶段
        t_start = time.time()
        last_save = 0.0
        while len(saved[digit]) < need and time.time() - t_start < 10.0:
            ok, frame = cap.read()
            if not ok:
                continue
            res = pipe.run(frame)
            now = time.time()
            patch = None
            det_box = None
            if res.hands:
                h = max(res.hands, key=lambda x: x.det.width * x.det.height)
                patch = h.patch if h.patch is not None and h.patch.size > 0 else None
                det_box = h.det
            elif args.center_fallback and now - t_start > 1.5:
                # 捏拳 / OK 这类闭合手型检测器常常漏检：退一步取画面正中央的方形区域，
                # 前提是屏幕提示「手放画面中央」，这样裁出来的就基本是手。
                fh, fw = frame.shape[:2]
                side = int(min(fh, fw) * 0.55)
                x0, y0 = (fw - side) // 2, (fh - side) // 2
                patch = frame[y0:y0 + side, x0:x0 + side].copy()
                det_box = type("D", (), {"x1": x0, "y1": y0, "x2": x0 + side,
                                          "y2": y0 + side})()
            if patch is not None and min(patch.shape[:2]) >= 24 and now - last_save > 0.10:
                idx = len(saved[digit])
                path = d_dir / f"cam_{digit}_{idx:03d}.jpg"
                imwrite_unicode(path, patch)
                saved[digit].append(path)
                last_save = now
                # 顺带存整帧 + YOLO 标签：以后要微调检测器（手部框）时可以直接用
                try:
                    fdir = frame_dir / str(digit)
                    imwrite_unicode(fdir / f"frame_{digit}_{idx:03d}.jpg", frame)
                    fh, fw = frame.shape[:2]
                    cx = (det_box.x1 + det_box.x2) / 2 / fw
                    cy = (det_box.y1 + det_box.y2) / 2 / fh
                    bw = (det_box.x2 - det_box.x1) / fw
                    bh = (det_box.y2 - det_box.y1) / fh
                    (fdir / f"frame_{digit}_{idx:03d}.txt").write_text(
                        f"0 {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}\n", encoding="utf-8")
                except Exception:
                    pass
            frame = put(frame, [
                (f"保持数字 {digit}", (20, 20), 44, (0, 255, 0)),
                (f"已采集 {len(saved[digit])}/{need}", (20, 90), 28, (255, 255, 255)),
                (f"当前识别：{res.primary}  ({res.hands[0].prob:.2f})" if res.hands
                 else ("没检测到手，改用画面中央区域（手放中间）"
                       if args.center_fallback else "没检测到手：把手抬高、离镜头近一点"),
                 (20, 140), 26, (0, 255, 255)),
            ])
            if not args.no_window:
                cv2.imshow(win, frame)
                key = cv2.waitKey(1) & 0xFF
                if key == 27:
                    aborted = True
                    break
                if key == 32:            # SPACE 跳过
                    break
        if aborted:
            break
        print(f"数字 {digit}: 采集 {len(saved[digit])} 张")

    cap.release()
    if not args.no_window:
        cv2.destroyAllWindows()

    # ---------------- 汇总 + 用现有模型自评 ----------------
    montage_rows = []
    print("\n采集结果（用当前的通用模型逐类自评，数值仅作参考）：")
    print(f"{'数字':>4} {'张数':>4} {'现模型逐张命中率':>16}")
    for digit in range(10):
        files = saved[digit]
        hit = 0
        for f in files:
            img = cv2.imdecode(np.fromfile(str(f), np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                continue
            pred, prob, _ = pipe.classifier.classify(img)
            hit += int(pred == str(digit))
        rate = hit / max(1, len(files))
        print(f"{digit:>4} {len(files):>4} {rate:>15.0%}")
        sample = files[:8]
        row = []
        for f in sample:
            img = cv2.imdecode(np.fromfile(str(f), np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                continue
            row.append(cv2.resize(img, (96, 96)))
        while len(row) < 8:
            row.append(np.zeros((96, 96, 3), np.uint8))
        montage_rows.append(np.hstack(row))

    montage = np.vstack(montage_rows)
    imwrite_unicode(ROOT / "runs" / "calib" / "montage.jpg", montage)
    total = sum(len(v) for v in saved.values())
    print(f"\n共采集 {total} 张，已保存到 {out_root}")
    print("拼图见 runs/calib/montage.jpg")
    if total >= 100:
        print("下一步：python train/finetune_camera.py    （约 2 分钟，会自动导出摄像头专用模型）")
    else:
        print("采集数量偏少，建议重跑一次多采一些（每类 30 张以上效果更好）")


if __name__ == "__main__":
    main()

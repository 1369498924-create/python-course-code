# -*- coding: utf-8 -*-
"""
package_submission.py
=====================
打包期末考核提交物：报告 + 系统源码 + ONNX 模型 + 配置 + requirements + README + 运行截图。

* 只打包工程代码与模型，不含训练/测试数据（课程要求）；
* 生成 2024900226-方越-手势识别系统期末考核.zip；
* 同时把 zip 放到作业目录与工程目录各一份。

用法：
    python train/package_submission.py
"""

from __future__ import annotations

import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HOMEWORK_DIR = Path(r"C:\Users\方越\Desktop\智能设计与开发期末大作业")
ZIP_NAME = "2024900226-方越-手势识别系统期末考核.zip"
REPORT_NAME = "2024900226-方越-智能系统设计与开发期末考核课程总结.docx"

# 工程内需要打包的文件/目录（相对工程根目录）
INCLUDE_DIRS = ["config", "core", "video", "utils", "ui", "train", "demo_videos", "runs"]
INCLUDE_FILES = ["main.py", "demo_cli.py", "requirements.txt", "README.md"]
INCLUDE_MODELS = ["hand_det.onnx", "gesture_cls.onnx", "gesture_cls_camera.onnx"]
# 注：hand_det_best.pt（3.8MB）与旧 int8 版不进包，体积留给实际加载的两个分类模型

# 打包时排除的文件（训练数据、缓存、临时文件）
EXCLUDE_SUFFIX = {".cache", ".pyc", ".zip"}
EXCLUDE_DIR_NAMES = {"__pycache__", ".idea", ".venv"}


# runs 目录里只打包这些（指标文件 + 关键曲线 + 运行截图），避免把几十 MB 的中间图像塞进去
RUNS_KEEP_NAMES = {
    "results.png", "results.csv", "PR_curve.png", "P_curve.png", "R_curve.png",
    "F1_curve.png", "confusion_matrix.png", "labels.jpg", "curve.png",
    "metrics.json", "test_metrics.json", "export_report.json", "summary.json",
    "camera_ft.json", "camera_ft_curve.png", "gesture_reference.png",
}


def add_dir(zf: zipfile.ZipFile, root: Path, arc_root: str,
            runs_mode: bool = False) -> None:
    for p in root.rglob("*"):
        if p.is_dir():
            continue
        if p.suffix.lower() in EXCLUDE_SUFFIX:
            continue
        if any(part in EXCLUDE_DIR_NAMES for part in p.parts):
            continue
        if runs_mode:
            in_shots = "screenshots" in p.parts
            if not (in_shots or p.name in RUNS_KEEP_NAMES):
                continue
        zf.write(p, f"{arc_root}/{p.relative_to(root).as_posix()}")


def main() -> None:
    out = PROJECT_ROOT / ZIP_NAME
    if out.exists():
        out.unlink()

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        base = "GestureSystem"
        zf.writestr(f"{base}/", "")
        for f in INCLUDE_FILES:
            p = PROJECT_ROOT / f
            if p.is_file():
                zf.write(p, f"{base}/{f}")
        for f in INCLUDE_MODELS:
            p = PROJECT_ROOT / "models" / f
            if p.is_file():
                zf.write(p, f"{base}/models/{f}")
        for d in INCLUDE_DIRS:
            p = PROJECT_ROOT / d
            if p.is_dir():
                add_dir(zf, p, f"{base}/{d}", runs_mode=(d == "runs"))

        # 实验报告
        rep = HOMEWORK_DIR / REPORT_NAME
        if rep.is_file():
            zf.write(rep, REPORT_NAME)
        else:
            print("警告：报告尚未生成，zip 中不含报告 ->", rep)

    dst = HOMEWORK_DIR / ZIP_NAME
    dst.write_bytes(out.read_bytes())
    print(f"打包完成：{out}（{out.stat().st_size / 1e6:.1f} MB）")
    print(f"已复制到：{dst}")


if __name__ == "__main__":
    main()

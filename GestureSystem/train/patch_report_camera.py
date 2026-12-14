# -*- coding: utf-8 -*-
"""
patch_report_camera.py
======================
在已生成的报告里补一节「摄像头域自适应微调」，说明用本人手势校准模型这件事，
并把实测数字（37.5% → 100%、端到端 400/400、GestureAll 98.85%）写进去。

插在「图11 测试集错分样例」之后、「4. 任务三：ONNX 模型串联…」之前，不动表号/图号。

注意：正文「二、实验任务与要求」里也有一条「4. 任务三（检测与识别串联及系统开发）」，
锚点必须用带冒号的正式小节标题「4. 任务三：ONNX 模型串联」，否则会插错位置。
"""

from __future__ import annotations

import shutil
from pathlib import Path

from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

DESKTOP = Path(r"C:\Users\方越\Desktop\智能设计与开发期末大作业")
NAME = "2024900226-方越-智能系统设计与开发期末考核课程总结.docx"
ROOT = Path(r"C:\Users\方越\PycharmProjects3\GestureSystem")
FONT = "宋体"

HEAD = "5. 任务二补充：摄像头域自适应微调（本人手势校准）"
ANCHOR_PREFIX = "4. 任务三：ONNX"

BODY = [
    ("把训练好的分类器直接用在本人笔记本摄像头上实测时，0、1、4、5 基本正确，但 2、3、6、7、8、9 "
     "几乎全错；对本人采集的 400 张手势裁剪图逐张统计，Top-1 准确率只有 37.75%。原因有两条："
     "一是 GestureAll 的样本都是“手几乎填满画面”的紧致裁剪，而摄像头里由检测框裁出的区域更松，"
     "背景、光照、手的朝向都与训练集不同；二是 GestureAll 中 6~9 四类的标注本身就不统一"
     "（同一个“6”既有竖两指的也有竖三指的），模型学到的是混杂特征，这几类在真实画面下最容易崩。"),
    ("为此编写 train/calibrate_camera.py：在摄像头前按 0~9 逐个提示并自动连拍，共采集本人手势 400 张"
     "（每类 40 张；捏拳类检测器容易漏检，改用画面中央方形区域兜底）。再用 train/finetune_camera.py "
     "以原分类器权重为起点微调 6 轮：GestureAll 训练集 5364 张与本人样本按 1 : 18 的采样权重混合，"
     "增广在原有基础上加入更大尺度抖动、±12° 旋转、平移、亮度/对比度扰动、水平镜像"
     "（镜像后手势语义不变，可覆盖镜像预览与换手）以及随机擦除；学习率 2e-4 余弦退火，"
     "损失为带 0.1 标签平滑的交叉熵，每轮按“摄像头留出集 0.7 + GestureAll 测试集 0.3”选最优权重。"),
    ("结果：在 80 张留出的本人样本上，Top-1 准确率由 37.50% 提升到 100%；在 400 帧真实摄像头整帧画面上"
     "跑完整条“检测→裁剪→识别”管线，端到端为 399/400 = 99.75%（校准前同批画面仅 151/400 ≈ 37.8%），"
     "十个数字全部零漏检，平均分类置信度 0.80。同时 GestureAll 测试集仍保持 98.85%，没有出现灾难性遗忘。"),
    ("部署方面，微调模型导出为 44.7 MB 的 fp32 ONNX，通过 config.yaml 中的 classifier.model_path_camera "
     "只在摄像头模式下加载，图片文件夹与视频仍使用原分类模型，因此第三节给出的 99.14% 测试指标与图10 的"
     "混淆矩阵不受影响。期间曾尝试 int8 动态量化（11.2 MB），但 onnxruntime 的 x86 后端未走 int8 卷积优化"
     "内核，单张推理 33 ms，反而是 fp32 的 2.7 ms 的 12 倍，端到端从 34 FPS 掉到 1.7 FPS，故最终仍用 fp32。"
     "管线另外补了三处工程加固：按面积占比与宽高比剔除误检框、摄像头单手势的 5 帧时序投票、"
     "以及多裁剪 TTA（实测叠 TTA 的准确率与单裁剪持平、却慢 4 倍，故摄像头与视频模式最终都用单裁剪）。"),
]


def remove_old_block(cell) -> int:
    """删掉之前误插到「二、实验任务与要求」里的同名段落，保证脚本可重复执行。"""
    prefixes = ["把训练好的分类器直接用在本人", "为此编写 train/calibrate_camera.py",
                "结果：在 80 张留出", "部署方面，微调模型"]
    removed = 0
    for p in list(cell.paragraphs):
        t = p.text.strip()
        if t == HEAD or any(t.startswith(pre) for pre in prefixes):
            p._element.getparent().remove(p._element)
            removed += 1
    return removed


def set_body_fmt(p) -> None:
    pf = p.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf.first_line_indent = Pt(21)        # 首行缩进 2 字符
    pf.line_spacing = 1.0
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    for r in p.runs:
        r.font.name = FONT
        r.font.size = Pt(10.5)           # 五号


def main() -> None:
    src = DESKTOP / NAME
    doc = Document(str(src))
    cell = doc.tables[2].rows[0].cells[0]

    removed = remove_old_block(cell)
    if removed:
        print(f"已清理旧插入段落 {removed} 段")

    anchor = None
    for p in cell.paragraphs:
        if p.text.strip().startswith(ANCHOR_PREFIX):
            anchor = p
    if anchor is None:
        raise SystemExit("没找到插入锚点（4. 任务三：ONNX 模型串联…）")

    head = anchor.insert_paragraph_before(HEAD)
    head.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    head.paragraph_format.space_before = Pt(6)
    head.paragraph_format.space_after = Pt(3)
    for r in head.runs:
        r.bold = True
        r.font.name = FONT
        r.font.size = Pt(10.5)

    for text in BODY:
        p = anchor.insert_paragraph_before(text)
        set_body_fmt(p)

    doc.save(str(src))
    shutil.copy2(src, ROOT / "report" / NAME)
    print(f"已插入到「{anchor.text.strip()[:20]}」之前，保存到：{src}")


if __name__ == "__main__":
    main()

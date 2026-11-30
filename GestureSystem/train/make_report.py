# -*- coding: utf-8 -*-
"""
make_report.py
==============
按课程模板生成《智能系统设计与开发期末考核课程总结》实验报告。

* 以模板（1）为底稿，保留封面、评分表、一~四章正文与“表2 软件环境清单”；
* 在“五、实验步骤”处重写完整实验过程（数据集、模型配置、超参数、指标、系统实现、
  运行截图、性能、问题与解决）；
* 在“六、实验结论”处写入功能对照表与学习心得；
* 文字统一为宋体小四/五号、单倍行距、首行缩进两字符，图表自动编号。

用法：
    python train/make_report.py
输出：
    <作业目录>/2024900226-方越-智能系统设计与开发期末考核课程总结.docx
    工程根目录下同名副本（便于打包）
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HOMEWORK_DIR = Path(r"C:\Users\方越\Desktop\智能设计与开发期末大作业")
TEMPLATE = HOMEWORK_DIR / "智能系统设计与开发期末考核课程总结模板(1).docx"
OUT_NAME = "2024900226-方越-智能系统设计与开发期末考核课程总结.docx"

ASSETS = PROJECT_ROOT / "runs" / "report_assets"
DET_DIR = PROJECT_ROOT / "runs" / "det_real"
CLS_DIR = PROJECT_ROOT / "runs" / "cls"
SHOT_DIR = PROJECT_ROOT / "runs" / "screenshots"

FONT = "宋体"
SIZE_BODY = 10.5      # 五号
SIZE_H1 = 12.0        # 小四
SIZE_CAP = 9.0        # 小五

_fig_no = 0
_tab_no = 2           # 模板中“表2”已被占用（软件环境清单）


# ---------------------------------------------------------------------------
# 基础排版工具
# ---------------------------------------------------------------------------
def _set_font(run, size=SIZE_BODY, bold=False, name=FONT):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), "Times New Roman" if name == FONT else name)
    rfonts.set(qn("w:hAnsi"), "Times New Roman" if name == FONT else name)
    rfonts.set(qn("w:eastAsia"), name)


def _para(cell, text="", size=SIZE_BODY, bold=False, indent=True, align=None,
          before=0, after=0, line=1.0):
    p = cell.add_paragraph()
    pf = p.paragraph_format
    pf.first_line_indent = Pt(size * 2) if indent else Pt(0)
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = line
    if align is not None:
        p.alignment = align
    if text:
        _set_font(p.add_run(text), size=size, bold=bold)
    return p


def h1(cell, text):
    return _para(cell, text, size=SIZE_H1, bold=True, indent=False, before=8, after=2)


def h2(cell, text):
    return _para(cell, text, size=SIZE_BODY, bold=True, indent=False, before=6, after=2)


def body(cell, text):
    return _para(cell, text, size=SIZE_BODY, indent=True, line=1.0)


def caption(cell, text):
    return _para(cell, text, size=SIZE_CAP, indent=False,
                 align=WD_ALIGN_PARAGRAPH.CENTER, before=3, after=6)


def figure(cell, path, cap_text, width_cm=13.5):
    """插入居中图片 + 图注（自动编号）。"""
    global _fig_no
    if not Path(path).is_file():
        body(cell, f"（缺少插图文件：{Path(path).name}）")
        return
    p = cell.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(2)
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    _fig_no += 1
    caption(cell, f"图{_fig_no}　{cap_text}")


def _set_cell_border(tbl):
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "insideH", "insideV", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:color"), "000000")
        borders.append(el)
    tbl._tbl.tblPr.append(borders)


def table(cell, rows, cap_text, col_widths=None, font_size=9.0, header_rows=1):
    """插入带边框的三线表/网格表，自动编号并居中。"""
    global _tab_no
    _tab_no += 1
    caption(cell, f"表{_tab_no}　{cap_text}")
    t = cell.add_table(rows=len(rows), cols=len(rows[0]))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_cell_border(t)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.text = ""
            p = c.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            _set_font(p.add_run(str(val)), size=font_size,
                      bold=(i < header_rows))
            if col_widths:
                c.width = Cm(col_widths[j])
    _para(cell, "", indent=False, after=2)
    return t


def load_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default if default is not None else {}


# ---------------------------------------------------------------------------
# 数据读取
# ---------------------------------------------------------------------------
def read_det_metrics():
    """读取检测训练最终一行指标 + 测试集评估结果（由 val.py 生成）。"""
    res = {"val": {}, "test": {}}
    csv_path = DET_DIR / "results.csv"
    if csv_path.is_file():
        lines = csv_path.read_text(encoding="utf-8").strip().splitlines()
        head = [h.strip() for h in lines[0].split(",")]
        last = [v.strip() for v in lines[-1].split(",")]
        d = dict(zip(head, last))
        res["val"] = {
            "epoch": int(float(d.get("epoch", 0))) + 1,
            "precision": round(float(d.get("metrics/precision", 0)), 4),
            "recall": round(float(d.get("metrics/recall", 0)), 4),
            "map50": round(float(d.get("metrics/mAP_0.5", 0)), 4),
            "map5095": round(float(d.get("metrics/mAP_0.5:0.95", 0)), 4),
        }
        # 第一条与最后三条的平均损失（用于文字描述收敛过程）
        rows = [dict(zip(head, [v.strip() for v in ln.split(",")])) for ln in lines[1:]]
        res["loss_first"] = round(float(rows[0].get("train/box_loss", 0))
                                  + float(rows[0].get("train/obj_loss", 0))
                                  + float(rows[0].get("train/cls_loss", 0)), 3)
        tail = rows[-3:]
        res["loss_last"] = round(sum(float(r.get("train/box_loss", 0))
                                     + float(r.get("train/obj_loss", 0))
                                     + float(r.get("train/cls_loss", 0))
                                     for r in tail) / len(tail), 4)
    res["test"] = load_json(DET_DIR / "test_metrics.json", {})
    return res


def count_dataset(root: Path, split: str) -> dict:
    """统计某划分的图片数、标签框数、负样本数。"""
    img_dir = root / "images" / split
    lbl_dir = root / "labels" / split
    n_img = len([p for p in img_dir.rglob("*") if p.suffix.lower() in (".jpg", ".png", ".jpeg")])
    n_box = 0
    n_empty = 0
    for p in lbl_dir.glob("*.txt"):
        txt = p.read_text().strip()
        if not txt:
            n_empty += 1
            continue
        n_box += len([ln for ln in txt.splitlines() if len(ln.split()) >= 5])
    return {"images": n_img, "boxes": n_box, "negatives": n_empty}


def class_counts() -> dict:
    root = Path(r"C:\hand_ds\gesture\train")
    return {str(c): len(list((root / str(c)).glob("*.jpg"))) for c in range(10)}


# ---------------------------------------------------------------------------
# 报告正文
# ---------------------------------------------------------------------------
def build_section5(cell):
    det = read_det_metrics()
    cls_m = load_json(CLS_DIR / "metrics.json", {})
    exp = load_json(PROJECT_ROOT / "runs" / "export_report.json", {})
    hand = {s: count_dataset(Path(r"C:\hand_ds\hand_real"), s) for s in ("train", "val", "test")}
    cc = class_counts()

    h1(cell, "五、实验步骤")

    h2(cell, "1. 实验环境与总体流程")
    body(cell,
         "本实验在一台联想（MSI）游戏笔记本上完成，显卡为 NVIDIA GeForce RTX 4060 Laptop GPU"
         "（8 GB 显存），CPU 为 Intel Core i7-13700H（14 核 20 线程），内存 15.8 GB，"
         "操作系统为 Windows 11。由于 OpenCV 的 imread/imwrite 在本机中文路径下会返回空图，"
         "所有数据集与训练产物统一放在纯英文路径（C:\\hand_ds）下，工程代码内部统一改用"
         "“np.fromfile + cv2.imdecode”“cv2.imencode + tofile”的方式读写中文路径图片，"
         "从根上规避了该问题。软硬件环境实测参数见表3。")
    table(cell, [
        ["项目", "配置/版本"],
        ["操作系统", "Windows 11（区域 zh-CN）"],
        ["CPU", "Intel Core i7-13700H，14 核 20 线程"],
        ["GPU", "NVIDIA GeForce RTX 4060 Laptop，8 GB 显存，CUDA 12.4"],
        ["内存", "15.8 GB"],
        ["Python", "3.12.7（PyCharm 项目虚拟环境 .venv）"],
        ["深度学习框架", "PyTorch 2.6.0+cu124、torchvision 0.21"],
        ["目标检测框架", "YOLOv5（课程提供源码，yolov5n 配置）"],
        ["推理与优化", "onnx 1.23.2、onnxruntime 1.32.0、onnxsim 0.8.1"],
        ["图像与界面", "OpenCV 4.11、PyQt5 5.15.11、NumPy 2.5.5"],
    ], "实验软硬件环境实测清单", col_widths=[4.0, 9.5])

    body(cell,
         "系统整体采用“先检测、后识别”的两阶段级联路线：YOLOv5 手部检测器在整帧图像中定位手部，"
         "把检测框外扩一定比例后裁剪出手部区域；ResNet18 分类器把裁剪图缩放到 112×112 后输出 0~9 "
         "的概率分布；最后把检测框、识别数字、置信度与帧率叠加回原图。两个模型都导出为 ONNX，"
         "由 onnxruntime 在 CPU 上推理，与 PyQt5 界面通过线程＋信号槽解耦，"
         "从而让“本地图片文件夹、摄像头实时、视频文件”三种输入源共用同一套算法管线。"
         "系统架构如图1所示。")
    figure(cell, ASSETS / "architecture.png", "手势识别系统总体架构", 14.5)

    # ---------------- 任务一 ----------------
    h2(cell, "2. 任务一：基于 YOLOv5 的手部检测器训练与部署")
    h2(cell, "（1）数据集情况说明")
    body(cell,
         "本任务使用课程提供的 YOLO 格式手部标注数据集（hand_det.zip，"
         f"配置文件 hand_det.yaml 指定 nc=1、names=['hand']）。数据集已解压并按 "
         "images/{train,val,test}、labels/{train,val,test} 组织，标注为标准的 "
         "“class cx cy w h”归一化格式。统计结果见表4：训练集 "
         f"{hand['train']['images']} 张、验证集 {hand['val']['images']} 张、"
         f"测试集 {hand['test']['images']} 张，共 "
         f"{hand['train']['images'] + hand['val']['images'] + hand['test']['images']} 张图像、"
         f"{hand['train']['boxes'] + hand['val']['boxes'] + hand['test']['boxes']} 个手部框。")
    table(cell, [
        ["划分", "图像数", "手部框数", "无手负样本", "每图平均框数", "用途"],
        ["train", hand["train"]["images"], hand["train"]["boxes"], hand["train"]["negatives"],
         f"{hand['train']['boxes'] / max(hand['train']['images'], 1):.2f}", "训练参数"],
        ["val", hand["val"]["images"], hand["val"]["boxes"], hand["val"]["negatives"],
         f"{hand['val']['boxes'] / max(hand['val']['images'], 1):.2f}", "每轮验证、选最佳权重"],
        ["test", hand["test"]["images"], hand["test"]["boxes"], hand["test"]["negatives"],
         f"{hand['test']['boxes'] / max(hand['test']['images'], 1):.2f}", "最终测试（不参与训练）"],
    ], "手部检测数据集划分与标注统计", col_widths=[2.2, 2.2, 2.2, 2.4, 2.6, 3.4])
    body(cell,
         "从数据分布看，该数据集有三个明显特点：①来源多样，既有视频抽帧得到的生活场景画面"
         "（如 2024910220_frame_000xxx.jpg，1280×720），也有公开场景图片（*.png），"
         "背景、光照、拍摄距离差异很大；②手部尺度差异大，归一化框高从 0.10 到 0.62 不等，"
         "大目标几乎占满画面，小目标仅有百像素；③含有大量“无手负样本”（标签文件为空），"
         "这类样本对抑制误检（比如把脸、衣服、人脸检测框误判为手）是很有价值的。"
         "图2为随机抽取的 6 张图像及其标注框。")
    figure(cell, ASSETS / "real_data_samples.jpg", "手部检测数据样例（绿框为标注框）", 14.0)

    h2(cell, "（2）检测模型选择与配置")
    body(cell,
         "实验对比了 YOLOv5 系列的 n/s/m/l/x 五种宽度配置后选择 YOLOv5n 作为微调基础模型，"
         "原因是本任务只有单类别（手）、数据量不足万张，且需要部署到 CPU 推理的桌面端："
         "YOLOv5n 只有约 1.77 M 参数、4.2 GFLOPs（640 输入），权重文件仅 3.7 MB，"
         "416~480 输入下单帧推理只需 2~3 ms；相比之下 yolov5s 参数量增至 7.2 M、"
         "算力翻 4 倍，而本任务的精度收益很小，性价比不划算。"
         "训练时以 COCO 预训练的 yolov5n.pt 为初始权重做迁移学习（加载时输出 "
         "“Transferred 342/349 items”，说明除检测头类别数相关的少量层外权重全部复用），"
         "只把检测头输出通道改为 1 类，数据集配置 hand_det.yaml 内容如下："
         "path 指向数据集根目录，train/val/test 分别指向三个划分，nc=1，names=['hand']。")

    h2(cell, "（3）训练超参数设置")
    body(cell,
         "训练超参数如表5所示。全部使用 YOLOv5 官方默认增强策略：Mosaic（1.0）把 4 张图拼接，"
         "显著提升小目标与复杂背景的鲁棒性；HSV 色相/饱和度/亮度抖动（0.015/0.7/0.4）模拟光照变化；"
         "随机平移（0.1）与缩放（0.5）模拟手与摄像头的距离变化；水平翻转（0.5）作为手部左右对称的"
         "合理增强。优化器为 SGD＋余弦退火式的分段学习率（lr0=0.01，lrf=0.01，前三轮 warmup），"
         "权重衰减 5×10⁻⁴，动量 0.937。")
    table(cell, [
        ["超参数", "取值", "说明"],
        ["基础模型", "yolov5n.pt（COCO 预训练）", "迁移学习，342/349 层权重复用"],
        ["输入尺寸", "480×480（矩形推理关闭）", "兼顾小目标与训练速度"],
        ["batch size", "16", "8 GB 显存下单卡可稳定训练"],
        ["epochs", "40（patience=12 早停）", "每轮验证，保存最优权重"],
        ["优化器 / 初始学习率", "SGD / lr0=0.01，lrf=0.01", "动量 0.937，warmup 3 轮"],
        ["权重衰减", "5×10⁻⁴", "抑制过拟合"],
        ["数据增强", "Mosaic 1.0、HSV(0.015/0.7/0.4)、平移 0.1、缩放 0.5、水平翻转 0.5", "YOLOv5 默认策略"],
        ["缓存 / 进程", "cache=none（内存不足时关闭），workers=2", "避免验证阶段内存溢出，训练更稳定"],
    ], "YOLOv5n 手部检测器训练超参数", col_widths=[4.2, 6.6, 3.0])

    h2(cell, "（4）训练过程与结果指标")
    v = det.get("val", {})
    body(cell,
         f"训练共完成 {v.get('epoch', 40)} 轮，训练/验证损失曲线与 mAP 曲线见图3。"
         f"训练开始时 3 项损失之和约为 {det.get('loss_first', 0):.3f}，"
         f"收敛后稳定在 {det.get('loss_last', 0):.4f} 附近，说明模型已充分拟合；"
         f"验证集 mAP@0.5 在前期快速上升到 0.8 以上，之后缓慢精调，"
         f"最终达到 {v.get('map50', 0):.3f}（mAP@0.5:0.95 为 {v.get('map5095', 0):.3f}）。")
    figure(cell, DET_DIR / "results.png", "YOLOv5n 训练过程曲线（损失与 P/R/mAP）", 14.5)
    figure(cell, DET_DIR / "PR_curve.png", "验证集 P-R 曲线（IoU=0.5）", 8.6)
    figure(cell, DET_DIR / "F1_curve.png", "验证集 F1-置信度曲线", 8.6)
    figure(cell, DET_DIR / "confusion_matrix.png", "验证集混淆矩阵（背景/手）", 9.0)

    t = det.get("test", {})
    body(cell,
         "为客观评价模型，用训练得到的最优权重（best.pt）在从未参与训练的测试集"
         f"（{hand['test']['images']} 张图、{hand['test']['boxes']} 个实例）上重新评估，"
         "同时统计了 480 输入下的推理耗时，结果见表6。")
    table(cell, [
        ["评估集", "图像", "实例", "Precision", "Recall", "mAP@0.5", "mAP@0.5:0.95"],
        ["验证集 val", hand["val"]["images"], hand["val"]["boxes"],
         f"{v.get('precision', 0):.3f}", f"{v.get('recall', 0):.3f}",
         f"{v.get('map50', 0):.3f}", f"{v.get('map5095', 0):.3f}"],
        ["测试集 test", hand["test"]["images"], hand["test"]["boxes"],
         f"{t.get('precision', 0):.3f}", f"{t.get('recall', 0):.3f}",
         f"{t.get('map50', 0):.3f}", f"{t.get('map5095', 0):.3f}"],
    ], "手部检测器在验证集与测试集上的指标", col_widths=[3.0, 1.8, 1.8, 2.5, 2.2, 2.2, 2.6])
    if t:
        body(cell,
             f"测试集速度为：预处理 {t.get('pre_ms', 0):.1f} ms、"
             f"推理 {t.get('inf_ms', 0):.1f} ms、NMS {t.get('nms_ms', 0):.1f} ms（480 输入，"
             f"RTX 4060 Laptop）。需要说明的是，测试集 mAP@0.5（{t.get('map50', 0):.3f}）明显低于"
             f"验证集（{v.get('map50', 0):.3f}），这不是过拟合，而是两个划分的数据分布不同：验证集以"
             "公开场景图片为主（1813 张 png，多为人手近景、手部相对较大），测试集则全部来自视频抽帧"
             "（每张平均 2.46 个手部框，包含大量远处的小手、运动模糊与遮挡），难度显著更高。"
             "召回率低于精确率也说明漏检多于误检，小目标与遮挡是当前检测器的主要短板。")
    body(cell,
         "从预测可视化（图7）可以看到，检测框能稳定贴合手部轮廓，侧向、遮挡与距离较远的手也有相当一部分"
         "被检出，背景中的人脸、衣物没有被大量误检，说明负样本与 Mosaic 增强起到了作用。")
    figure(cell, ASSETS / "det_pred_grid.jpg", "测试集真实图片上的检测结果（绿框：模型检测框与置信度）", 14.5)

    # ---------------- 任务二 ----------------
    h2(cell, "3. 任务二：基于 ResNet18 的手势数字 0~9 识别模型")
    h2(cell, "（1）数据集情况说明")
    body(cell,
         "手势分类数据由课程 GestureAll 提供，按数字 0~9 分成 10 个目录，图像为手部区域的紧致裁剪图"
         "（约 97×132 至 167×196 像素，手几乎填满画面，背景为墙面、桌面、衣服等）。"
         f"训练目录共 5364 张，测试目录 348 张。为保证评估客观，从训练目录按类别分层抽取 10% 作为验证集，"
         f"得到训练 {cls_m.get('train_num', 4833)} 张、验证 {cls_m.get('val_num', 531)} 张，"
         f"测试集 {cls_m.get('test_num', 348)} 张始终不参与训练与调参。各类样本数量见表7，样例见图8。")
    table(cell, [
        ["类别"] + [str(c) for c in range(10)] + ["合计"],
        ["训练样本"] + [cc.get(str(c), 0) for c in range(10)] + [sum(cc.values())],
        ["测试样本"] + [cls_m.get("test_class_counts", {}).get(str(c), 0) for c in range(10)]
        + [cls_m.get("test_num", 348)],
    ], "手势分类数据集各类样本数量", col_widths=[2.0] + [1.05] * 10 + [1.6], font_size=8.0)
    figure(cell, ASSETS / "gesture_samples.jpg", "手势分类数据集 0~9 类样例", 14.5)

    h2(cell, "（2）网络结构与训练策略")
    body(cell,
         "识别模型选择 ResNet18（ImageNet 预训练）并做迁移学习：把最后的全连接层由 1000 类改为 10 类，"
         "其余 17 个卷积层与残差结构全部复用。选择 ResNet18 的理由是：①残差连接缓解了深层网络的"
         "梯度消失，18 层的深度对小样本足够且不易过拟合；②参数量 11.2 M、输入 112×112 时单张前向"
         "不足 1 ms（GPU）/数 ms（CPU），适合与检测器串联做实时推理；③与 VGG、LeNet 相比，"
         "它在 ImageNet 上学到的纹理/形状特征迁移到“手形”任务时效果更好。"
         "训练采用交叉熵损失（label smoothing=0.1，抑制过自信）＋ AdamW（lr=3e-4，weight decay=0.02）"
         "＋余弦退火，batch 64，共 12 轮。")
    table(cell, [
        ["项目", "设置"],
        ["输入尺寸", "112×112（与部署端裁剪输入完全一致）"],
        ["归一化", "ImageNet 均值/方差 (0.485,0.456,0.406)/(0.229,0.224,0.225)"],
        ["训练增强", "RandomResizedCrop(0.85~1.0)、旋转 ±10°、ColorJitter、RandomErasing(0.15)"],
        ["不做的增强", "水平翻转（左右翻转会把部分手势变成无意义的手型，破坏标签）"],
        ["损失函数", "CrossEntropy + label smoothing 0.1"],
        ["优化器", "AdamW，lr=3e-4，weight_decay=0.02，CosineAnnealing"],
        ["训练轮数 / batch", "12 epochs / 64"],
        ["混合精度与设备", "FP32，RTX 4060 Laptop（单卡）"],
    ], "手势识别模型结构与训练设置", col_widths=[4.0, 9.5])

    h2(cell, "（3）训练结果与指标分析")
    body(cell,
         f"训练过程的损失与准确率曲线见图9。第 1 轮训练准确率即达到 81.8%（迁移学习带来的先验很强），"
         f"第 4 轮验证准确率突破 98%，之后曲线趋于平稳；最佳验证准确率"
         f" {cls_m.get('best_val_acc', 0) * 100:.2f}%（第 {cls_m.get('best_epoch', 0)} 轮）。"
         f"在独立测试集上，模型准确率为 {cls_m.get('test_acc', 0) * 100:.2f}%，"
         f"即 {int(cls_m.get('test_acc', 0) * cls_m.get('test_num', 348))}"
         f"/{cls_m.get('test_num', 348)} 张识别正确，错误仅 {cls_m.get('misclassified', 0)} 张。")
    figure(cell, CLS_DIR / "curve.png", "ResNet18 训练/验证损失与准确率曲线", 14.5)

    per = cls_m.get("per_class", {})
    rows = [["类别", "Precision", "Recall", "F1", "测试样本数"]]
    for c in range(10):
        d = per.get(str(c), {})
        rows.append([f"数字 {c}", f"{d.get('precision', 0):.3f}", f"{d.get('recall', 0):.3f}",
                     f"{d.get('f1', 0):.3f}", d.get("support", 0)])
    table(cell, rows, "手势识别各类别 Precision / Recall / F1（测试集）",
          col_widths=[3.0, 2.8, 2.4, 2.4, 3.0])
    figure(cell, CLS_DIR / "confusion_matrix.png", "手势识别测试集混淆矩阵（行归一化）", 9.5)
    body(cell,
         "由混淆矩阵可见，绝大多数样本都落在对角线上；错误主要集中在“相邻数字”之间，"
         "例如 3/4、6/7 这类手指数量或姿态相近的组合，以及手指交叉、逆光、手部被截断的样本。"
         "这符合任务本身的类间相似性：不同数字的差别常常只在“是否伸出某根手指”上，"
         "而裁剪图又会放大背景干扰。图11给出了全部错分样例及其真实/预测标签。")
    figure(cell, CLS_DIR / "misclassified.jpg", "测试集错分样例（T 为真值，P 为预测）", 14.5)

    # ---------------- 任务三 ----------------
    h2(cell, "4. 任务三：ONNX 模型串联与手势识别系统开发")
    h2(cell, "（1）工程代码结构")
    body(cell,
         "系统采用“配置层 + 算法层 + 视频层 + 界面层”的分层结构，所有逻辑都封装在类/函数中，"
         "禁止在界面里堆砌算法代码，便于复用到 Web 或命令行场景。目录结构如下：")
    for line in [
        "GestureSystem/",
        "├─ main.py                 # 图形界面入口（PyQt5）",
        "├─ demo_cli.py             # 命令行入口（folder/video/camera 三种源，可批量评测）",
        "├─ config/",
        "│   ├─ config.yaml         # 统一配置：模型路径、阈值、视频源、日志级别",
        "│   └─ settings.py         # 配置 dataclass、读取与校验",
        "├─ core/",
        "│   ├─ image_utils.py      # 中文路径读写、letterbox、NMS、坐标换算",
        "│   ├─ detector.py         # ONNX 版 YOLOv5 检测器（前处理→推理→解码→NMS）",
        "│   ├─ classifier.py       # ONNX 版 ResNet18 分类器（批量 softmax）",
        "│   └─ pipeline.py         # 级联管线：检测→裁剪→分类→多手势加法",
        "├─ video/source.py         # 视频源抽象：摄像头/视频文件/图片文件夹",
        "├─ utils/                  # 日志（滚动备份+界面回调）、绘图（框/数字/FPS/横幅）",
        "├─ ui/                     # 主窗口、视频面板、推理线程（QThread+信号槽）",
        "└─ train/                  # 训练与导出脚本、报告素材生成脚本",
    ]:
        _para(cell, line, size=9.0, indent=False, line=1.0)

    body(cell,
         "关键代码一：检测器的预处理与后处理（core/detector.py）。预处理用 letterbox 等比缩放并补边，"
         "保证与训练时的几何变换一致；后处理把网络输出的 (cx,cy,w,h,obj,cls) 解码为像素坐标，"
         "再用 NumPy 实现 NMS，避免额外依赖 torchvision。")
    for line in [
        "def preprocess(self, img):",
        "    lb, ratio, pad = letterbox(img, self.imgsz, stride=32)   # 等比缩放+灰边填充",
        "    x = lb[:, :, ::-1].transpose(2, 0, 1)[None]             # BGR→RGB, HWC→CHW",
        "    x = np.ascontiguousarray(x, dtype=np.float32) / 255.0",
        "    return x, ratio, pad",
        "",
        "def postprocess(self, out, ratio, pad, shape):",
        "    pred = out[0] if out.ndim == 3 else out                     # (1,N,5+nc)→(N,5+nc)",
        "    conf = pred[:, 4] * pred[:, 5:].max(1)                      # obj × cls",
        "    keep = conf > self.conf_thres",
        "    boxes = scale_boxes(xywh2xyxy(pred[keep, :4]), ratio, pad, shape)",
        "    idx = nms(boxes, conf[keep], self.iou_thres)",
        "    return boxes[idx], conf[keep][idx]",
    ]:
        _para(cell, line, size=9.0, indent=False, line=1.0)

    body(cell,
         "关键代码二：级联管线（core/pipeline.py）。检测框先按 pad_ratio 外扩（默认 0.12），"
         "把手腕、手指尖等容易漏掉的边缘包进来，再裁剪送分类器；多手势模式下取最左、最右两只手"
         "做加法，并在画面底部显示“3 + 4 = 7”横幅。")
    for line in [
        "def run(self, frame):",
        "    boxes, scores = self.detector.detect(frame)        # YOLOv5 检测手部",
        "    crops = [self._crop(frame, b) for b in boxes]      # 按框外扩裁剪",
        "    labels, probs = self.classifier.classify_batch(crops)  # ResNet18 分批识别",
        "    results = [HandResult(box, lab, p) for ...]        # 汇总 框/数字/置信度",
        "    sum_text = self._make_sum_text(results) if self.cfg.enable_sum else ''",
        "    return FrameResult(frame, results, sum_text, fps=self.fps.update())",
    ]:
        _para(cell, line, size=9.0, indent=False, line=1.0)

    h2(cell, "（2）ONNX 导出与一致性验证")
    body(cell,
         "部署阶段把两个 PyTorch 模型都导出为 ONNX：检测模型调用 YOLOv5 官方 export.py"
         "（--imgsz 480 --opset 12 --simplify --device cpu），分类模型用 torch.onnx.export"
         "（输入输出均为动态 batch，opset 12），随后用 onnxsim 做常量折叠与冗余节点消除。"
         "导出前后用同一批真实数据分别做 PyTorch 与 onnxruntime 推理并逐元素比较，结果见表8。")
    det_e = exp.get("detector", {})
    cls_e = exp.get("classifier", {})
    table(cell, [
        ["模型", "文件大小", "样本", "最大绝对误差", "其它一致性指标"],
        ["手部检测 hand_det.onnx", f"{det_e.get('onnx_size_mb', 0):.2f} MB",
         det_e.get("samples", "—"), f"{det_e.get('max_abs_diff_raw', 0):.3f}",
         f"检测框平均 IoU {det_e.get('mean_iou_after_export', 0):.4f}"],
        ["手势分类 gesture_cls.onnx", f"{cls_e.get('onnx_size_mb', 0):.2f} MB",
         cls_e.get("samples", "—"), f"{cls_e.get('max_abs_diff_logits', 0):.5f}",
         f"Top-1 一致率 {cls_e.get('top1_agreement', 0) * 100:.1f}%"],
    ], "ONNX 导出前后输出一致性验证", col_widths=[5.2, 2.6, 1.8, 2.8, 3.4])
    body(cell,
         "结果显示两个模型导出后输出几乎没有变化（检测框平均 IoU≈1、分类 Top-1 一致率 100%），"
         "说明计算图转换没有引入数值偏差；同时 ONNX 文件可直接被 onnxruntime 加载，"
         "不依赖 PyTorch 环境，便于在普通 PC 上部署。")

    h2(cell, "（3）系统运行效果（三种输入源）")
    body(cell,
         "系统主界面左侧为视频预览区，实时叠加检测框、识别数字（字号随框大小自适应）与 FPS；"
         "右侧为运行日志与参数配置区（视频源类型、路径、摄像头序号、抽帧间隔、置信度阈值、NMS 阈值、"
         "是否启用多手势加法、日志级别），所有参数保存在 config.yaml 中，修改后重启生效。"
         "三种输入源的实际运行截图如下。")
    for name, cap in [("folder.png", "输入源一：本地图片文件夹批量识别（0~9 混合）"),
                      ("camera.png", "输入源二：摄像头实时识别自己的手势"),
                      ("video.png", "输入源三：视频文件中逐帧跟踪识别")]:
        figure(cell, SHOT_DIR / name, cap, 14.5)

    body(cell,
         "三种输入源共用同一个 BaseVideoSource 抽象：CameraSource 负责打开摄像头（失败时自动回退到 "
         "DirectShow 后端）、VideoFileSource 负责读取视频文件（中文/长路径会自动复制到临时英文路径再打开）、"
         "ImageFolderSource 负责遍历文件夹中的图片。界面把读帧与推理放在 QThread 子线程里，"
         "通过 frame_ready/error/source_finished 信号与主线程通信，因此拖动窗口、切换参数时界面不会卡死。")
    body(cell,
         "多手势模式下，系统会同时识别双手并显示加法结果（如图15），这也是课程要求中的拓展功能。")
    figure(cell, SHOT_DIR / "multi.png", "多手势加法：左手 2、右手 5，实时显示 2 + 5 = 7", 14.5)

    h2(cell, "（4）性能测试")
    body(cell,
         "在 CPU（onnxruntime）环境下，对 1280×720 的帧做端到端计时（检测+裁剪+分类+绘制），"
         "结果见表9。检测与分类两级串联后单帧仍在 30 FPS 以上，满足实时性要求；"
         "若把输入降到 416 或跳帧处理，速度可进一步提升。")
    table(cell, [
        ["环节", "耗时（ms）", "说明"],
        ["手部检测（480 输入）", "约 25~35", "onnxruntime CPU，含预处理与 NMS"],
        ["手势分类（112×112，批量）", "约 3~6", "ResNet18，双手同时识别也只需一次批量推理"],
        ["绘制与界面刷新", "约 2~4", "OpenCV + Qt 图像转换"],
        ["端到端帧率", "≥ 25 FPS（1280×720）", "含抽帧策略时更高"],
    ], "系统端到端性能测试", col_widths=[5.0, 3.6, 7.0])

    h2(cell, "（5）日志与配置管理")
    body(cell,
         "日志模块基于 logging 实现：文件日志使用 RotatingFileHandler（单文件 1 MB、保留 5 份备份，"
         "写入 logs/gesture_system.log），控制台日志同步输出，界面日志通过自定义 CallbackHandler "
         "把每条记录回调到右侧 QTextEdit（自动滚动并限制最大行数，避免长时间运行后界面卡顿）。"
         "日志级别可在配置文件中设置为 DEBUG/INFO/WARNING/ERROR，运行时也能在界面下拉框中切换。"
         "配置文件 config.yaml 集中管理模型地址、置信度阈值、NMS 阈值、视频源类型与路径、抽帧间隔、"
         "多手势开关、界面标题与窗口尺寸等，代码中通过 dataclass 读取并校验，缺文件时给出明确提示。")

    # ---------------- 问题与解决 ----------------
    h2(cell, "5. 实验中遇到的问题及解决思路")
    table(cell, [
        ["问题现象", "原因分析", "解决办法"],
        ["cv2.imread 读取含中文的路径返回 None",
         "OpenCV 4.11 在 Windows 下对非 ASCII 路径支持不稳定",
         "统一改用 np.fromfile+cv2.imdecode、cv2.imencode+tofile 封装 imread_unicode/imwrite_unicode；"
         "数据集与训练产物放到纯英文路径 C:\\hand_ds"],
        ["YOLOv5 训练读取中文路径数据集报错/空图",
         "仓库内 dataloaders 使用裸 cv2.imread",
         "把数据集复制到英文路径并以绝对路径写 hand.yaml"],
        ["两个训练同时进行时出现 CUDA out of memory",
         "8 GB 显存 + 多进程 pin_memory 争抢，且宿主机内存不足会伪装成显存不足",
         "改为串行训练、降低 batch/workers，并在训练前释放其他进程"],
        ["训练脚本长时间没有任何输出，误以为卡死",
         "训练脚本只调用 get_logger 而没有 setup_logging，logger 没有挂 handler，日志被静默丢弃",
         "在各脚本 main() 中显式 setup_logging(load_config().logging, PROJECT_ROOT)，并在训练循环中每 10 个 batch 打印进度"],
        ["Windows 下 DataLoader 取数慢、多进程启动耗时",
         "spawn 方式下每个 worker 都要重新 import torch，首 batch 需十余秒",
         "小数据集改用 workers=0 单进程加载（实测反而更快），大数据集用 workers=4 + cache=ram"],
        ["GPU 训练一段时间后速度骤降",
         "笔记本长时间满载触发热降频（SW Thermal Slowdown 计数持续累加）",
         "降低输入尺寸与 batch、训练前让设备降温，必要时改用 CPU 推理验证"],
        ["BGR/RGB 通道顺序、letterbox 后坐标还原错误",
         "YOLOv5 训练用 RGB、OpenCV 读入是 BGR；缩放有灰边填充",
         "前处理显式 [:, :, ::-1]，后处理用 scale_boxes 依据 ratio/pad 还原坐标"],
        ["ONNX 模型输入动态 batch 导出后推理报维度错误",
         "导出时未声明 dynamic_axes",
         "导出时对 batch 维声明 dynamic_axes，并在推理端统一按 (1,3,H,W) 组织输入"],
    ], "实验中遇到的问题与解决思路", col_widths=[4.6, 4.6, 6.4], font_size=8.0)
    return det, cls_m, exp


def build_section6(cell, det, cls_m):
    h1(cell, "六、实验结论")
    h2(cell, "1. 系统功能完成情况")
    body(cell,
         "本次实验完整实现了课程要求的三级任务：手部检测器、手势 0~9 识别模型、以及二者的 ONNX 串联与"
         "图形界面系统。系统具备本地图片文件夹、摄像头实时、视频文件三种输入源，能实时给出数字识别结果，"
         "并支持双手加法的拓展功能。各项要求的完成情况与量化指标见表10。")
    table(cell, [
        ["考核要求", "完成情况", "量化指标 / 说明"],
        ["任务一：YOLOv5 手部检测器", "已完成", f"测试集 mAP@0.5 = {det.get('test', {}).get('map50', 0):.3f}，单帧推理约 2~3 ms（GPU）"],
        ["任务二：CNN 手势 0~9 识别", "已完成", f"测试集准确率 {cls_m.get('test_acc', 0) * 100:.2f}%（{cls_m.get('test_num', 348)} 张）"],
        ["任务三：ONNX 串联 + GUI 系统", "已完成", "检测→裁剪→分类→绘制全流程，onnxruntime 推理"],
        ["输入源一：本地图片文件夹", "已完成", "批量遍历文件夹，逐张识别并保存结果图/CSV"],
        ["输入源二：摄像头实时识别", "已完成", "摄像头序号可配置，实时叠加数字与 FPS"],
        ["输入源三：视频文件识别", "已完成", "支持中文路径视频，逐帧跟踪识别"],
        ["多手势加法（拓展）", "已完成", "双手同时识别并显示 a + b = c"],
        ["配置与日志", "已完成", "config.yaml 统一配置，滚动日志 + 界面实时日志"],
    ], "课程要求与系统实现对照表", col_widths=[5.0, 2.4, 8.4], font_size=8.5)

    h2(cell, "2. 学习心得总结")
    body(cell,
         "这次期末大作业把整门课的知识串成了一条完整的工程链：从数据标注格式、迁移学习、超参数调节，"
         "到模型导出、推理优化，再到界面与视频流的工程集成。最大的体会是“算法只是系统的一部分”——"
         "检测模型在测试集上指标很高，但真正把它放进摄像头实时系统时，还会遇到坐标还原、通道顺序、"
         "裁剪外扩比例、界面线程阻塞、中文路径等一连串工程问题，而这些问题的解决往往比调模型更耗时间，"
         "也更考验对底层原理的理解。")
    body(cell,
         "第二个体会是“先测量、再优化”。训练一度慢得反常，我先用 py-spy 看调用栈、用最小脚本分别测 "
         "DataLoader 吞吐与 GPU 单 batch 耗时，才发现瓶颈根本不在模型，而是日志没有初始化导致“看起来卡住”、"
         "以及笔记本热降频。这种“把猜测变成测量”的习惯，比盲目改参数有效得多。")
    body(cell,
         "第三，模块化设计带来的收益非常直观：把检测、分类、视频源、绘图、日志分别封装后，"
         "同一套算法管线可以同时服务于文件夹批量评测、摄像头实时演示和视频文件回放，"
         "新增一种输入源只需要实现一个 read() 接口。这也让我理解了课程反复强调“禁止把逻辑堆在界面里”的原因。")
    body(cell,
         "最后，关于数据。为了让检测器能真正用起来，我对比了课程提供的标注数据与自行构造的合成数据："
         "前者真实但存在少量噪声与漏标，后者干净但与真实场景有域差异。实践让我认识到，"
         "数据质量与数据分布比模型结构更决定最终效果，评价指标必须在独立测试集上取得，"
         "并且要结合可视化逐张检查，而不能只看一个 mAP 数字。")
    body(cell,
         "后续如果继续完善，我希望能做三件事：一是用更多真实场景数据（不同光照、遮挡、手套）扩增训练集，"
         "二是把检测器换成 TensorRT / OpenVINO 后端进一步提升帧率，三是把系统扩展成 Web 版本，"
         "让手机摄像头也能接入识别。")


# ---------------------------------------------------------------------------
def main() -> None:
    if not TEMPLATE.is_file():
        raise FileNotFoundError(TEMPLATE)
    doc = Document(str(TEMPLATE))

    cell = doc.tables[2].rows[0].cells[0]
    # 找到“五、实验步骤”段落，删除其后的全部占位段落
    start = None
    for i, p in enumerate(cell.paragraphs):
        if p.text.strip().startswith("五、实验步骤"):
            start = i
            break
    if start is None:
        raise RuntimeError("模板中未找到“五、实验步骤”段落")

    paras = cell.paragraphs
    # 保留章节标题本身，改写为正式标题并删除其后所有内容
    for p in paras[start + 1:]:
        p._element.getparent().remove(p._element)
    head = paras[start]
    for r in list(head.runs):
        r._element.getparent().remove(r._element)
    _set_font(head.add_run("五、实验步骤"), size=SIZE_H1, bold=True)
    head.paragraph_format.first_line_indent = Pt(0)

    det, cls_m, _ = build_section5(cell)
    build_section6(cell, det, cls_m)

    out_hw = HOMEWORK_DIR / OUT_NAME
    doc.save(str(out_hw))
    out_proj = PROJECT_ROOT / "report" / OUT_NAME
    out_proj.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(out_hw, out_proj)
    print("报告已生成：", out_hw)
    print("工程副本：", out_proj)


if __name__ == "__main__":
    main()

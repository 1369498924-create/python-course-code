# -*- coding: utf-8 -*-
"""
根据实验九真实运行结果生成《实验九 用 PyTorch 进行视频处理》学生实验报告。

读取：outputs/demo_run.log、data/predictions.csv、outputs/*.png
输出：实验九报告_方越.docx
"""
import os
from copy import deepcopy

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, Inches
from docx.text.paragraph import Paragraph

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(BASE_DIR, "outputs", "template.docx")
OUT_DOCX = os.path.join(BASE_DIR, "实验九报告_方越.docx")
FLOWCHART = os.path.join(BASE_DIR, "outputs", "flowchart.png")
HEATMAP = os.path.join(BASE_DIR, "outputs", "similarity_heatmap.png")
TIMELINE = os.path.join(BASE_DIR, "outputs", "alignment_timeline.png")
REAL_HEATMAP = os.path.join(BASE_DIR, "outputs", "real_resnet_heatmap.png")

# ----------------------------- 基础工具函数 -----------------------------


def set_para(p, text, size=12, bold=False, font="宋体", color=None,
             align=None, first_indent=True, space_before=0, space_after=0,
             line_spacing=1.5, left_indent=None):
    for r in list(p.runs):
        r._element.getparent().remove(r._element)
    if text:
        run = p.add_run(text)
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = font
        run._element.rPr.rFonts.set(qn("w:eastAsia"), font)
        if color is not None:
            run.font.color.rgb = color
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = line_spacing
    pf.left_indent = Pt(left_indent) if left_indent else None
    if first_indent:
        pf.first_line_indent = Pt(size * 2)
        p.alignment = align if align is not None else WD_ALIGN_PARAGRAPH.JUSTIFY
    else:
        pf.first_line_indent = None
        p.alignment = align if align is not None else WD_ALIGN_PARAGRAPH.JUSTIFY
    return p


def clone_para(p):
    new_p = deepcopy(p._p)
    for tag in ("w:r", "w:hyperlink", "w:bookmarkStart", "w:bookmarkEnd"):
        for el in new_p.findall(qn(tag)):
            new_p.remove(el)
    return Paragraph(new_p, p._parent)


def insert_after(p, text, **kwargs):
    new_p = clone_para(p)
    p._p.addnext(new_p._p)
    set_para(new_p, text, **kwargs)
    return new_p


def add_code(after_p, code):
    last = after_p
    for ln in code.strip("\n").split("\n"):
        new_p = clone_para(after_p)
        last._p.addnext(new_p._p)
        set_para(new_p, ln if ln else " ", size=8.5, font="Consolas",
                 first_indent=False, align=WD_ALIGN_PARAGRAPH.LEFT,
                 line_spacing=1.0, left_indent=10)
        last = new_p
    return last


def drop_next_empty(p, count=1):
    for _ in range(count):
        nxt = p._p.getnext()
        if nxt is None or nxt.tag != qn("w:p"):
            return
        para = Paragraph(nxt, p._parent)
        if para.text.strip() == "" and len(para.runs) == 0:
            nxt.getparent().remove(nxt)
        else:
            return


doc = docx.Document(TEMPLATE)

for p in doc.paragraphs:
    if p.text.strip() == "学生实验报告":
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.first_line_indent = Pt(0)
        p.paragraph_format.left_indent = Pt(0)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for r in p.runs:
            r.font.size = Pt(36)
            r.font.bold = True
            r.font.name = "黑体"
            r._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")

body = doc.tables[2].cell(0, 0)


def find(keyword, startswith=False):
    for p in body.paragraphs:
        if startswith:
            if p.text.strip().startswith(keyword):
                return p
        elif keyword in p.text:
            return p
    raise KeyError(keyword)


def add_table_after(p, rows, widths=None, font_size=9):
    t = body.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    for i, vals in enumerate(rows):
        for j, txt in enumerate(vals):
            cp = t.cell(i, j).paragraphs[0]
            set_para(cp, str(txt), size=font_size, bold=(i == 0),
                     first_indent=False,
                     align=WD_ALIGN_PARAGRAPH.CENTER if (i == 0 or j != 1)
                     else WD_ALIGN_PARAGRAPH.LEFT, line_spacing=1.0)
    p._p.addnext(t._tbl)
    if widths:
        from docx.oxml import OxmlElement
        tbl = t._tbl
        t.autofit = False
        grid = tbl.find(qn("w:tblGrid"))
        for gc, w in zip(grid.findall(qn("w:gridCol")), widths):
            gc.set(qn("w:w"), str(int(w * 1440)))
        tblPr = tbl.tblPr
        tw = tblPr.find(qn("w:tblW"))
        if tw is None:
            tw = OxmlElement("w:tblW")
            tblPr.append(tw)
        tw.set(qn("w:w"), str(int(sum(widths) * 1440)))
        tw.set(qn("w:type"), "dxa")
        for j, w in enumerate(widths):
            for row in t.rows:
                row.cells[j].width = Inches(w)
    anchor = clone_para(p)
    t._tbl.addnext(anchor._p)
    set_para(anchor, "", size=1, first_indent=False, line_spacing=1.0)
    return anchor


def add_image_after(p, img_path, width=5.6, caption=None):
    cursor = insert_after(p, "", first_indent=False,
                          align=WD_ALIGN_PARAGRAPH.CENTER)
    if os.path.exists(img_path):
        cursor.add_run().add_picture(img_path, width=Inches(width))
    if caption:
        cursor = insert_after(cursor, caption, size=10.5, first_indent=False,
                              align=WD_ALIGN_PARAGRAPH.CENTER, space_before=2,
                              space_after=4)
    return cursor


# ----------------------------- 封面信息表 -----------------------------
info_table = doc.tables[0]
for row in info_table.rows:
    for c in row.cells:
        for p in c.paragraphs:
            if "××班" in p.text:
                set_para(p, "2班", size=10.5, first_indent=False,
                         align=WD_ALIGN_PARAGRAPH.CENTER)
            elif "×××（得分" in p.text:
                set_para(p, "方越（得分：  ）", size=10.5, first_indent=False,
                         align=WD_ALIGN_PARAGRAPH.CENTER)
            elif p.text.strip() == "×××":
                set_para(p, "2024900226", size=10.5, first_indent=False,
                         align=WD_ALIGN_PARAGRAPH.CENTER)

# ----------------------------- 三、实验原理：补充公式推导 -----------------------------
anchor = find("两级结构先用低成本距离指标保证召回")
cursor = insert_after(anchor, "7. 关键公式与符号说明", size=10.5, bold=True,
                      first_indent=False, space_before=6, space_after=2)
cursor = insert_after(cursor,
    "（1）余弦相似度与余弦距离。对两个 d 维特征向量 x、y，余弦相似度衡量方向一致性："
    "sim(x, y) = cosθ = (x·y) / (‖x‖₂·‖y‖₂)；余弦距离 d(x, y) = 1 − sim(x, y)。"
    "相似度越接近 1，两帧画面越相似；距离越接近 0，越相似。")
cursor = insert_after(cursor,
    "（2）L2 归一化。对特征向量做单位化：x̂ = x / ‖x‖₂，归一化后 ‖x̂‖₂ = 1；"
    "此时余弦相似度可直接由内积计算：sim(x, y) = x̂·ŷ，省去分母上的范数计算，"
    "也避免特征向量整体幅值干扰相似度度量。")
cursor = insert_after(cursor,
    "（3）ResNet-18 与残差结构。ResNet-18 由 17 个卷积层与 1 个全连接层组成，"
    "残差块的输出为 H(x) = F(x) + x（捷径连接），把学习目标从直接拟合 H(x) 变为拟合残差 F(x)，"
    "缓解深层网络的梯度退化与退化问题；本实验取 layer4 最后一个残差块的输出，"
    "经全局平均池化（GAP）展平为 512 维帧向量。")
cursor = insert_after(cursor,
    "（4）DAG 最长路径对齐。把相似度达标的帧对 (q, r) 作为有向无环图节点；"
    "若两节点在 query、refer 两个维度序号均递增且跨度不超过 max_step，则连一条有向边，"
    "边权为该帧对的余弦相似度；在图上求累计边权最大的最长路径，路径上的帧对序列即为"
    "符合时序顺序的最优对齐，路径相似度之和作为对齐得分。")
cursor = insert_after(cursor,
    "（5）两级筛选的计算量。初筛对每条 query 遍历全部 refer，对每帧取最近邻余弦距离并求和排序，"
    "属于低成本全局粗排；细筛只对初筛保留的 Top20 候选构建对齐图并求最长路径，"
    "避免在全部长视频上重复做高成本的时序对齐，兼顾召回率与匹配精度。")

cursor = insert_after(cursor, "表 1  常见侵权变换类型及其对特征匹配的影响", size=10.5,
                      bold=True, first_indent=False,
                      align=WD_ALIGN_PARAGRAPH.CENTER, space_before=4, space_after=2)
cursor = add_table_after(cursor, [
    ("变换类型", "具体示例", "对特征匹配的影响"),
    ("插入模板", "标题、商标、水印、小动画", "局部遮挡画面，需要对局部遮挡鲁棒的特征"),
    ("质量降低", "模糊、丢帧、对比度/分辨率/码率下降", "细节丢失，边缘与纹理特征变弱"),
    ("四周剪裁", "每边不超过 20% 的裁剪", "局部内容缺失，要求特征对裁剪不敏感"),
    ("混剪 / 画中画", "多段拼接、小窗叠加画面", "场景混杂，单帧包含多个来源内容"),
    ("色彩与几何", "gamma 变换、平移、镜像、背景虚化、帧率变换", "颜色分布与几何形变扰动，影响帧对齐"),
], widths=[1.3, 2.0, 3.0])

# ----------------------------- 四、实验仪器设备 -----------------------------
p = find("四、实验仪器设备")
set_para(p, "四、实验仪器设备", size=12, bold=True, first_indent=False, space_before=6)

p_hw = find("1．硬件设备")
set_para(p_hw,
    "1．硬件设备：CPU 为 13th Gen Intel Core i7-13700H，内存 15.8GB；"
    "显卡为 NVIDIA GeForce RTX 4060 Laptop GPU，PyTorch 检测到 CUDA 可用（设备 cuda:0），"
    "用于 ResNet-18 帧特征批量提取的 GPU 加速。")
p_os = find("操作系统：")
set_para(p_os, "操作系统：Windows 11（64 位）。")
p_sw = find("编程语言及框架：")
set_para(p_sw,
    "编程语言及框架：Python 3.12.7；PyTorch 2.6.0+cu124、torchvision 0.21.0+cu124；"
    "另需 NumPy 2.5.5、SciPy 1.18.1、Pillow 12.3.0、networkx 3.7、pandas 3.0.6、"
    "tqdm 4.70.1、OpenCV 4.11.0。本机未安装 FFmpeg/ffprobe，关键帧抽取由 OpenCV 均匀抽帧兜底。")

# ----------------------------- 五、实验步骤：流程与模块 -----------------------------
p_code = find("实验代码（要求注释核心代码、核心模块）")
set_para(p_code, "实验代码（要求注释核心代码、核心模块）：", size=12,
         first_indent=False, space_before=6)
drop_next_empty(p_code, 3)

cursor = insert_after(p_code,
    "本实验完整流水线如图 1 所示：先准备 query 短视频与 refer 长视频，抽取关键帧并记录时间戳，"
    "用预训练 ResNet-18 提取 512 维帧特征并做 L2 归一化，再计算帧间余弦相似度矩阵，"
    "经过“初筛 Top20 + DAG 帧级对齐细筛”两级匹配，输出匹配的版权长视频与起止时间段。")
cursor = add_image_after(cursor, FLOWCHART, width=6.2,
                         caption="图 1  短视频版权检测整体流水线框图")

cursor = insert_after(cursor, "表 2  工程模块职责与对应教材章节", size=10.5, bold=True,
                      first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER,
                      space_before=4, space_after=2)
cursor = add_table_after(cursor, [
    ("文件", "对应章节", "模块职责"),
    ("config.py", "14.3 / 14.4", "集中管理路径、图像尺寸、批大小、特征维度与匹配阈值"),
    ("dataset.py", "14.2.1", "MyDataset 继承 Dataset，封装帧图片读取与预处理"),
    ("keyframe_extractor.py", "14.2.2", "FFmpeg/ffprobe 抽 I 帧与时间戳，OpenCV 兜底"),
    ("feature_extractor.py", "14.3.1", "Img2Vec：ResNet-18 前向钩子提取 512 维帧特征"),
    ("similarity.py", "14.3.2 / 14.3.3", "L2 归一化、余弦相似度与余弦距离矩阵"),
    ("frame_alignment.py", "14.3.4", "DAG 最长路径帧级对齐 get_frame_alignment"),
    ("train.py", "14.4.1", "初筛 + 细筛两级筛选，输出匹配视频与起止时间段"),
    ("main.py", "全章", "真实数据 / 内置演示两种运行入口"),
], widths=[1.9, 1.4, 3.0])

# ----------------------------- 八部分核心代码 -----------------------------
cursor = insert_after(cursor, "（一）准备与依赖安装", size=10.5, bold=True,
                      first_indent=False, space_before=6, space_after=2)
cursor = insert_after(cursor,
    "工程按功能拆分为 config.py（全局配置）、dataset.py（数据集封装）、"
    "keyframe_extractor.py（关键帧抽取）、feature_extractor.py（ResNet-18 帧特征）、"
    "similarity.py（L2 归一化与相似度）、frame_alignment.py（DAG 帧级对齐）、"
    "train.py（两级筛选）、main.py（主程序）。先安装依赖并导入实验所需模块：")
cursor = add_code(cursor, """
# requirements.txt
torch>=2.0 ; torchvision>=0.15 ; numpy>=1.24 ; scipy>=1.10
Pillow>=9.0 ; networkx>=3.0 ; pandas>=2.0 ; tqdm>=4.65 ; opencv-python>=4.8

# config.py —— 全局配置：路径、模型参数与匹配阈值，便于统一调参与复现
from pathlib import Path
DATA_ROOT = Path("./data")
QUERY_DIR = DATA_ROOT / "query"      # 侵权短视频 MP4
REFER_DIR = DATA_ROOT / "refer"       # 版权长视频 MP4
FRAME_ROOT = Path("./frames")         # 关键帧输出目录
IMG_SIZE = 224                       # ResNet-18 输入尺寸
BATCH_SIZE = 16                       # 特征抽取批大小
FEATURE_DIM = 512                     # ResNet-18 layer4 输出维度
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD  = [0.229, 0.224, 0.225]
PRE_TOP_K = 20      # 初筛：保留相似度最高的前 K 个版权视频
FRAME_TOP_K = 3     # 细筛：每帧在参考视频中取前 K 个候选匹配帧
MIN_SIM = 0.85      # 帧级匹配最低余弦相似度
MAX_STEP = 10       # 对齐路径中两帧允许的最大序号跨度
""")

cursor = insert_after(cursor, "（二）数据集读取 MyDataset", size=10.5, bold=True,
                      first_indent=False, space_before=6, space_after=2)
cursor = insert_after(cursor,
    "MyDataset 继承 torch.utils.data.Dataset，重写 __init__、__len__、__getitem__；"
    "帧图片统一转 RGB，避免灰度图或带透明通道图片造成通道数不一致，再交由 transforms 完成预处理。")
cursor = add_code(cursor, '''
# dataset.py
import numpy as np
from PIL import Image
from torch.utils.data import Dataset


class MyDataset(Dataset):
    """帧图片数据集。"""
    def __init__(self, img_paths, labels=None, transform=None):
        self.img_paths = list(img_paths)
        if labels is None:
            # 版权检测场景帧本身不带分类标签，默认填 0
            self.labels = np.zeros(len(self.img_paths), dtype=np.int64)
        else:
            self.labels = np.asarray(labels, dtype=np.int64)
        self.transform = transform

    def __len__(self):
        return len(self.img_paths)

    def __getitem__(self, index):
        # 统一转 RGB，避免灰度 / 透明通道造成通道数不一致
        img = Image.open(self.img_paths[index]).convert("RGB")
        if self.transform is not None:
            img = self.transform(img)
        return img, int(self.labels[index])
''')

cursor = insert_after(cursor, "（三）视频关键帧提取", size=10.5, bold=True,
                      first_indent=False, space_before=6, space_after=2)
cursor = insert_after(cursor,
    "KeyFrameExtractor 优先用 FFmpeg 的 select=eq(pict_type\\,I) 过滤器抽取 I 帧（关键帧），"
    "再用 ffprobe 读取 pkt_pts_time 与 pict_type 筛出 I 帧时间戳；本机未安装 FFmpeg 时，"
    "自动回退 OpenCV 按固定间隔均匀抽帧并按 fps 换算时间戳，保证代码在缺少外部工具时仍可运行。")
cursor = add_code(cursor, '''
# keyframe_extractor.py（FFmpeg 核心部分）
import glob, os, shutil, subprocess
from pathlib import Path
import numpy as np

try:
    import cv2
    _HAS_CV2 = True
except ImportError:
    _HAS_CV2 = False


class KeyFrameExtractor:
    def __init__(self, frame_root, sample_interval=1):
        self.frame_root = Path(frame_root)
        self.frame_root.mkdir(parents=True, exist_ok=True)
        self.sample_interval = sample_interval
        # 检测 ffmpeg / ffprobe 是否在系统 PATH 中
        self.has_ffmpeg = (shutil.which("ffmpeg") is not None
                           and shutil.which("ffprobe") is not None)

    @staticmethod
    def get_videos(path):
        return sorted(glob.glob(os.path.join(str(path), "*.mp4")))

    def _extract_by_ffmpeg(self, video_path, video_id, frame_dir):
        # 1) 抽取 I 帧图片（过滤器中逗号需转义）
        image_pattern = str(frame_dir / f"{video_id}_%05d.jpg")
        frame_cmd = [
            "ffmpeg", "-y", "-i", video_path,
            "-vf", r"select=eq(pict_type\\,I)",
            "-vsync", "vfr", "-qscale:v", "2",
            "-f", "image2", image_pattern,
        ]
        subprocess.run(frame_cmd, check=True, capture_output=True, text=True)

        # 2) ffprobe 读取每帧时间戳与帧类型，筛出 I 帧时间
        probe_cmd = [
            "ffprobe", "-i", video_path, "-v", "quiet",
            "-select_streams", "v",
            "-show_entries", "frame=pkt_pts_time,pict_type",
            "-of", "csv=p=0",
        ]
        proc = subprocess.run(probe_cmd, check=True, capture_output=True, text=True)
        timestamps = []
        for line in proc.stdout.splitlines():
            parts = [x for x in line.split(",") if x]
            if len(parts) >= 2 and parts[1].strip() == "I":
                timestamps.append(float(parts[0]))
        return timestamps

    def extract(self, video_path):
        video_id = Path(video_path).stem
        frame_dir = self.frame_root / video_id
        frame_dir.mkdir(parents=True, exist_ok=True)
        if self.has_ffmpeg:
            timestamps = self._extract_by_ffmpeg(video_path, video_id, frame_dir)
        else:  # 兜底：OpenCV 均匀抽帧
            timestamps = self._extract_by_opencv(video_path, video_id, frame_dir)
        frame_paths = sorted(frame_dir.glob(f"{video_id}_*.jpg"))
        n = min(len(frame_paths), len(timestamps))  # 帧与时间戳按较短者对齐
        return frame_paths[:n], timestamps[:n]
''')

cursor = insert_after(cursor, "（四）ResNet-18 帧特征提取（Img2Vec）", size=10.5, bold=True,
                      first_indent=False, space_before=6, space_after=2)
cursor = insert_after(cursor,
    "Img2Vec 加载预训练 ResNet-18，注册前向钩子（forward hook）捕获 layer4 输出；"
    "批量推理时关闭梯度，钩子输出脱离计算图后转 NumPy，经全局平均池化得到 (N, 512) 特征矩阵。")
cursor = add_code(cursor, '''
# feature_extractor.py
import numpy as np
import torch
from torch.utils.data import DataLoader
from torchvision import models, transforms
from tqdm import tqdm

import config
from dataset import MyDataset


class Img2Vec:
    """图片 -> 512 维特征向量。"""
    def __init__(self, model_name="resnet18", batch_size=config.BATCH_SIZE):
        self.device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
        self.batch_size = batch_size
        # 新版 torchvision 使用枚举权重，避免 weights 字符串告警
        weights = models.ResNet18_Weights.DEFAULT if model_name == "resnet18" else None
        self.model = models.resnet18(weights=weights)
        self.extraction_layer = self.model.layer4   # 取最后一个残差块输出
        self.model.to(self.device)
        self.model.eval()
        # 图像标准化：缩放 -> 张量化 -> ImageNet 均值方差归一化
        self.transformer = transforms.Compose([
            transforms.Resize((config.IMG_SIZE, config.IMG_SIZE)),
            transforms.ToTensor(),
            transforms.Normalize(config.IMAGENET_MEAN, config.IMAGENET_STD),
        ])

    def get_vec(self, img_paths):
        img_paths = list(img_paths)
        if len(img_paths) == 0:
            return np.zeros((0, config.FEATURE_DIM), dtype=np.float32)
        data_loader = DataLoader(
            MyDataset(img_paths, transform=self.transformer),
            batch_size=self.batch_size, shuffle=False,
            num_workers=0,                       # Windows 下设 0 更稳
            pin_memory=self.device.type == "cuda",
        )
        embeddings = []

        def _append_data(module, inp, output):
            # 钩子捕获层输出，脱离计算图后转 numpy
            embeddings.append(output.detach().cpu().numpy())

        handle = self.extraction_layer.register_forward_hook(_append_data)
        with torch.no_grad():
            for batch_x, _ in tqdm(data_loader, desc="提取帧特征", leave=False):
                self.model(batch_x.to(self.device))
        handle.remove()

        features = np.concatenate(embeddings, axis=0)
        # layer4 输出 (N,512,H,W)，全局平均池化后展平为 (N,512)
        features = features.mean(axis=(2, 3))
        return features.astype(np.float32)
''')

cursor = insert_after(cursor, "（五）L2 归一化与相似度匹配", size=10.5, bold=True,
                      first_indent=False, space_before=6, space_after=2)
cursor = insert_after(cursor,
    "l2_normalize 按行做单位化，零向量单独保护避免除零；cal_sims 基于 cdist 余弦距离得到相似度并降序排列；"
    "cal_dists 基于归一化向量内积得到距离并升序排列。归一化后内积即余弦相似度。")
cursor = add_code(cursor, '''
# similarity.py
import numpy as np
from scipy.spatial.distance import cdist


def l2_normalize(features):
    """L2 归一化：缩放到单位长度，零范数单独保护避免除零。"""
    features = np.asarray(features, dtype=np.float32)
    if features.ndim == 1:
        features = features.reshape(1, -1)
    norms = np.linalg.norm(features, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (features / norms).astype(np.float32)


def cal_sims(query_features, refer_features):
    """余弦距离 -> 相似度，按相似度降序排列。"""
    dist = cdist(query_features, refer_features, metric="cosine")
    dist = np.nan_to_num(dist, nan=1.0, posinf=1.0, neginf=1.0)
    sim = 1.0 - dist
    sorted_sims = []
    for i in range(sim.shape[0]):
        order = np.argsort(sim[i])[::-1]
        sorted_sims.append([(int(j), float(sim[i, j])) for j in order])
    return sorted_sims, sim


def cal_dists(query_features, refer_features):
    """归一化后内积即相似度，距离 = 1 - 相似度，按距离升序排列。"""
    sims = np.dot(query_features, refer_features.T)
    unsorted_dists = 1.0 - sims
    idxs = np.argsort(unsorted_dists, axis=1)
    rows = np.dot(
        np.arange(idxs.shape[0]).reshape((idxs.shape[0], 1)),
        np.ones((1, idxs.shape[1]), dtype=int),
    )
    sorted_dists = unsorted_dists[rows, idxs]
    return idxs, unsorted_dists, sorted_dists
''')

cursor = insert_after(cursor, "（六）帧级对齐：DAG 最长路径", size=10.5, bold=True,
                      first_indent=False, space_before=6, space_after=2)
cursor = insert_after(cursor,
    "get_frame_alignment 为相似度达标的帧对建立节点（含虚拟源点与汇点），按“query/refer 序号均递增、"
    "跨度不超过 max_step”连接有向边，边权为帧对相似度；最后用 networkx.dag_longest_path 求最长路径，"
    "路径上的帧对序列即为最优帧级对齐。")
cursor = add_code(cursor, '''
# frame_alignment.py
import networkx as nx
from similarity import cal_dists


def get_frame_alignment(query_features, refer_features,
                        top_K=5, min_sim=0.80, max_step=10):
    node_pair2id, node_id2pair = {}, {}
    node_id2pair[0] = (-1, -1)          # 虚拟源点
    node_pair2id[(-1, -1)] = 0
    node_num = 1
    DG = nx.DiGraph()
    DG.add_node(0)

    idxs, unsorted_dists, sorted_dists = cal_dists(query_features, refer_features)
    nq, nr = query_features.shape[0], refer_features.shape[0]

    # 1) 相似度达标的帧对建立为 DAG 节点
    for qf_idx in range(nq):
        for i in range(top_K):
            rf_idx = int(idxs[qf_idx][i])
            sim = 1.0 - sorted_dists[qf_idx][i]
            if sim < min_sim:
                break
            node_id2pair[node_num] = (qf_idx, rf_idx)
            node_pair2id[(qf_idx, rf_idx)] = node_num
            DG.add_node(node_num)
            node_num += 1

    # 2) 虚拟汇点
    sink_pair = (nq, nr)
    node_id2pair[node_num] = sink_pair
    node_pair2id[sink_pair] = node_num
    DG.add_node(node_num)
    sink_id, node_num = node_num, node_num + 1

    # 3) 连边：两个维度序号均递增，且跨度不超过 max_step
    for i in range(0, node_num - 1):
        for j in range(i + 1, node_num - 1):
            pi, pj = node_id2pair[i], node_id2pair[j]
            if (pj[0] > pi[0] and pj[1] > pi[1]
                    and pj[0] - pi[0] <= max_step
                    and pj[1] - pi[1] <= max_step):
                qf_idx, rf_idx = pj
                DG.add_edge(i, j, weight=1.0 - unsorted_dists[qf_idx][rf_idx])

    # 4) 内部节点 -> 汇点
    for i in range(0, node_num - 1):
        pi, pj = node_id2pair[i], node_id2pair[sink_id]
        if (pj[0] > pi[0] and pj[1] > pi[1]
                and pj[0] - pi[0] <= max_step
                and pj[1] - pi[1] <= max_step):
            DG.add_edge(i, sink_id, weight=0.0)

    # 5) DAG 最长路径
    longest_path = nx.dag_longest_path(DG)
    if 0 in longest_path:
        longest_path.remove(0)
    if sink_id in longest_path:
        longest_path.remove(sink_id)

    path_query = [node_id2pair[n][0] for n in longest_path]
    path_refer = [node_id2pair[n][1] for n in longest_path]
    score = sum(1.0 - unsorted_dists[q][r]
                for q, r in zip(path_query, path_refer))
    return path_query, path_refer, float(score)
''')

cursor = insert_after(cursor, "（七）两级筛选训练函数", size=10.5, bold=True,
                      first_indent=False, space_before=6, space_after=2)
cursor = insert_after(cursor,
    "train() 先对每条 query 遍历全部 refer，按每帧最近邻距离之和升序初筛；再对前 PRE_TOP_K 个候选做"
    "帧级对齐，记录起止毫秒与对齐得分，按得分降序取最优；未找到达标对齐时标记为未匹配。")
cursor = add_code(cursor, '''
# train.py
import numpy as np
import config
from similarity import cal_dists
from frame_alignment import get_frame_alignment


def train(vid2features, query_vids, refer_vids,
          query_fid2time, refer_fid2time,
          pre_top_k=config.PRE_TOP_K, frame_top_k=config.FRAME_TOP_K,
          min_sim=config.MIN_SIM, max_step=config.MAX_STEP):
    test_query_ans = {}
    for q_vid in query_vids:
        q_feat = vid2features[q_vid]
        q_times = query_fid2time[q_vid]
        q_ans = []

        # 初筛：每帧最近邻余弦距离求和，距离越小越相似
        r_scores = []
        for r_vid in refer_vids:
            _, _, sorted_dists = cal_dists(q_feat, vid2features[r_vid])
            score = float(np.sum(sorted_dists[:, 0]))
            r_scores.append((score, r_vid))
        r_scores.sort(key=lambda x: x[0])

        # 细筛：对初筛前 K 个候选做帧级对齐
        for k, (_, r_vid) in enumerate(r_scores):
            if k >= pre_top_k:
                break
            r_feat = vid2features[r_vid]
            r_times = refer_fid2time[r_vid]
            path_q, path_r, align_score = get_frame_alignment(
                q_feat, r_feat,
                top_K=frame_top_k, min_sim=min_sim, max_step=max_step,
            )
            if len(path_q) > 0:
                time_q = [int(q_times[i] * 1000) for i in path_q]
                time_r = [int(r_times[i] * 1000) for i in path_r]
                q_ans.append((align_score, r_vid, time_q[0], time_q[-1],
                              time_r[0], time_r[-1], list(zip(path_q, path_r))))

        q_ans.sort(key=lambda x: x[0], reverse=True)
        if q_ans:
            best = q_ans[0]
            test_query_ans[q_vid] = (best[1], (best[2], best[3]),
                                     (best[4], best[5]), best[0], best[6])
        else:
            test_query_ans[q_vid] = (None, None, None, 0.0, [])
    return test_query_ans
''')

cursor = insert_after(cursor, "（八）主程序", size=10.5, bold=True,
                      first_indent=False, space_before=6, space_after=2)
cursor = insert_after(cursor,
    "真实数据流程：抽取 query/refer 关键帧 → ResNet-18 提取特征并 L2 归一化 → 两级筛选 → "
    "结果写入 predictions.csv；未提供真实数据时用 --demo 运行内置模拟数据，验证完整流水线。")
cursor = add_code(cursor, '''
# main.py（真实数据流程）
def run_real(data_root, frames_root, batch_size):
    data_root = Path(data_root)
    query_dir, refer_dir = data_root / "query", data_root / "refer"
    extractor = KeyFrameExtractor(frames_root)
    q_frames, q_times = extractor.extract_all(query_dir)
    r_frames, r_times = extractor.extract_all(refer_dir)
    if not q_frames or not r_frames:
        raise FileNotFoundError("未找到 MP4 视频，可改用 --demo 跑通流程。")

    encoder = Img2Vec(batch_size=batch_size)
    vid2features = {}
    for frames in (q_frames, r_frames):
        for vid, paths in frames.items():
            vid2features[vid] = l2_normalize(encoder.get_vec(paths))

    results = train(vid2features, list(q_frames), list(r_frames),
                    q_times, r_times)
    save_results(results, data_root / "predictions.csv")
    return results

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="实验九：PyTorch 视频版权检测")
    parser.add_argument("--demo", action="store_true", help="内置模拟数据跑通流程")
    parser.add_argument("--data-root", default=str(config.DATA_ROOT))
    parser.add_argument("--frames-root", default=str(config.FRAME_ROOT))
    parser.add_argument("--batch-size", type=int, default=config.BATCH_SIZE)
    args = parser.parse_args()
    if args.demo:
        run_demo(args.batch_size)
    else:
        run_real(args.data_root, args.frames_root, args.batch_size)

# 运行方式：
#   python main.py --demo                      # 内置演示数据跑通流水线
#   python main.py --data-root ./data          # 真实 / 合成视频数据集
''')

# ----------------------------- 实验结果 -----------------------------
p_res = find("实验结果（包括图）")
set_para(p_res, "实验结果（包括图）：", size=12, first_indent=False, space_before=6)
drop_next_empty(p_res, 4)
cursor = p_res

# 5.1 内置演示
cursor = insert_after(cursor, "1. 内置演示流水线（直方图特征验证流程连通性）", size=10.5,
                      bold=True, first_indent=False, space_before=4, space_after=2)
cursor = insert_after(cursor,
    "本机未提供 CCF 真实视频数据集，先用程序内置演示数据跑通完整流水线：自动生成 3 条侵权短视频"
    "（q1、q2、q3）与 3 条版权长视频（r1、r2、r3），其中 r2 复制了 q1 的第 2~7 帧并叠加少量噪声，"
    "模拟“长视频包含侵权片段”。演示模式采用 RGB 颜色直方图作为轻量可分特征（真实数据走 ResNet-18 语义特征），"
    "运行命令 python main.py --demo，控制台真实输出如下：")
cursor = add_code(cursor, """
==> 演示数据目录：C:\\Users\\...\\Temp\\video_demo_kh_ak13r
[匹配] q1  ->  r2  得分=2.991  query[500-3000ms]  refer[1000-3000ms]
[未匹配] q2 未找到相似度达标的版权长视频
[未匹配] q3 未找到相似度达标的版权长视频
==> 演示真值：q1 对应 r2（含复制片段）；预期 q1 -> r2
""")

cursor = insert_after(cursor, "表 3  实验环境与主要依赖版本", size=10.5, bold=True,
                      first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER,
                      space_before=4, space_after=2)
cursor = add_table_after(cursor, [
    ("项目", "取值"),
    ("操作系统", "Windows 11（64 位）"),
    ("Python", "3.12.7"),
    ("PyTorch / torchvision", "2.6.0+cu124 / 0.21.0+cu124（CUDA 可用，设备 cuda:0）"),
    ("NumPy / SciPy", "2.5.5 / 1.18.1"),
    ("Pillow / networkx / pandas", "12.3.0 / 3.7 / 3.0.6"),
    ("tqdm / OpenCV", "4.70.1 / 4.11.0"),
    ("FFmpeg / ffprobe", "未安装，关键帧由 OpenCV 均匀抽帧兜底"),
], widths=[2.3, 3.6])

cursor = insert_after(cursor, "表 4  演示数据视频级余弦相似度矩阵", size=10.5, bold=True,
                      first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER,
                      space_before=4, space_after=2)
cursor = add_table_after(cursor, [
    ("query \\ refer", "r1", "r2", "r3"),
    ("q1", "0.005", "0.996", "0.033"),
    ("q2", "0.005", "0.334", "0.040"),
    ("q3", "0.005", "0.068", "0.355"),
], widths=[1.8, 1.4, 1.4, 1.4])

cursor = add_image_after(cursor, HEATMAP, width=5.2,
                         caption="图 2  演示数据视频级余弦相似度矩阵热力图")
cursor = add_image_after(cursor, TIMELINE, width=6.0,
                         caption="图 3  最优匹配 q1 → r2 的帧级对齐时序示意图")

cursor = insert_after(cursor, "表 5  演示数据匹配结果（predictions.csv）", size=10.5, bold=True,
                      first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER,
                      space_before=4, space_after=2)
cursor = add_table_after(cursor, [
    ("query_video", "refer_video", "query_ms", "refer_ms", "score"),
    ("q1", "r2", "500-3000", "1000-3000", "2.9912"),
    ("q2", "未匹配", "—", "—", "0.0000"),
    ("q3", "未匹配", "—", "—", "0.0000"),
], widths=[1.4, 1.3, 1.3, 1.3, 1.1])

# 5.2 合成视频 ResNet 真实流程
cursor = insert_after(cursor, "2. 合成视频 ResNet-18 特征真实流程", size=10.5,
                      bold=True, first_indent=False, space_before=8, space_after=2)
cursor = insert_after(cursor,
    "为验证真实数据流程（OpenCV 抽帧 → ResNet-18 语义特征 → L2 归一化 → 两级筛选），"
    "用 make_demo_videos.py 生成 3 条 query、3 条 refer 合成 MP4：r2 的第 6~15 帧插入与 q1 同源的红色片段"
    "（叠加噪声与轻微裁剪），q2、q3 为无同源片段的绿、蓝场景。运行 python main.py --data-root ./data，"
    "关键帧由 OpenCV 均匀抽取，帧特征由 RTX 4060 上的 ResNet-18 批量提取。")

cursor = insert_after(cursor, "表 6  ResNet-18 特征视频级余弦相似度矩阵（合成视频）", size=10.5,
                      bold=True, first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER,
                      space_before=4, space_after=2)
cursor = add_table_after(cursor, [
    ("query \\ refer", "r1", "r2", "r3"),
    ("q1", "0.679", "0.880", "0.682"),
    ("q2", "0.834", "0.830", "0.835"),
    ("q3", "0.805", "0.802", "0.809"),
], widths=[1.8, 1.4, 1.4, 1.4])

cursor = add_image_after(cursor, REAL_HEATMAP, width=5.2,
                         caption="图 4  ResNet-18 特征视频级相似度矩阵（合成视频）")

cursor = insert_after(cursor, "表 7  真实流程匹配结果（data/predictions.csv）", size=10.5,
                      bold=True, first_indent=False, align=WD_ALIGN_PARAGRAPH.CENTER,
                      space_before=4, space_after=2)
cursor = add_table_after(cursor, [
    ("query_video", "refer_video", "query_ms", "refer_ms", "score"),
    ("q1", "r2", "600-1000", "466-1000", "4.5683"),
    ("q2", "r1", "800-1266", "666-1266", "3.4281"),
    ("q3", "未匹配", "—", "—", "0.0000"),
], widths=[1.4, 1.3, 1.3, 1.3, 1.1])

cursor = insert_after(cursor,
    "结果分析：q1 在 ResNet 特征下与 r2 的相似度 0.880，为 q1 各候选中最高，正确命中同源片段 r2；"
    "q3 未找到相似度达标的长视频。q2 被粗排到 r1，但表 6 中 q2 对三个 refer 的相似度接近"
    "（0.830~0.835），区分度不足——这是因为合成画面为纯色加简单形状、缺乏真实纹理与语义细节，"
    "预训练 ResNet-18 特征在这类合成帧上存在一定程度的特征坍缩。该现象也说明：演示/合成数据只用于验证"
    "流水线连通性与对齐逻辑，真实版权检测需在 CCF 真实视频上评测，并结合真实画面调优阈值。")

# ----------------------------- 遇到的问题 -----------------------------
p_q1 = find("1.问题一")
set_para(p_q1,
    "1.问题一：本机未安装 FFmpeg/ffprobe，按指导书优先调用 FFmpeg 抽取 I 帧的流程无法直接执行；"
    "且 FFmpeg 过滤器 select=eq(pict_type\\,I) 中的逗号若不转义，会被命令行解析报错。", space_before=6)
p_a1 = find("解决方法及关键结论", startswith=True)
set_para(p_a1,
    "解决方法及关键结论：KeyFrameExtractor 在初始化时用 shutil.which 检测 ffmpeg/ffprobe 是否存在，"
    "缺失时自动回退 OpenCV 按固定间隔均匀抽帧，并用 cv2.VideoCapture 读取 fps 换算每帧时间戳；"
    "FFmpeg 命令以参数列表形式传给 subprocess.run（不经 shell 字符串），过滤器逗号做转义处理，"
    "避免空格与特殊字符导致的解析失败。关键结论：关键帧抽取做了 FFmpeg / OpenCV 双路兜底，"
    "外部工具链缺失不应阻塞主流程；帧图片与时间戳按序号对齐并按较短者截断，避免错位。")

answers = [p for p in body.paragraphs if p.text.strip().startswith("解决方法及关键结论")]
p_q2 = find("2.问题二")
set_para(p_q2,
    "2.问题二：Windows 环境下 DataLoader 多进程（num_workers>0）容易因进程启动与共享内存问题报错；"
    "ResNet layer4 输出形状为 (N, 512, H, W)，直接展平维度不稳定；零范数向量做 L2 归一化会出现除零。")
set_para(answers[1],
    "解决方法及关键结论：DataLoader 置 num_workers=0，pin_memory 仅在 CUDA 下开启；钩子取出 layer4 输出后"
    "先在空间维做全局平均池化 mean(axis=(2,3)) 得到 (N, 512)；l2_normalize 中把零范数置 1 避免除零，"
    "并用 np.nan_to_num 处理余弦距离中的 NaN / Inf。关键结论：对空帧列表、零范数、空向量等边界情况"
    "做保护，才能让流水线在异常输入下不崩溃。")

p_q3 = find("3.问题三")
set_para(p_q3,
    "3.问题三：演示用纯色加随机噪声的合成帧，直接送预训练 ResNet-18 容易出现特征坍缩"
    "（不同合成帧特征接近、可分性差）；首次加载预训练权重还需联网下载，课堂环境可能受限。")
set_para(answers[2],
    "解决方法及关键结论：演示模式改用 RGB 三通道颜色直方图作为轻量、可分的演示特征，"
    "真实数据流程仍走 ResNet-18 语义特征；另用随机权重实例化 ResNet-18 验证前向钩子与池化输出"
    "形状为 (N, 512)、设备为 cuda:0，确认特征模块本身正确。关键结论：演示特征只用于验证流水线连通性"
    "与对齐逻辑，不代表真实视频上的精度；正式评测应使用 CCF 真实视频与 ResNet-18 语义特征。")

# ----------------------------- 六、实验结论 -----------------------------
p_concl = find("学生填写，完成后删掉红色字体", startswith=True)
set_para(p_concl,
    "本实验完整实现并跑通了“关键帧提取 → ResNet-18 帧特征表示 → L2 归一化 → 初筛 → "
    "DAG 帧级对齐细筛”的短视频版权检测流水线。内置演示数据上，程序正确检出侵权片段："
    "q1 匹配到版权长视频 r2，对齐得分 2.9912，对应 query[500-3000ms]、refer[1000-3000ms]，"
    "q2、q3 未匹配，与演示真值一致；合成视频 ResNet-18 真实流程中，q1 同样正确命中 r2"
    "（相似度 0.880，对齐得分 4.5683），验证了抽帧、特征提取、归一化与两级筛选全链路可用。")

p_ana = find("本实验结果总体分析")
set_para(p_ana, "本实验结果总体分析：", size=12, first_indent=False, space_before=6)
cursor = p_ana
cursor = insert_after(cursor,
    "（1）两级筛选兼顾召回与精度。初筛用每帧最近邻距离之和这一低成本指标对全部长视频排序，"
    "压缩出 Top20 候选，保证召回；细筛仅对候选做时序帧级对齐，保证匹配精度并定位起止时间段，"
    "避免在全部长视频上重复做高成本的 DAG 对齐。")
cursor = insert_after(cursor,
    "（2）时序对齐符合视频规律。DAG 要求对齐帧对在 query、refer 两个维度序号均递增，并限制序号跨度，"
    "使路径上的帧对顺序与两段视频的时间先后一致，避免把不同时刻的画面错配到一起。")
cursor = insert_after(cursor,
    "（3）L2 归一化使内积即相似度。单位化后比较的是特征方向而非向量幅值，"
    "消除了整体亮度、激活强度对距离度量的干扰，相似度计算更稳定。")
cursor = insert_after(cursor,
    "（4）特征鲁棒性决定检测上限。合成画面缺乏真实纹理与语义细节时，ResNet 特征区分度下降，"
    "说明帧特征对光照、形变、局部裁剪和质量降低的鲁棒性，是版权检测准确率的关键瓶颈。")
cursor = insert_after(cursor,
    "（5）局限与改进方向。本次未在 CCF 真实数据集上评测；后续可接入真实 query/refer 视频，"
    "按数据调优 MIN_SIM、MAX_STEP、PRE_TOP_K、FRAME_TOP_K 等阈值，并可引入帧间时序特征、"
    "镜头边界检测与侵权变换增强，进一步提升复杂混剪场景下的召回与精度。")

# ----------------------------- 七、思考题 -----------------------------
p_ans = find("答：学生填写")
set_para(p_ans, "答：", size=12, first_indent=False, space_before=6)

q_map = {
    "1": (
        "1. 视频帧属于场景、物体、动作级别的粗粒度内容表示，不需要纹理、局部细节等细粒度特征。"
        "ResNet-50 层数更深、参数更多，在粗粒度任务上容易过拟合到训练集的局部细节，泛化能力反而下降；"
        "教材在同类视频上对比时，ResNet-50 比 ResNet-18 低 10~20 个百分点。特征提取得过细，"
        "还会放大裁剪、模糊、镜像、平移等侵权变换造成的局部扰动，使匹配不稳定；ResNet-18 提取的中层"
        "语义特征对光照、形变和局部裁剪更鲁棒，且计算量更小，因此本实验选用 ResNet-18。"
        "粗粒度内容表示下特征不宜过细，是因为过细的特征把注意力放在易被变换破坏的局部纹理上，"
        "反而削弱了对场景与物体级整体内容的刻画。"),
    "2": (
        "2. L2 归一化后 ||x||=||y||=1，余弦相似度 cos(x,y)=x·y/(||x||||y||)=x·y，"
        "即归一化向量的内积就是余弦相似度，余弦距离 = 1 - 内积。归一化把向量约束到单位球面，"
        "限制特征幅度：消除向量整体长度（响应强度）对相似度的干扰，只保留方向信息；"
        "增强泛化：不同画面的整体亮度、激活强度不同，单位化后比较的是特征方向而非幅值，"
        "对画面整体明暗变化更不敏感；抑制过拟合：避免个别维度幅值过大主导距离度量，"
        "使特征分布更平滑、度量更稳定，也减少了大响应维度对匹配结果的支配。"),
    "3": (
        "3. 同一侵权片段在两段视频中按时间先后顺序出现，对齐帧对在 query 和 refer 两条时间轴上"
        "都应单调递增；若允许序号回退，会把不同时刻的画面错配，违背时序一致性。max_step 过大时，"
        "允许跨越多帧匹配，容易把不相邻甚至无关的帧连成路径，产生错误对齐、虚高得分，"
        "对齐路径被“噪声帧对”拉长；max_step 过小时，相邻对齐帧的序号跨度被卡死，"
        "遇到丢帧、帧率变换、抽帧间隔不均时路径容易断裂，合法片段无法连成完整对齐序列，召回下降。"
        "因此 max_step 应与抽帧间隔、帧率波动幅度相匹配。"),
    "4": (
        "4. 初筛承担“低成本快速压缩候选”的任务：从全部版权长视频中筛出 Top20，保证召回、"
        "降低后续高成本对齐的计算量；细筛承担“精确定位匹配”的任务：对候选做时序帧级对齐，"
        "保证匹配精度并输出起止时间段。初筛衡量整体相似度的方法是：对 query 每一帧，在 refer 全部帧中"
        "找余弦距离最小的最近邻帧，再把这些最近邻距离求和（或取均值）；距离和越小，说明 query 帧整体上"
        "都能在该 refer 中找到相近画面，两段视频越相似，最后按距离和升序保留前 K 个候选。"
        "这种帧级最近邻距离的聚合，衡量的是两段视频画面的整体重合程度，计算量远低于逐候选构建对齐图。"),
}

for key, text in q_map.items():
    marker = [p for p in body.paragraphs if p.text.strip() == key + "."]
    if marker:
        set_para(marker[0], text, space_before=2)

# ----------------------------- 附：文件清单 -----------------------------
cursor = insert_after(body.paragraphs[-1], "附：项目文件清单与运行命令", size=10.5, bold=True,
                      first_indent=False, space_before=8, space_after=2)
cursor = add_table_after(cursor, [
    ("文件 / 目录", "说明"),
    ("config.py / dataset.py", "全局配置；帧图片数据集封装"),
    ("keyframe_extractor.py", "FFmpeg/OpenCV 关键帧抽取与时间戳记录"),
    ("feature_extractor.py", "ResNet-18 帧特征提取（Img2Vec）"),
    ("similarity.py / frame_alignment.py", "L2 归一化、相似度矩阵；DAG 最长路径对齐"),
    ("train.py / main.py", "两级筛选；主程序入口（--demo / --data-root）"),
    ("make_demo_videos.py", "生成合成 MP4 演示视频"),
    ("plot_results.py / eval_real_flow.py", "演示相似度与 ResNet 相似度矩阵出图"),
    ("make_flowchart.py", "流水线流程框图生成"),
    ("data/query、data/refer、data/predictions.csv", "视频输入目录与匹配结果表"),
    ("outputs/", "运行日志、相似度矩阵、对齐时序图、流程框图与报告 PDF"),
], widths=[2.6, 3.3])
cursor = insert_after(cursor,
    "运行命令：安装依赖后，python main.py --demo 跑内置演示；python make_demo_videos.py "
    "生成合成视频后，python main.py --data-root ./data 走 ResNet-18 真实流程；"
    "python plot_results.py、python eval_real_flow.py 分别生成演示与 ResNet 相似度矩阵图。")

# 清理模板残留：全空表格与连续大段空行
def iter_tables(d):
    for t in d.tables:
        yield t
    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                for nt in c.tables:
                    yield nt


for t in list(iter_tables(doc)):
    if not "".join(c.text.strip() for row in t.rows for c in row.cells).strip():
        t._tbl.getparent().remove(t._tbl)

prev_empty = False
for p in list(body.paragraphs):
    if not p.text.strip() and len(p.runs) == 0:
        if prev_empty:
            p._p.getparent().remove(p._p)
        prev_empty = True
    else:
        prev_empty = False

doc.save(OUT_DOCX)
print("报告已生成：", OUT_DOCX)

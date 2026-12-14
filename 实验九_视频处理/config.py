# -*- coding: utf-8 -*-
"""全局配置：路径、模型参数与匹配阈值（对应教材第 14 章）。"""
from pathlib import Path

# ----------------------------- 数据路径 -----------------------------
# 真实数据集目录结构（CCF 视频版权检测开源数据集）：
#   DATA_ROOT/query/  侵权短视频（MP4）
#   DATA_ROOT/refer/  版权长视频（MP4）
#   DATA_ROOT/train.csv  侵权短视频与版权长视频的对应关系及匹配时间段
DATA_ROOT = Path("./data")
QUERY_DIR = DATA_ROOT / "query"
REFER_DIR = DATA_ROOT / "refer"
TRAIN_CSV = DATA_ROOT / "train.csv"

# 关键帧图片、帧时间戳日志的输出目录
FRAME_ROOT = Path("./frames")

# ----------------------------- 模型参数 -----------------------------
IMG_SIZE = 224                 # ResNet-18 输入尺寸
BATCH_SIZE = 16                # 特征抽取批大小
FEATURE_DIM = 512             # ResNet-18 layer4 输出维度
# ImageNet 归一化均值 / 方差（torchvision 标准值）
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]

# ----------------------------- 匹配阈值 -----------------------------
PRE_TOP_K = 20                # 初筛：保留相似度最高的前 K 个版权视频
FRAME_TOP_K = 3               # 细筛：每帧在参考视频中取前 K 个候选匹配帧
MIN_SIM = 0.85                # 帧级匹配最低余弦相似度
MAX_STEP = 10                 # 对齐路径中两帧在两个视频内允许的最大序号跨度

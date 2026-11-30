# 实验七：YOLOv3 验证码识别 —— 七个模块代码详解（基于本项目真实源码）

> 本文所有代码均取自你本地工程 `C:\Users\方越\PycharmProjects3\exp7_yolov3` 的**实际文件内容**，不是另写的示例。
> 注释说明：`# ★核心` 表示该行是该模块的关键逻辑；`# 【修改】` 表示这一处是本次修复 bug 时改动/新增的代码，后面跟一句改动原因。没有标注的行就是原样保留。

**七个部分与文件对应关系**

| 部分 | 内容 | 对应文件 |
|---|---|---|
| （一） | 准备与依赖安装 | `requirements.txt`、工程目录结构 |
| （二） | 数据准备：XML 转 YOLO 标签 | `prepare_data.py` |
| （三） | 数据集加载 LoadImagesAndLabels | `utils/datasets.py`（+ `utils/general.py` 的 `letterbox`） |
| （四） | 模型结构：Darknet-53 与三尺度检测头 | `models/yolo.py`、`models/common.py`、`models/yolov3-captcha.yaml` |
| （五） | 损失函数 ComputeLoss | `utils/loss.py` |
| （六） | 模型训练 train.py | `train.py`（含 validate） |
| （七） | 测试评估与检测预览 | `test.py`、`detect.py` |

---

## （一）准备与依赖安装

### 1. 工程目录结构

```
exp7_yolov3/
├── dataset/                     # 数据集根目录（配置里的相对路径都相对它）
│   ├── images/                  # 600 张验证码原图（344×384）
│   ├── labels/                  # YOLO 标签 txt（由 prepare_data.py 生成）
│   ├── annotations_xml/         # LabelImg 标注的 XML
│   ├── infer/                   # 100 张待检测图片
│   ├── train.txt / valid.txt    # 图像清单（510 / 90）
│   └── captcha.yaml             # 数据集配置（nc / names）
├── models/
│   ├── common.py                # Conv / Bottleneck / Concat 基础模块
│   ├── yolo.py                  # Darknet-53 + FPN 颈部 + Detect 检测头
│   └── yolov3-captcha.yaml      # nc 与 anchors
├── utils/
│   ├── general.py               # letterbox / IoU / NMS / 目录自增 / 中文路径存图
│   ├── datasets.py              # LoadImagesAndLabels / LoadImages
│   ├── loss.py                  # ComputeLoss
│   ├── plots.py                 # 画检测框
│   └── torch_utils.py           # select_device / initialize_weights / model_info
├── prepare_data.py              # (二) XML -> YOLO
├── train.py                     # (六) 训练 + validate
├── test.py                      # (七) 精度评估
├── detect.py                    # (七) 检测预览
├── requirements.txt
└── runs/                        # 训练/检测输出
    ├── train/exp7/weights/{best.pt,last.pt}
    └── detect/exp7/             # 100 张可视化结果
```

### 2. `requirements.txt`（原文）

```txt
# 实验七 YOLOv3 验证码识别 - 运行依赖
# 兼容 Python 3.10 ~ 3.12、PyTorch 2.x（CPU / CUDA 均可）
# 安装: pip install -r requirements.txt

torch>=2.0.0
torchvision>=0.15.0
numpy>=1.23.5,<2.3.0
opencv-python-headless>=4.5.5
Pillow>=9.0.0
PyYAML>=5.3.1
tqdm>=4.41.0
matplotlib>=3.4.0
scipy>=1.7.0
```

### 3. 安装与环境

```bash
# 1) 建虚拟环境（PyCharm 里新建项目解释器即可，本机实际用的是）
#    C:\Users\方越\PycharmProjects3\.venv\Scripts\python.exe
# 2) 装依赖（有 N 卡就走 CUDA 版的 torch 安装源，否则默认 CPU 版也能跑）
pip install -r requirements.txt
# 3) 自检
python -c "import torch, cv2, yaml, numpy; print(torch.__version__, torch.cuda.is_available())"
```

本机实测环境（可直接写进实验报告的"实验环境"一节）：

| 项目 | 版本/型号 |
|---|---|
| Python | 3.12.7 |
| PyTorch | 2.6.0+cu124 |
| torchvision | 0.21.0+cu124 |
| OpenCV | 5.0.0 |
| NumPy | 2.5.5 |
| GPU | NVIDIA GeForce RTX 4060 Laptop（CUDA 可用） |

> 注意：`requirements.txt` 里 `numpy<2.3.0` 是给自己 `pip install` 用的保守上限；本机能跑起来的 numpy 是 2.5.5，说明实际不依赖那个上限，装不上时可以把这行去掉再装。

---

## （二）数据准备：XML 转 YOLO 标签 —— `prepare_data.py`

**作用**：把 LabelImg 导出的 VOC 格式 XML（`xmin,ymin,xmax,ymax` 绝对像素）转成 YOLO 需要的
`class cx cy w h`（归一化 0~1，相对整图宽高），同时按 15% 划分验证集，写出 `train.txt / valid.txt / captcha.yaml`。
**本文件无需修改，实测可跑**，重新生成出的标签与原随包标签逐字符一致。

```python
# -*- coding: utf-8 -*-
"""数据准备：XML 标注 -> YOLO txt 格式，并划分训练集 / 验证集。

对应教材 12.2.2 训练集的获取和数据标注：
- LabelImg 导出的 XML 中包含目标路径、位置、分类、大小等属性；
- 本脚本把 XML 中的有效位置与分类信息提取出来，转为 YOLO 训练所需的
  ``class cx cy w h``（归一化）文本格式；
- 按比例（默认 15%）划分验证集，生成 train.txt / valid.txt 与数据集配置 yaml。

用法:
    python prepare_data.py --dataset dataset --val-ratio 0.15 --seed 42
"""

import argparse
import os
import random
import xml.etree.ElementTree as ET
from pathlib import Path

# XML 中的类名 -> YOLO 类别序号（本实验为单类验证码文字）
CLASS_MAP = {'hanzi': 0, 'chinese': 0, 'char': 0}   # ★核心：标注时用了不同类名都能映射到 0 号类
CLASS_NAMES = ['chinese']                           # 最终类别名（写进 captcha.yaml）


def convert_xml(xml_path, img_w, img_h):
    """解析单个 XML，返回 YOLO 标注行列表: 'cls cx cy w h'（归一化）。"""
    root = ET.parse(xml_path).getroot()
    size = root.find('size')
    if size is not None:                            # ★核心：优先用 XML 里记录的真实宽高，
        img_w = int(size.find('width').text) or img_w   # 比外部传入的默认值可靠
        img_h = int(size.find('height').text) or img_h
    rows = []
    for obj in root.iter('object'):                 # 一张图可能有 4~5 个汉字目标
        name = obj.find('name').text.strip()
        cls = CLASS_MAP.get(name, 0)                # 未知类名兜底为 0
        box = obj.find('bndbox')
        xmin = float(box.find('xmin').text)
        ymin = float(box.find('ymin').text)
        xmax = float(box.find('xmax').text)
        ymax = float(box.find('ymax').text)
        xmin, xmax = min(xmin, xmax), max(xmin, xmax)   # 防止标注时坐标点序颠倒
        ymin, ymax = min(ymin, ymax), max(ymin, ymax)
        if xmax <= xmin or ymax <= ymin:                # ★核心：退化框（宽或高为 0）直接丢弃
            continue
        # ★核心：xyxy(绝对像素) -> cxcywh(归一化)，这是本脚本唯一的转换逻辑
        cx = (xmin + xmax) / 2 / img_w
        cy = (ymin + ymax) / 2 / img_h
        w = (xmax - xmin) / img_w
        h = (ymax - ymin) / img_h
        cx, cy, w, h = [min(max(v, 0.0), 1.0) for v in (cx, cy, w, h)]   # 越界裁剪到 [0,1]
        rows.append(f'{cls} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}')
    return rows


def parse_opt():
    p = argparse.ArgumentParser(description='验证码数据集准备')
    p.add_argument('--dataset', type=str, default='dataset')
    p.add_argument('--images', type=str, default='images', help='图像子目录名')
    p.add_argument('--labels', type=str, default='labels', help='标签输出子目录名')
    p.add_argument('--annotations', type=str, default='annotations_xml', help='XML 标注子目录名')
    p.add_argument('--val-ratio', type=float, default=0.15)   # 15% 作验证集 -> 510/90
    p.add_argument('--seed', type=int, default=42)            # 固定种子，划分结果可复现
    return p.parse_args()


def main():
    opt = parse_opt()
    base = Path(opt.dataset)
    img_dir = base / opt.images
    lbl_dir = base / opt.labels
    xml_dir = base / opt.annotations
    lbl_dir.mkdir(parents=True, exist_ok=True)

    images = sorted([f for f in os.listdir(img_dir) if f.lower().endswith(('.jpg', '.jpeg', '.png'))])
    print(f'发现图像 {len(images)} 张')

    converted, skipped = 0, 0
    for img_name in images:                       # ★核心：以图片为准逐个配对 XML
        stem = Path(img_name).stem
        xml_path = xml_dir / f'{stem}.xml'
        lbl_path = lbl_dir / f'{stem}.txt'
        if xml_path.is_file():
            rows = convert_xml(str(xml_path), img_w=344, img_h=384)   # 兜底尺寸（XML 内会覆盖）
            if rows:
                lbl_path.write_text('\n'.join(rows) + '\n', encoding='utf-8')
                converted += 1
            else:
                skipped += 1
        elif not lbl_path.is_file():
            skipped += 1
            print(f'  缺少标注: {stem}')

    # 划分训练 / 验证集（先按种子打乱，再切分）
    random.seed(opt.seed)
    random.shuffle(images)
    n_val = max(1, int(len(images) * opt.val_ratio))
    val_set = images[:n_val]
    train_set = images[n_val:]

    def write_list(name, files):
        # ★核心：清单里写的是相对路径（如 images/xxx.jpg），后续按“清单所在目录”解析
        lines = [f'{opt.images}/{f}' for f in files]
        (base / name).write_text('\n'.join(lines) + '\n', encoding='utf-8')

    write_list('train.txt', train_set)
    write_list('valid.txt', val_set)

    (base / 'captcha.names').write_text('\n'.join(CLASS_NAMES) + '\n', encoding='utf-8')
    # ★核心：生成数据集配置，train.py / test.py 都从这里读 nc、names、清单路径
    yaml_text = (
        f'train: train.txt\n'
        f'val: valid.txt\n'
        f'nc: {len(CLASS_NAMES)}\n'
        f'names: {CLASS_NAMES}\n'
    )
    (base / 'captcha.yaml').write_text(yaml_text, encoding='utf-8')

    print(f'\nXML 转 YOLO 标签: {converted} 张, 跳过 {skipped} 张')
    print(f'训练集: {len(train_set)} 张, 验证集: {len(val_set)} 张')
    print(f'配置文件: {base / "captcha.yaml"}')


if __name__ == '__main__':
    main()
```

**运行方式**

```bash
python prepare_data.py                                  # 默认：dataset 目录、15% 验证集、种子 42
python prepare_data.py --dataset dataset --val-ratio 0.15 --seed 42
```

生成结果：`dataset/labels/*.txt`（600 个）、`dataset/train.txt`（510 行）、`dataset/valid.txt`（90 行）、`dataset/captcha.yaml`。
本实验数据集已经准备好了，**这一步不是必须重跑**，只在改动标注时才需要。


---

## （三）数据集加载 LoadImagesAndLabels —— `utils/datasets.py`

**作用**：读取 `train.txt / valid.txt` 里的图像清单，配对同名 `.txt` 标签，做 `letterbox` 等比缩放+填充，
并把标注同步映射到填充后的坐标系；训练时按 batch 拼接成 `(img, targets, path, shape)`。
本模块有 **3 处修复**（标签索引错位、空标签报错、标签映射精度）。

### 1. 主体代码

```python
# -*- coding: utf-8 -*-
"""数据集加载：训练/验证集与推理图像迭代器。

对应原仓库 utils/datasets.py 的 LoadImagesAndLabels / LoadImages，
"""

import os
import glob
import math
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset

from utils.general import letterbox


def img2label_paths(img_paths):
    """图像路径 -> YOLO 标签路径：images/ 替换为 labels/，后缀换 .txt。"""
    sa, sb = os.sep + 'images' + os.sep, os.sep + 'labels' + os.sep   # ★核心：只替换第一处目录名
    return [x.replace(sa, sb, 1).rsplit('.', 1)[0] + '.txt' for x in img_paths]


class LoadImagesAndLabels(Dataset):
    """加载标注好的验证码图片及其 YOLO 格式标签。"""

    def __init__(self, path, img_size=320, augment=False, hsv_h=0.015, hsv_s=0.7, hsv_v=0.4):
        base = Path(path).parent          # ★核心：清单里的相对路径以清单文件所在目录为基准
        with open(path, encoding='utf-8') as f:
            lines = [x.strip() for x in f.readlines() if x.strip()]
        # 清单中的相对路径解析到数据集根目录
        self.img_files = [str(base / x) if not os.path.isabs(x) else x for x in lines]
        self.label_files = img2label_paths(self.img_files)
        self.img_size = img_size
        self.augment = augment
        self.hsv_h, self.hsv_s, self.hsv_v = hsv_h, hsv_s, hsv_v
        self.labels = []
        self._check_labels()

    def _check_labels(self):
        # 注意：self.labels 必须与 self.img_files 一一对应（索引对齐），
        # 缺失/空标签也要占位，否则后续 __getitem__ 会错位取到别的图的标注。
        missing = 0
        for lf in self.label_files:
            if not os.path.isfile(lf):
                missing += 1
                self.labels.append(np.zeros((0, 5), dtype=np.float32))   # 【修改】原来只 continue
                # 不占位 => labels 与 img_files 长度不一致，第 i 张图会读到第 i-1 张的标注
                continue
            try:
                lab = np.loadtxt(lf, ndmin=2)
            except ValueError:          # 【修改】空文件（无目标）时 np.loadtxt 抛 ValueError，这里兜底
                lab = np.zeros((0, 5), dtype=np.float32)
            if lab.size == 0:
                lab = np.zeros((0, 5), dtype=np.float32)
            elif lab.ndim == 1:         # 【修改】单行标签 loadtxt 可能给 1 维，统一成 (n,5)
                lab = lab.reshape(1, -1)
            self.labels.append(lab.astype(np.float32))
        if missing:
            print(f'警告: {missing} 个标签文件缺失，对应图片将以空标注参与训练')

    def __len__(self):
        return len(self.img_files)

    def __getitem__(self, index):
        img_path = self.img_files[index]
        img = cv2.imread(img_path)  # BGR
        if img is None:
            raise FileNotFoundError(f'无法读取图像: {img_path}')
        h0, w0 = img.shape[:2]

        # letterbox 等比缩放 + 填充
        img, ratio, pad = letterbox(img, self.img_size, auto=False, stride=32)
        h1, w1 = img.shape[:2]

        # 读取标签并映射到填充后图像的归一化坐标
        labels = self.labels[index]
        labels = labels.reshape(-1, 5).copy()     # ★核心：copy，避免改动缓存里的原始标签
        if labels.shape[0]:
            # 用“实际缩放比”而不是理论 ratio（缩放尺寸会对齐到 32 的倍数，两者略有差异）
            sx = (w1 - 2 * pad[0]) / w0           # 【修改】原来用理论 ratio，32 对齐后框会偏 1~2px
            sy = (h1 - 2 * pad[1]) / h0
            # 原图 -> 填充图：宽高按 sx/sy 缩放，再平移 pad
            labels[:, 1] = (labels[:, 1] * w0 * sx + pad[0]) / w1
            labels[:, 2] = (labels[:, 2] * h0 * sy + pad[1]) / h1
            labels[:, 3] = labels[:, 3] * w0 * sx / w1
            labels[:, 4] = labels[:, 4] * h0 * sy / h1
            # 裁剪到合法范围
            labels[:, 1] = np.clip(labels[:, 1], 0, 1)
            labels[:, 2] = np.clip(labels[:, 2], 0, 1)
            labels[:, 3:] = np.clip(labels[:, 3:], 0, 1)

        if self.augment:
            img = self._hsv_augment(img)          # 训练集做 HSV 抖动增强

        img = img[:, :, ::-1].transpose(2, 0, 1)  # BGR -> RGB, HWC -> CHW
        img = np.ascontiguousarray(img)
        img = torch.from_numpy(img).float() / 255.0   # 归一化到 [0,1]

        # targets: cls, cx, cy, w, h
        targets = torch.from_numpy(labels).float() if labels.shape[0] else torch.zeros((0, 5))
        return img, targets, img_path, (h0, w0)

    def _hsv_augment(self, img):
        r = np.random.uniform(-1, 1, 3) * [self.hsv_h, self.hsv_s, self.hsv_v] + 1
        hue, sat, val = cv2.split(cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32))
        dtype = img.dtype
        hue = (hue * r[0]) % 180                 # 色调是 0~180（OpenCV 的特例）
        sat = np.clip(sat * r[1], 0, 255)
        val = np.clip(val * r[2], 0, 255)
        img_hsv = cv2.merge([hue, sat, val]).astype(dtype)
        return cv2.cvtColor(img_hsv, cv2.COLOR_HSV2BGR)

    @staticmethod
    def collate_fn(batch):
        """★核心：把可变数量的目标拼成一个 (N,6) 张量，第 0 列是图片在 batch 内的序号。"""
        imgs, targets, paths, shapes = zip(*batch)
        imgs = torch.stack(imgs, 0)
        targets_list = []
        for i, t in enumerate(targets):
            if t.shape[0]:
                # 增加 batch 序号列：(img_idx, cls, cx, cy, w, h)
                t = torch.cat((torch.full((t.shape[0], 1), i), t), 1)
            targets_list.append(t)
        targets = torch.cat(targets_list, 0) if any(t.shape[0] for t in targets_list) else torch.zeros((0, 6))
        return imgs, targets, paths, shapes


class LoadImages:
    """推理图像迭代器：读取目录下全部图片，逐张 letterbox 后转为张量。"""

    def __init__(self, path, img_size=320):
        if os.path.isdir(path):
            files = []
            for ext in ('*.jpg', '*.jpeg', '*.png', '*.bmp'):
                files += glob.glob(os.path.join(path, ext))
            self.files = sorted(files)
        else:
            self.files = [path]                  # 也支持直接传单张图
        self.img_size = img_size
        self.count = 0

    def __len__(self):
        return len(self.files)

    def __iter__(self):
        self.count = 0
        return self

    def __next__(self):
        """★核心：返回 (路径, 送网络的张量, 原图, 缩放比, 填充量)，后两者用于把框映射回原图。"""
        if self.count >= len(self.files):
            raise StopIteration
        path = self.files[self.count]
        img0 = cv2.imread(path)
        if img0 is None:                          # 读不出来的图直接跳过
            self.count += 1
            return self.__next__()
        img, ratio, pad = letterbox(img0, self.img_size, auto=False, stride=32)
        img = img[:, :, ::-1].transpose(2, 0, 1)
        img = np.ascontiguousarray(img)
        img = torch.from_numpy(img).float() / 255.0
        self.count += 1
        return path, img, img0, ratio, pad
```

### 2. 依赖的 `letterbox`（`utils/general.py` 核心函数）

```python
def letterbox(img, new_shape=(320, 320), color=(114, 114, 114), auto=False, scale_up=True, stride=32):
    """等比缩放并填充到 new_shape，返回 (填充后图像, 缩放比, (dw, dh))。

    缩放后的图像宽高会对齐到 stride 的整数倍，但不会超过 new_shape，
    避免出现负填充（copyMakeBorder 报错）。
    """
    if isinstance(new_shape, int):
        new_shape = (new_shape, new_shape)
    h0, w0 = img.shape[:2]
    r = min(new_shape[0] / h0, new_shape[1] / w0)     # ★核心：取小的那个比例，保证不裁掉内容
    if not scale_up:
        r = min(r, 1.0)
    new_w = min(make_divisible(round(w0 * r), stride), new_shape[1])   # 【修改】向上对齐 32 后
    new_h = min(make_divisible(round(h0 * r), stride), new_shape[0])   # 可能超过目标尺寸，用 min 夹住
    new_w, new_h = max(new_w, stride), max(new_h, stride)
    dw, dh = new_shape[1] - new_w, new_shape[0] - new_h   # 剩余需要填充的量
    if auto:  # 最小填充
        dw, dh = dw % stride, dh % stride
    dw /= 2
    dh /= 2
    if (w0, h0) != (new_w, new_h):
        img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    img = cv2.copyMakeBorder(img, max(top, 0), max(bottom, 0), max(left, 0), max(right, 0),
                             cv2.BORDER_CONSTANT, value=color)          # 【修改】padding 不能为负
    return img, r, (dw, dh)
```

**要点**：填充用灰度值 114（`(114,114,114)`），和教材里 YOLO 系列的做法一致；`pad=(dw,dh)` 是**单边**填充量，
后面标签映射和框回映射都靠它。

**本模块无需单独运行**，被 `train.py / test.py / detect.py` 自动导入。


---

## （四）模型结构：Darknet-53 与三尺度检测头 —— `models/`

**总体结构**：输入 320×320 → Darknet-53 主干抽出 stride 8/16/32 三层特征 →
FPN 颈部（自顶向下上采样拼接 + 自底向上下采样回传）→ 三个检测头各输出 3 个先验框的 `nc+5` 通道 →
训练时输出原始特征图（交给损失函数），推理时输出解码后的框（交给 NMS）。
本模块有 **1 处关键修复**（推理解码的 xy/wh 单位不一致）。

### 1. 模型配置 `models/yolov3-captcha.yaml`

```yaml
# YOLOv3 验证码识别模型配置
nc: 1  # 类别数：本实验仅检测验证码中的文字（单类 chinese）

# 先验框（宽, 高，单位是“特征图格子数”，不是像素），按尺度 P3/8、P4/16、P5/32 排列
# 注意：解码时 wh = (sigmoid*2)^2 * anchor，所以这里的数值直接就是格子数
anchors:
  - [10, 13, 16, 30, 33, 23]    # P3/8  小目标
  - [30, 61, 62, 45, 59, 119]   # P4/16 中目标
  - [116, 90, 156, 198, 373, 326]  # P5/32 大目标
```

### 2. 基础模块 `models/common.py`

```python
# -*- coding: utf-8 -*-
"""YOLOv3 常用基础模块：卷积块、残差块、拼接。"""

import math

import torch
import torch.nn as nn


def autopad(k, p=None):
    """Same 填充：卷积核为奇数时 padding = k//2。"""
    if p is None:
        p = k // 2 if isinstance(k, int) else [x // 2 for x in k]
    return p


class Conv(nn.Module):
    """标准卷积块：Conv2d + BatchNorm2d + LeakyReLU(0.1)。"""

    def __init__(self, c1, c2, k=1, s=1, p=None, g=1, act=True):
        super().__init__()
        self.conv = nn.Conv2d(c1, c2, k, s, autopad(k, p), groups=g, bias=False)  # ★核心：bias=False，交给 BN
        self.bn = nn.BatchNorm2d(c2)                                             # ★核心：BN 稳定训练、加速收敛
        self.act = nn.LeakyReLU(0.1) if act is True else (act if isinstance(act, nn.Module) else nn.Identity())

    def forward(self, x):
        return self.act(self.bn(self.conv(x)))

    def fuseforward(self, x):
        return self.act(self.conv(x))


class Bottleneck(nn.Module):
    """Darknet 残差块：1×1 降维 + 3×3 卷积，输入输出通道相同时短路连接。"""

    def __init__(self, c1, c2, shortcut=True, e=0.5):
        super().__init__()
        c_ = int(c2 * e)                 # ★核心：bottleneck 宽度减半，减少参数量
        self.cv1 = Conv(c1, c_, 1, 1)
        self.cv2 = Conv(c_, c2, 3, 1)
        self.add = shortcut and c1 == c2  # 通道不同时无法逐元素相加，只能不短路

    def forward(self, x):
        return x + self.cv2(self.cv1(x)) if self.add else self.cv2(self.cv1(x))


class Concat(nn.Module):
    """沿通道维拼接多个特征图。"""

    def __init__(self, dimension=1):
        super().__init__()
        self.d = dimension

    def forward(self, x):
        return torch.cat(x, self.d)
```

### 3. 主干 + 颈部 + 检测头 `models/yolo.py`

```python
# -*- coding: utf-8 -*-
"""YOLOv3 模型：Darknet-53 主干 + 三尺度检测头。"""

import math
from pathlib import Path

import yaml
import torch
import torch.nn as nn

from models.common import Conv, Bottleneck, Concat
from utils.torch_utils import initialize_weights, model_info


# --------------------------------------------------------------------------- #
# 检测头
# --------------------------------------------------------------------------- #
class Detect(nn.Module):
    """三尺度检测层。训练输出原始特征；推理输出解码后的预测框。"""

    stride = None  # 由 Model 构建时根据一次前向计算得到

    def __init__(self, nc=1, anchors=(), ch=()):
        super().__init__()
        self.nc = nc                      # 类别数
        self.no = nc + 5                  # 每个先验框输出维度：x,y,w,h,obj,cls...
        self.nl = len(anchors)            # 检测层数（尺度数）= 3
        self.na = len(anchors[0]) // 2     # 每层先验框数 = 3
        a = torch.tensor(anchors).float().view(self.nl, -1, 2)
        self.register_buffer('anchors', a)                     # (nl, na, 2) 特征图格子单位
        self.register_buffer('anchor_grid', a.clone().view(self.nl, 1, self.na, 1, 1, 2))
        self.m = nn.ModuleList(nn.Conv2d(x, self.no * self.na, 1) for x in ch)  # ★核心：1×1 卷积出预测

    def forward(self, x):
        z = []
        for i in range(self.nl):
            x[i] = self.m[i](x[i])
            bs, _, ny, nx = x[i].shape
            # (bs, na*no, ny, nx) -> (bs, na, ny, nx, no)：把通道拆成“先验框 × 属性”
            x[i] = x[i].view(bs, self.na, self.no, ny, nx).permute(0, 1, 3, 4, 2).contiguous()

            if not self.training:                       # ★核心：只有推理时才解码，训练时保留原始 logits
                y = x[i].sigmoid()
                grid = self._make_grid(nx, ny).to(x[i].device)
                s = self.stride[i]
                # 中心坐标（像素）：(sigmoid(x) + 网格坐标) * 步长 —— 与损失里 sigmoid 作中心的用法一致
                xy = (y[..., 0:2] + grid) * s           # 【修改】原来是 2*sigmoid-0.5 的 v5 口径，
                # 与损失函数里 (σ+grid) 的编码不一致，预测框会整体偏移
                # 宽高（像素）：(sigmoid*2)^2 * 先验框（先验框是格子数，乘步长换成像素）
                wh = (y[..., 2:4] * 2) ** 2 * self.anchor_grid[i] * s
                # 【修改】原来没乘 s，wh 只有几像素，和真值 IoU 恒为 0，模型怎么训都检不出东西
                y = torch.cat((xy, wh, y[..., 4:]), -1)
                z.append(y.view(bs, -1, self.no))

        return x if self.training else (torch.cat(z, 1), x)   # ★核心：推理返回 (全部框, 原始特征)

    @staticmethod
    def _make_grid(nx=20, ny=20):
        yv, xv = torch.meshgrid(torch.arange(ny), torch.arange(nx), indexing='ij')
        return torch.stack((xv, yv), 2).float().view(1, 1, ny, nx, 2)


# --------------------------------------------------------------------------- #
# 主干 + 颈部 + 检测头
# --------------------------------------------------------------------------- #
class Darknet53(nn.Module):
    """Darknet-53 主干网络，返回 stride 8/16/32 三个特征图。"""

    def __init__(self, ch=3):
        super().__init__()
        # ★核心：残差堆叠次数 [1,2,8,8,4] 就是 Darknet-53 的“53 层”
        self.c1 = Conv(ch, 32, 3, 1)
        self.c2 = Conv(32, 64, 3, 2)
        self.b1 = Bottleneck(64, 64)
        self.c3 = Conv(64, 128, 3, 2)
        self.b2 = nn.Sequential(Bottleneck(128, 128), Bottleneck(128, 128))
        self.c4 = Conv(128, 256, 3, 2)
        self.b3 = nn.Sequential(*[Bottleneck(256, 256) for _ in range(8)])
        self.c5 = Conv(256, 512, 3, 2)
        self.b4 = nn.Sequential(*[Bottleneck(512, 512) for _ in range(8)])
        self.c6 = Conv(512, 1024, 3, 2)
        self.b5 = nn.Sequential(*[Bottleneck(1024, 1024) for _ in range(4)])

    def forward(self, x):
        x = self.b1(self.c2(self.c1(x)))
        x = self.b2(self.c3(x))
        c3 = self.b3(self.c4(x))          # ★核心：/8, 256 —— 小目标尺度 P3
        c4 = self.b4(self.c5(c3))         # ★核心：/16, 512 —— 中目标尺度 P4
        c5 = self.b5(self.c6(c4))         # ★核心：/32, 1024 —— 大目标尺度 P5
        return c3, c4, c5


class Model(nn.Module):
    """YOLOv3 完整模型：主干 + FPN 颈部 + 检测头。"""

    def __init__(self, cfg='models/yolov3-captcha.yaml', ch=3, nc=None):
        super().__init__()
        if isinstance(cfg, dict):
            self.yaml = cfg
        else:
            with open(cfg, encoding='utf-8') as f:
                self.yaml = yaml.safe_load(f)
        if nc is not None:                 # 命令行/数据集配置的类别数优先
            self.yaml['nc'] = nc
        nc = self.yaml['nc']
        anchors = self.yaml['anchors']

        self.backbone = Darknet53(ch)

        # ---- 颈部：自顶向下（深层语义上采样，和浅层细节拼接）----
        # P5 分支
        self.p5_reduce = nn.Sequential(Conv(1024, 512, 1, 1), Conv(512, 1024, 3, 1),
                                       Conv(1024, 512, 1, 1), Conv(512, 1024, 3, 1),
                                       Conv(1024, 512, 1, 1))
        self.up5 = Conv(512, 256, 1, 1)
        self.up5_sample = nn.Upsample(scale_factor=2, mode='nearest')   # ★核心：最近邻上采样，尺寸正好 ×2
        self.p4_mid = nn.Sequential(Bottleneck(768, 512, shortcut=False),
                                    Bottleneck(512, 512, shortcut=False),
                                    Conv(512, 256, 1, 1))
        self.p4_feat = Conv(256, 512, 3, 1)
        self.up4 = Conv(256, 128, 1, 1)
        self.up4_sample = nn.Upsample(scale_factor=2, mode='nearest')
        self.p3_neck = nn.Sequential(Bottleneck(384, 256, shortcut=False),
                                     Bottleneck(256, 256, shortcut=False))

        # ---- 颈部：自底向上（把浅层定位信息回传给深层）----
        self.down3 = Conv(256, 512, 3, 2)
        self.p4_out = nn.Sequential(Bottleneck(1024, 512, shortcut=False),
                                    Bottleneck(512, 512, shortcut=False))
        self.down4 = Conv(512, 1024, 3, 2)
        self.p5_out = nn.Sequential(Bottleneck(1536, 1024, shortcut=False),
                                    Bottleneck(1024, 1024, shortcut=False))

        self.detect = Detect(nc, anchors, ch=(256, 512, 1024))

        # 计算三个检测尺度的步长（先验框 anchors 仍保留像素单位）
        s = 256
        was_training = self.training
        self.eval()
        self.detect.train()  # 训练模式下返回各尺度原始特征图，便于读取尺寸
        with torch.no_grad():                       # ★核心：用一次假输入推出三个尺度的 stride
            feats = self.forward(torch.zeros(1, ch, s, s))
            self.detect.stride = torch.tensor([s / f.shape[-2] for f in feats])
        self.stride = self.detect.stride
        self.train(was_training)

        self.names = [str(i) for i in range(nc)]
        initialize_weights(self)
        model_info(self)

    def forward(self, x):
        c3, c4, c5 = self.backbone(x)

        p5 = self.p5_reduce(c5)                       # 512, /32
        u5 = self.up5_sample(self.up5(p5))             # 256, /16（上采样对齐 c4）
        cat4 = torch.cat([u5, c4], dim=1)             # 768 = 256+512，通道拼接
        p4_mid = self.p4_mid(cat4)                     # 256, /16
        p4 = self.p4_feat(p4_mid)                       # 512, /16
        u4 = self.up4_sample(self.up4(p4_mid))         # 128, /8（上采样对齐 c3）
        cat3 = torch.cat([u4, c3], dim=1)             # 384 = 128+256
        p3 = self.p3_neck(cat3)                        # 256, /8  <- 小目标检测特征

        d3 = self.down3(p3)                             # 512, /16（下采样）
        p4_out = self.p4_out(torch.cat([d3, p4], dim=1))   # <- 中目标检测特征
        d4 = self.down4(p4_out)                        # 1024, /32
        p5_out = self.p5_out(torch.cat([d4, p5], dim=1))   # <- 大目标检测特征

        return self.detect([p3, p4_out, p5_out])       # ★核心：三个尺度的预测
```

**尺寸核对（320 输入）**：三个检测头特征图分别是 40×40、20×20、10×10，每个格子 3 个先验框，
单图共 `(40²+20²+10²)×3 = 6300` 个候选框；模型总参数 75,885,590。
这也解释了为什么 **`--img-size` 必须是 32 的倍数**：否则上采样后的特征图和主干特征图尺寸对不齐，
`torch.cat` 会直接报错（已在 `train/test/detect` 入口统一 `make_divisible(..., 32)` 兜住）。


---

## （五）损失函数 ComputeLoss —— `utils/loss.py`

**作用**：把每个尺度的原始预测与真实标注做匹配，算出三部分损失：
框回归（CIoU）、置信度（BCE）、类别（BCE），加权求和后反向传播。
本模块有 **3 处关键修复**，这是"训练跑得动但模型学不会"的根因所在。

```python
# -*- coding: utf-8 -*-
"""YOLOv3 损失函数：CIoU 框回归损失 + 置信度 BCE + 类别 BCE。

目标分配采用“宽高比匹配先验框”的经典 YOLOv3 策略。
"""

import torch
import torch.nn as nn

from utils.general import bbox_iou, xywh2xyxy   # 【修改】新增 xywh2xyxy 导入


class ComputeLoss(nn.Module):
    def __init__(self, model):
        super().__init__()
        detect = model.detect
        self.nc = detect.nc
        self.na = detect.na
        self.nl = detect.nl
        self.anchors = detect.anchors          # (nl, na, 2)，特征图尺度单位
        self.BCEobj = nn.BCEWithLogitsLoss()   # ★核心：带 sigmoid 的 BCE，输入是原始 logits
        self.BCEcls = nn.BCEWithLogitsLoss()
        # 损失平衡系数（沿用 YOLOv3 常用取值）
        self.box_gain = 0.05
        self.obj_gain = 1.0
        self.noobj_gain = 0.5      # 【修改】新增：背景负样本权重，防止“全是背景”塌陷
        self.cls_gain = 0.5
        self.anchor_thresh = 4.0   # 宽高比匹配阈值

    def build_targets(self, targets, anchors, nx, ny):
        """★核心：把归一化标注分配到 尺度 × 先验框 × 网格单元。

        targets: (n, 6) = [图片序号, 类别, cx, cy, w, h]（归一化）
        返回 tcls, tbox, indices(b,a,gj,gi), anch
        """
        device = targets.device
        tcls, tbox, indices, anch = [], [], [], []
        if targets.shape[0] == 0:                      # 整批没有目标时返回空张量，避免后续索引报错
            return (torch.zeros(0, dtype=torch.long, device=device),
                    torch.zeros(0, 4, device=device),
                    [torch.zeros(0, dtype=torch.long, device=device)] * 4,
                    torch.zeros(0, 2, device=device))

        for t in targets:
            img, cls, cx, cy, w, h = t
            gx, gy = cx * nx, cy * ny                  # 归一化 -> 该尺度的格子坐标
            gw, gh = w * nx, h * ny                    # 归一化宽高 -> 该尺度的格子宽高
            for ai, (aw, ah) in enumerate(anchors):    # ★核心：宽高比匹配选先验框
                ratio = torch.stack([gw / aw, gh / ah, aw / gw, ah / gh]).max()
                if ratio > self.anchor_thresh:         # 比例差太多就不给这个先验框分配目标
                    continue
                gi, gj = int(gx), int(gy)              # 目标中心落在哪个格子
                gi = min(max(gi, 0), nx - 1)
                gj = min(max(gj, 0), ny - 1)
                indices.append((img.long(), ai, gj, gi))   # (图号, 先验框号, 行, 列)
                tbox.append((gx - gi, gy - gj, gw, gh))    # ★核心：框回归目标是“相对格子的偏移量 + 格子宽高”
                tcls.append(cls.long())
                anch.append(anchors[ai])

        if not indices:                                # 一个都没匹配上（目标太小/比例太极端）
            return (torch.zeros(0, dtype=torch.long, device=device),
                    torch.zeros(0, 4, device=device),
                    [torch.zeros(0, dtype=torch.long, device=device)] * 4,
                    torch.zeros(0, 2, device=device))

        indices = [torch.tensor(x, dtype=torch.long, device=device) for x in zip(*indices)]
        tbox = torch.tensor(tbox, dtype=torch.float32, device=device)
        tcls = torch.tensor(tcls, dtype=torch.long, device=device)
        anch = torch.stack(anch).to(device)
        return tcls, tbox, indices, anch

    def forward(self, preds, targets):
        """preds: 训练模式下三个尺度的原始输出 list[(bs, na, ny, nx, no)]。"""
        device = preds[0].device
        bs = preds[0].shape[0]
        loss_box = torch.zeros(1, device=device)
        loss_obj = torch.zeros(1, device=device)
        loss_cls = torch.zeros(1, device=device)

        for si, pred in enumerate(preds):              # ★核心：三个尺度分别算，再累加
            na, ny, nx = pred.shape[1], pred.shape[2], pred.shape[3]
            anchors = self.anchors[si]
            tcls, tbox, indices, anch = self.build_targets(targets, anchors, nx, ny)

            obj_pred = pred[..., 4]                                   # 置信度原始 logits
            obj_tgt = torch.zeros_like(obj_pred)
            pos_mask = torch.zeros((bs, na, ny, nx), dtype=torch.bool, device=device)

            b, a, gj, gi = indices                    # ★核心：按 (图, 先验框, 行, 列) 取出正样本位置的预测
            if b.numel() > 0:
                ps = pred[b, a, gj, gi]  # (n, no)
                pos_mask[b, a, gj, gi] = True
                # 框回归：预测框与目标框 CIoU（bbox_iou 要求 xyxy 格式，先转换）
                pxy = ps[:, :2].sigmoid()
                pwh = (ps[:, 2:4].sigmoid() * 2) ** 2 * anch
                pbox = xywh2xyxy(torch.cat((pxy, pwh), 1))
                iou = bbox_iou(pbox, xywh2xyxy(tbox), ciou=True).diagonal()
                # 【修改】原来把 (cx,cy,w,h) 直接喂给 bbox_iou（它按 xyxy 解析），算出来的框 x2<x1 退化，
                # CIoU 恒为垃圾值，框永远学不出来 —— 这是本工程最致命的 bug
                loss_box += (1.0 - iou).mean()
                # 正样本的置信度目标取预测框与真值的 IoU（YOLOv5 常用策略）
                obj_tgt[b, a, gj, gi] = iou.detach().clamp(0, 1).to(obj_tgt.dtype)

                # 类别损失：单类也用 one-hot 目标（目标值恒为 1）
                t = torch.zeros_like(ps[:, 5:], device=device)
                t[range(b.numel()), tcls] = 1.0    # 【修改】原来直接拿 tcls（值为 0）当目标，
                # 等于教模型“这个类别概率应该是 0”，类别永远学不对
                loss_cls += self.BCEcls(ps[:, 5:], t)

            # 置信度损失：正/负样本分别取平均，避免每张图仅几个正样本被数千个背景格子淹没
            if pos_mask.any():
                loss_obj += self.obj_gain * self.BCEobj(obj_pred[pos_mask], obj_tgt[pos_mask])
            neg_mask = ~pos_mask
            if neg_mask.any():
                loss_obj += self.noobj_gain * self.BCEobj(obj_pred[neg_mask], obj_tgt[neg_mask])
                # 【修改】原来对 all 格子直接 mean，每图 4 个正样本 vs 数千负样本，
                # 训练 3 轮后 obj 最大值只有 0.004（模型学成“什么都没有”）；分开归一化后 0.79

        loss_box *= self.box_gain
        loss_cls *= self.cls_gain
        loss = loss_box + loss_obj + loss_cls
        return loss * bs, torch.cat((loss_box, loss_obj, loss_cls)).detach()
        # ★核心：乘以 bs，让不同 batch 大小下的梯度量级一致
```

**三部分损失的含义（可直接写报告）**

| 分量 | 公式（简化） | 权重 | 作用 |
|---|---|---|---|
| 框回归 `loss_box` | `1 - CIoU(pred, gt)` | 0.05 | 让预测框位置/尺寸逼近真值 |
| 置信度 `loss_obj` | `BCE(obj_pred, IoU目标)`，正负样本分别求均值 | 1.0 / 负样本 0.5 | 判断"这里有没有字" |
| 类别 `loss_cls` | `BCE(cls_pred, one-hot)` | 0.5 | 判断"是哪个类"（本实验单类） |

**本模块无需单独运行**，由 `train.py` 里的 `ComputeLoss(model)` 实例化后调用。


---

## （六）模型训练 `train.py`

**作用**：命令行超参 → 建数据集/模型/损失/优化器 → 逐轮训练 → 每轮在验证集上算 P/R/mAP →
保存 `last.pt` 与 `best.pt`。`validate()` 也在这里，被 `test.py` 复用。
本文件有 **5 处修复**（GPU 设备不一致、GT 未定义、img_size 对齐、batch 容错、验证算法口径）。

```python
# -*- coding: utf-8 -*-
"""模型训练入口（实验七：YOLOv3 验证码识别）。

用法示例:
    # 完整训练（建议 GPU）
    python train.py --epochs 50 --batch-size 8 --img-size 320

    # CPU 快速冒烟测试（少量图片、少量轮次）
    python train.py --epochs 2 --batch-size 4 --img-size 256 --subset 60 --name smoke
"""

import argparse
import os
import time
from pathlib import Path

import yaml
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

from models.yolo import Model
from utils.datasets import LoadImagesAndLabels
from utils.loss import ComputeLoss
from utils.general import increment_path, make_divisible
from utils.torch_utils import select_device, initialize_weights


def parse_opt():
    p = argparse.ArgumentParser(description='YOLOv3 验证码识别训练')
    p.add_argument('--cfg', type=str, default='models/yolov3-captcha.yaml', help='模型配置 yaml')
    p.add_argument('--data', type=str, default='dataset/captcha.yaml', help='数据集配置 yaml')
    p.add_argument('--weights', type=str, default='', help='预训练权重路径（留空则从零训练）')
    p.add_argument('--epochs', type=int, default=50)
    p.add_argument('--batch-size', type=int, default=8)
    p.add_argument('--img-size', type=int, default=320)
    p.add_argument('--device', default='', help='cuda 设备号，如 0；或 cpu')
    p.add_argument('--workers', type=int, default=2)
    p.add_argument('--name', type=str, default='exp7')
    p.add_argument('--subset', type=int, default=0, help='调试用：仅取前 N 张训练，0 表示全部')
    p.add_argument('--lr', type=float, default=0.01)
    return p.parse_args()


def load_data_yaml(data_yaml):
    """★核心：把 yaml 里的相对清单路径补成绝对路径（相对 yaml 所在目录）。"""
    with open(data_yaml, encoding='utf-8') as f:
        data = yaml.safe_load(f)
    base = Path(data_yaml).parent
    data['train'] = str(base / data['train'])
    data['val'] = str(base / data['val'])
    return data


def main():
    opt = parse_opt()
    opt.img_size = make_divisible(opt.img_size, 32)      # 【修改】YOLO 要求输入为 32 的整数倍，
    # 否则颈部上采样与主干特征图尺寸对不齐，cat 时直接崩溃（如传 300 就会炸）
    device = select_device(opt.device, batch_size=opt.batch_size)
    data = load_data_yaml(opt.data)
    nc = data['nc']
    names = data['names']

    # ---- 数据 ----
    train_set = LoadImagesAndLabels(data['train'], img_size=opt.img_size, augment=True)
    val_set = LoadImagesAndLabels(data['val'], img_size=opt.img_size, augment=False)
    if opt.subset > 0:                     # 调试模式：三个列表必须一起截断，保持索引对齐
        train_set.img_files = train_set.img_files[:opt.subset]
        train_set.label_files = train_set.label_files[:opt.subset]
        train_set.labels = train_set.labels[:opt.subset]
        val_set.img_files = val_set.img_files[:opt.subset]
        val_set.label_files = val_set.label_files[:opt.subset]
        val_set.labels = val_set.labels[:opt.subset]
    print(f'训练集: {len(train_set)} 张, 验证集: {len(val_set)} 张, 类别数: {nc}')

    bs = opt.batch_size
    if len(train_set) == 0:                # 【修改】空数据集给明确报错，而不是跑到 loss 才崩
        raise ValueError('训练集为空，请检查 dataset/captcha.yaml 与 train.txt 中的图片路径')
    if bs > len(train_set):                # 【修改】样本比批大小还少时手动缩小批大小，
        bs = len(train_set)                # 配合 drop_last 否则一个 batch 都取不到
        print(f'警告: 批大小大于训练样本数，自动调整为 {bs}')
    train_loader = DataLoader(train_set, batch_size=bs, shuffle=True,
                              num_workers=opt.workers, collate_fn=LoadImagesAndLabels.collate_fn,
                              drop_last=False)   # 【修改】drop_last=False，最后不满的 batch 也参与训练
    val_loader = DataLoader(val_set, batch_size=bs, shuffle=False,
                            num_workers=opt.workers, collate_fn=LoadImagesAndLabels.collate_fn)

    # ---- 模型 ----
    model = Model(opt.cfg, nc=nc).to(device)
    if opt.weights and os.path.isfile(opt.weights):
        ckpt = torch.load(opt.weights, map_location=device, weights_only=False)  # torch2.6 需显式关 weights_only
        model.load_state_dict(ckpt['model'] if 'model' in ckpt else ckpt)
        print(f'已加载权重: {opt.weights}')
    else:
        initialize_weights(model)

    compute_loss = ComputeLoss(model)
    optimizer = torch.optim.SGD(model.parameters(), lr=opt.lr, momentum=0.937, weight_decay=5e-4)  # ★核心：SGD+动量
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=opt.epochs)  # 余弦退火调学习率

    # ---- 输出目录 ----
    save_dir = increment_path(Path('runs') / 'train' / opt.name, exist_ok=False)
    # 【修改】原 increment_path 逻辑写反：首次运行就拼后缀得到 exp72、exp73 这种名字，
    # 导致 README 和 test.py/detect.py 里默认的 runs/train/exp7 永远不存在
    weights_dir = save_dir / 'weights'
    weights_dir.mkdir(parents=True, exist_ok=True)
    best_fitness = -1.0

    print(f'\n开始训练: {opt.epochs} 轮, 批大小 {opt.batch_size}, 输入尺寸 {opt.img_size}\n')
    for epoch in range(opt.epochs):
        model.train()
        t0 = time.time()
        mean_loss = 0.0
        for imgs, targets, _, _ in train_loader:
            imgs = imgs.to(device)
            targets = targets.to(device)
            preds = model(imgs)                    # ★核心：训练模式返回三尺度原始特征
            loss, loss_items = compute_loss(preds, targets)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            mean_loss += loss.item()
        scheduler.step()                           # 每轮结束调整学习率
        mean_loss /= max(len(train_loader), 1)

        # ---- 验证 ----
        precision, recall, map50 = validate(model, val_loader, device, nc)
        fitness = map50                            # ★核心：用 mAP 作为“最优模型”的判据
        dt = time.time() - t0
        print(f'Epoch {epoch + 1}/{opt.epochs}  loss={mean_loss:.4f}  '
              f'P={precision:.3f}  R={recall:.3f}  mAP@0.5={map50:.3f}  耗时={dt:.1f}s')

        # ---- 保存权重 ----
        ckpt = {'model': model.state_dict(), 'nc': nc, 'names': names,
                'cfg': opt.cfg, 'epoch': epoch, 'img_size': opt.img_size}   # ★核心：把 nc/names/cfg 一起存，
        torch.save(ckpt, weights_dir / 'last.pt')                            # 推理时不必再手动指定
        if fitness > best_fitness:
            best_fitness = fitness
            torch.save(ckpt, weights_dir / 'best.pt')

    print(f'\n训练完成，权重保存于: {weights_dir}')


def validate(model, loader, device, nc, conf_thres=0.001, iou_thres=0.5, max_det=300):
    """在验证集上计算 Precision / Recall / mAP@0.5（单类或多类通用）。

    - 逐类别做贪心 IoU 匹配，每个真值框只允许被一个预测框匹配；
    - P / R 取 F1 最大处的取值（YOLO 常用口径）；
    - mAP@0.5 用 101 点插值对各类 AP 取平均。
    """
    from utils.general import non_max_suppression, xywh2xyxy, bbox_iou
    model.eval()
    confs = [[] for _ in range(nc)]        # ★核心：按类别收集所有图的 (置信度, 是否TP)
    tps = [[] for _ in range(nc)]
    n_gt_cls = [0] * nc                    # 每个类别的真值总数，Recall 的分母
    with torch.no_grad():
        for imgs, targets, _, _ in loader:
            imgs = imgs.to(device)
            targets = targets.to(device)          # 【修改】GPU 训练时标注也要搬到同一设备，
            # 原来漏了这句，validate 一跑就报 Expected all tensors to be on the same device
            _, _, H, W = imgs.shape
            out = model(imgs)[0]                  # 推理模式返回 (全部候选框, 原始特征)，取前者
            dets = non_max_suppression(out, conf_thres=conf_thres, iou_thres=iou_thres, max_det=max_det)
            for si, det in enumerate(dets):
                gt = targets[targets[:, 0] == si] if targets.numel() else targets.reshape(0, 6)
                # ★核心：按第 0 列“图片序号”取出本图的真值
                gt_cls = gt[:, 1].long() if gt.shape[0] else torch.zeros(0, dtype=torch.long)
                # 【修改】原来 gt_cls 写在 if 分支里、又在分支外使用，图里没目标时直接 UnboundLocalError
                if gt.shape[0]:
                    for c in gt_cls.tolist():
                        if 0 <= c < nc:
                            n_gt_cls[c] += 1
                    gt_box = xywh2xyxy(gt[:, 2:6] * torch.tensor([W, H, W, H], device=device))
                else:
                    gt_box = torch.zeros((0, 4), device=device)

                det_cls = det[:, 5].long()
                tp = np.zeros(det.shape[0], dtype=bool)
                if gt.shape[0] and det.shape[0]:
                    # 一次性算完整 IoU 矩阵，再在 numpy 里做贪心匹配，避免逐个框触发 GPU 同步
                    iou = bbox_iou(det[:, :4], gt_box, ciou=False).cpu().numpy()
                    # 【修改】原来直接 .numpy()，CUDA 张量会报 can't convert cuda:0 device type tensor to numpy
                    det_cls_np = det_cls.cpu().numpy()
                    gt_cls_np = gt_cls.cpu().numpy()
                    matched = np.zeros(gt.shape[0], dtype=bool)   # ★核心：每个 GT 只能被匹配一次
                    for pi in np.argsort(-det[:, 4].cpu().numpy()):   # 按置信度从高到低
                        cand = (gt_cls_np == det_cls_np[pi]) & (~matched)   # 同类 + 未被占用
                        if not cand.any():
                            continue
                        idxs = np.nonzero(cand)[0]
                        vals = iou[pi, idxs]
                        k = int(vals.argmax())
                        if vals[k] > iou_thres:            # IoU>0.5 才算 TP
                            matched[idxs[k]] = True
                            tp[pi] = True
                    # 【修改】原来的匹配允许一个 GT 被多个框重复命中，TP 虚高、P/R 严重失真

                for pi in range(det.shape[0]):
                    c = int(det_cls[pi])
                    if 0 <= c < nc:
                        confs[c].append(det[pi, 4].reshape(1).cpu())
                        tps[c].append(torch.tensor([1.0 if tp[pi] else 0.0]).reshape(1))

    ps, rs, aps = [], [], []
    for c in range(nc):
        p, r, ap = _pr_from_conf_tp(confs[c], tps[c], n_gt_cls[c])
        ps.append(p)
        rs.append(r)
        aps.append(ap)
    model.train()                              # 验证完切回训练模式
    return float(np.mean(ps)), float(np.mean(rs)), float(np.mean(aps))


def _pr_from_conf_tp(confs, tps, n_gt):
    """由 (置信度, 是否 TP) 序列计算 P、R（F1 最大处）与 AP。"""
    if n_gt == 0 or not confs:
        return 0.0, 0.0, 0.0
    conf = torch.cat(confs)
    tp = torch.cat(tps).float()
    order = torch.argsort(conf, descending=True)   # 置信度从高到低排序
    tp = tp[order]
    tp_cum = torch.cumsum(tp, 0)                   # 累积 TP
    fp_cum = torch.cumsum(1.0 - tp, 0)             # 累积 FP
    recall = tp_cum / n_gt
    precision = tp_cum / (tp_cum + fp_cum + 1e-9)
    f1 = 2 * precision * recall / (precision + recall + 1e-9)
    i = int(torch.argmax(f1)) if f1.numel() else 0  # 【修改】原来取曲线“最后一点”，
    p = float(precision[i]) if precision.numel() else 0.0   # 那个点 recall=1、precision 极低，指标失真
    r = float(recall[i]) if recall.numel() else 0.0
    ap = _ap_from_pr(recall.cpu().numpy(), precision.cpu().numpy())
    return p, r, ap


def _ap_from_pr(recall, precision):
    """101 点插值计算 AP（单类整体口径，适用于本实验单类场景）。"""
    mrec = np.concatenate([[0], recall])
    mpre = np.concatenate([[1], precision])
    for i in range(mpre.size - 1, 0, -1):          # ★核心：precision 包络，保证单调不增
        mpre[i - 1] = max(mpre[i - 1], mpre[i])
    idx = np.where(mrec[1:] != mrec[:-1])[0]
    ap = np.sum((mrec[idx + 1] - mrec[idx]) * mpre[idx + 1])   # 阶梯面积
    return float(ap)


if __name__ == '__main__':
    main()
```

**运行方式**

```bash
# 完整训练（GPU，本项目实测 30 轮约 30 分钟）
python train.py --epochs 30 --batch-size 16 --img-size 320 --device 0 --workers 4 --name exp7

# 教材默认参数（50 轮、batch 8）
python train.py --epochs 50 --batch-size 8 --img-size 320

# CPU 冒烟（验证流程是否通，不追求精度）
python train.py --epochs 1 --batch-size 4 --img-size 256 --subset 24 --workers 0 --device cpu --name smoke

# 断点续训
python train.py --weights runs/train/exp7/weights/last.pt --epochs 20 --name exp7_ft
```


---

## （七）测试评估与检测预览 —— `test.py` / `detect.py`

**作用**：`test.py` 在验证集上重新算一遍 P / R / mAP@0.5（复用 `train.validate`）；
`detect.py` 对任意图片/目录做推理，画框 + 置信度并保存到 `runs/detect/`。
本部分有 **4 处修复**（img_size 对齐、NMS 坐标格式、中文路径存图、框回映射缩放比）。

### 1. `test.py`

```python
# -*- coding: utf-8 -*-
"""模型测试与精度评估入口（对应教材 12.2.4 模型的测试与预览）。

在验证集上计算 Precision / Recall / mAP@0.5。

用法:
    python test.py --weights runs/train/exp7/weights/best.pt --data dataset/captcha.yaml
"""

import argparse
from pathlib import Path

import yaml
import torch
from torch.utils.data import DataLoader

from models.yolo import Model
from utils.datasets import LoadImagesAndLabels
from utils.general import make_divisible
from utils.torch_utils import select_device
from train import validate          # ★核心：直接复用训练时的验证逻辑，保证指标口径一致


def parse_opt():
    p = argparse.ArgumentParser(description='YOLOv3 验证码识别测试')
    p.add_argument('--weights', type=str, default='runs/train/exp7/weights/best.pt')
    p.add_argument('--data', type=str, default='dataset/captcha.yaml')
    p.add_argument('--batch-size', type=int, default=8)
    p.add_argument('--img-size', type=int, default=320)
    p.add_argument('--device', default='')
    p.add_argument('--workers', type=int, default=2)
    p.add_argument('--conf-thres', type=float, default=0.001,
                   help='mAP 统计时需取很低阈值；只看部署效果可调高到 0.25')
    # 【修改】默认从 0.25 改到 0.001：统计 mAP 要把所有候选都算进 P-R 曲线，
    # 阈值过高会漏掉大量低置信度的真实框，mAP 被低估
    p.add_argument('--iou-thres', type=float, default=0.5)   # TP 判定阈值
    return p.parse_args()


def main():
    opt = parse_opt()
    opt.img_size = make_divisible(opt.img_size, 32)   # 【修改】与训练保持一致，防止尺寸不整除 32 崩
    device = select_device(opt.device, batch_size=opt.batch_size)

    with open(opt.data, encoding='utf-8') as f:
        data = yaml.safe_load(f)
    base = Path(opt.data).parent
    val_path = str(base / data['val'])                # ★核心：验证集清单（90 张）
    nc, names = data['nc'], data['names']

    ckpt = torch.load(opt.weights, map_location=device, weights_only=False)
    model = Model(ckpt.get('cfg', 'models/yolov3-captcha.yaml'), nc=nc).to(device)
    model.load_state_dict(ckpt['model'])              # ★核心：权重里存了模型结构配置，按它重建再加载
    model.eval()

    val_set = LoadImagesAndLabels(val_path, img_size=opt.img_size, augment=False)
    loader = DataLoader(val_set, batch_size=opt.batch_size, shuffle=False,
                        num_workers=opt.workers, collate_fn=LoadImagesAndLabels.collate_fn)

    precision, recall, map50 = validate(model, loader, device, nc,
                                        conf_thres=opt.conf_thres, iou_thres=opt.iou_thres)
    print('\n===== 测试结果 =====')
    print(f'类别: {names}')
    print(f'Precision: {precision:.4f}')
    print(f'Recall:    {recall:.4f}')
    print(f'mAP@0.5:   {map50:.4f}')


if __name__ == '__main__':
    main()
```

### 2. `detect.py`

```python
# -*- coding: utf-8 -*-
"""模型预览与检测入口（对应教材 12.2.4，detect.py）。

对验证码图片逐张检测，画出文字位置边界框与置信度，结果保存到 runs/detect/。

用法:
    python detect.py --weights runs/train/exp7/weights/best.pt --source dataset/infer
"""

import argparse
from pathlib import Path

import torch

from models.yolo import Model
from utils.datasets import LoadImages
from utils.general import (non_max_suppression, scale_coords, increment_path,
                           make_divisible, imwrite_unicode)
from utils.torch_utils import select_device
from utils.plots import draw_detections


def parse_opt():
    p = argparse.ArgumentParser(description='YOLOv3 验证码识别预览')
    p.add_argument('--weights', type=str, default='runs/train/exp7/weights/best.pt')
    p.add_argument('--source', type=str, default='dataset/infer')
    p.add_argument('--img-size', type=int, default=320)
    p.add_argument('--conf-thres', type=float, default=0.5,
                   help='置信度阈值：本数据集目标密集，低于 0.4 会画出较多重复框')
    # 【修改】默认从 0.25 提到 0.5：实测 0.25 时每图 20+ 个框、几乎全是重复框
    p.add_argument('--iou-thres', type=float, default=0.3,
                   help='NMS 的 IoU 阈值：验证码文字密集，偏小一些能压掉重复框')
    # 【修改】默认从 0.45 降到 0.3，抑制相邻重叠框
    p.add_argument('--device', default='')
    p.add_argument('--name', type=str, default='exp7')
    p.add_argument('--save-txt', action='store_true', help='同时保存框坐标 txt')
    return p.parse_args()


def main():
    opt = parse_opt()
    opt.img_size = make_divisible(opt.img_size, 32)   # 【修改】同 train/test 的 32 对齐
    device = select_device(opt.device)

    if not Path(opt.weights).is_file():               # 【修改】权重缺失给友好报错，
        raise FileNotFoundError(f'找不到权重文件: {opt.weights}，请先运行 train.py 或指定 --weights')
        # 原来会直接抛 torch 的底层异常，看不出真正原因

    ckpt = torch.load(opt.weights, map_location=device, weights_only=False)
    nc = ckpt.get('nc', 1)
    names = ckpt.get('names', ['chinese'])
    model = Model(ckpt.get('cfg', 'models/yolov3-captcha.yaml'), nc=nc).to(device)
    model.load_state_dict(ckpt['model'])
    model.eval()

    loader = LoadImages(opt.source, img_size=opt.img_size)
    save_dir = increment_path(Path('runs') / 'detect' / opt.name, exist_ok=False)
    (save_dir / 'labels').mkdir(parents=True, exist_ok=True)

    n_det = 0
    print(f'\n检测目录: {opt.source}，共 {len(loader)} 张图片\n')
    with torch.no_grad():
        for path, img, img0, ratio, pad in loader:
            img = img.unsqueeze(0).to(device)
            out = model(img)[0]
            det = non_max_suppression(out, conf_thres=opt.conf_thres,
                                      iou_thres=opt.iou_thres)[0]
            if det.shape[0]:                       # 【修改】加空检测保护，
                # 原来无论有没有框都去改 det[:, :4]，空张量时索引操作容易出岔子
                # letterbox 图 -> 原图，用实际的横向/纵向缩放比
                sx = (img.shape[3] - 2 * pad[0]) / img0.shape[1]   # 【修改】原来是单一 gain，
                sy = (img.shape[2] - 2 * pad[1]) / img0.shape[0]   # 但 x/y 缩放比可以不同（32 对齐）
                det[:, :4] = scale_coords(img.shape[2:], det[:, :4], img0.shape,
                                          ratio_pad=((sx, sy), pad))
            img_draw = draw_detections(img0, det, names)
            n_det += det.shape[0]

            stem = Path(path).stem
            imwrite_unicode(save_dir / f'{stem}.jpg', img_draw)   # 【修改】兼容中文路径
            # 原来用 cv2.imwrite：在“方越”这种中文路径下会静默返回 False，图片根本没保存
            if opt.save_txt and det.shape[0]:
                with open(save_dir / 'labels' / f'{stem}.txt', 'w', encoding='utf-8') as f:
                    for *box, conf, cls in det.tolist():
                        f.write(f'{int(cls)} {conf:.4f} ' + ' '.join(f'{v:.2f}' for v in box) + '\n')
            print(f'{stem}.jpg: 检测到 {det.shape[0]} 个文字目标')

    print(f'\n完成，结果保存于: {save_dir}，共检测到 {n_det} 个目标')


if __name__ == '__main__':
    main()
```

### 3. 两者依赖的核心工具函数（`utils/general.py` 节选）

```python
def xywh2xyxy(x):
    """中心点宽高 (cx, cy, w, h) 转左上右下 (x1, y1, x2, y2)。支持 numpy / torch。"""
    y = x.clone() if isinstance(x, torch.Tensor) else np.copy(x)
    y[..., 0] = x[..., 0] - x[..., 2] / 2
    y[..., 1] = x[..., 1] - x[..., 3] / 2
    y[..., 2] = x[..., 0] + x[..., 2] / 2
    y[..., 3] = x[..., 1] + x[..., 3] / 2
    return y


def bbox_iou(box1, box2, ciou=True, eps=1e-7):
    """★核心：计算两组框的 IoU；ciou=True 时返回 CIoU（含长宽比与中心点距离惩罚）。

    box1: (N, 4) xyxy   box2: (M, 4) xyxy   返回: (N, M)
    """
    b1 = box1.unsqueeze(1)  # N,1,4
    b2 = box2.unsqueeze(0)  # 1,M,4
    inter_min = torch.max(b1[..., :2], b2[..., :2])
    inter_max = torch.min(b1[..., 2:], b2[..., 2:])
    inter_wh = (inter_max - inter_min).clamp(0)
    inter = inter_wh[..., 0] * inter_wh[..., 1]
    w1, h1 = b1[..., 2] - b1[..., 0], b1[..., 3] - b1[..., 1]
    w2, h2 = b2[..., 2] - b2[..., 0], b2[..., 3] - b2[..., 1]
    union = w1 * h1 + w2 * h2 - inter + eps
    iou = inter / union
    if not ciou:
        return iou

    cw = torch.max(b1[..., 2], b2[..., 2]) - torch.min(b1[..., 0], b2[..., 0])
    ch = torch.max(b1[..., 3], b2[..., 3]) - torch.min(b1[..., 1], b2[..., 1])
    c2 = cw ** 2 + ch ** 2 + eps  # 最小外接矩形对角线平方
    rho2 = (((b1[..., 0] + b1[..., 2]) / 2 - (b2[..., 0] + b2[..., 2]) / 2) ** 2 +
            ((b1[..., 1] + b1[..., 3]) / 2 - (b2[..., 1] + b2[..., 3]) / 2) ** 2)
    v = (4 / math.pi ** 2) * torch.pow(torch.atan(w2 / (h2 + eps)) - torch.atan(w1 / (h1 + eps)), 2)  # 长宽比一致性
    with torch.no_grad():
        alpha = v / (1 - iou + v + eps)
    return iou - (rho2 / c2 + v * alpha)   # CIoU = IoU - 中心距离惩罚 - 长宽比惩罚


def scale_coords(img1_shape, coords, img0_shape, ratio_pad=None):
    """★核心：把检测框从 letterbox 后的尺寸映射回原图尺寸。"""
    if ratio_pad is None:
        gain = min(img1_shape[0] / img0_shape[0], img1_shape[1] / img0_shape[1])
        pad = (img1_shape[1] - img0_shape[1] * gain) / 2, (img1_shape[0] - img0_shape[0] * gain) / 2
    else:
        gain = ratio_pad[0]        # 【修改】gain 支持 (sx, sy) 两方向缩放比
        pad = ratio_pad[1]
    coords[:, [0, 2]] -= pad[0]    # 先减掉左/上填充
    coords[:, [1, 3]] -= pad[1]
    if isinstance(gain, (tuple, list)):
        coords[:, [0, 2]] /= gain[0]
        coords[:, [1, 3]] /= gain[1]
    else:
        coords[:, :4] /= gain
    coords[:, 0].clamp_(0, img0_shape[1])     # 再夹到原图范围
    coords[:, 2].clamp_(0, img0_shape[1])
    coords[:, 1].clamp_(0, img0_shape[0])
    coords[:, 3].clamp_(0, img0_shape[0])
    return coords


def non_max_suppression(prediction, conf_thres=0.25, iou_thres=0.45, classes=None, max_det=300):
    """★核心：非极大值抑制。

    prediction: (bs, N, nc+5)，最后一维为 cx,cy,w,h,obj,cls...（已解码、已 sigmoid），
                即检测头输出的是“中心点+宽高”，这里统一转成 x1,y1,x2,y2 再处理。
    返回: list[Tensor(N_det, 6)]，每行 xyxy, conf, cls
    """
    bs = prediction.shape[0]
    nc = prediction.shape[2] - 5
    output = [torch.zeros(0, 6, device=prediction.device)] * bs
    for xi, det in enumerate(prediction):
        det = det.clone()
        det[:, :4] = xywh2xyxy(det[:, :4])       # 【修改】cx,cy,w,h -> x1,y1,x2,y2
        # 原来不做转换，后面所有框坐标都是错的，IoU 恒为 0，等于全错
        if nc > 1:
            obj, cls = det[:, 4:5], det[:, 5:]
            conf = obj * cls                     # ★核心：置信度 = 目标置信度 × 类别概率
            class_conf, cls_idx = conf.max(1, keepdim=True)
            det = torch.cat((det[:, :4], class_conf, cls_idx.float()), 1)
        else:
            det = torch.cat((det[:, :4], det[:, 4:5], torch.zeros_like(det[:, 4:5])), 1)
        keep = det[:, 4] > conf_thres            # 先按置信度粗筛
        det = det[keep]
        if det.shape[0] == 0:
            continue
        if classes is not None:
            det = det[(det[:, 5:6] == torch.tensor(classes, device=det.device)).any(1)]
        boxes, scores, labels = det[:, :4], det[:, 4], det[:, 5]
        idx = torchvision.ops.nms(boxes, scores, iou_thres)   # ★核心：torchvision 的高效 NMS
        idx = idx[:max_det]                                  # 单图最多保留 300 个框
        output[xi] = det[idx]
    return output


def imwrite_unicode(path, img, ext=None):
    """【修改】新增：保存图片（支持中文等非 ASCII 路径）。

    Windows 下 cv2.imwrite 遇到含中文的路径会静默返回 False（不报错、也不出图），
    这里改用 cv2.imencode 编码后以二进制写入，任何路径都能保存。
    """
    path = Path(path)
    ext = ext or path.suffix or '.jpg'
    ok, buf = cv2.imencode(ext, img)
    if not ok:
        raise IOError(f'图像编码失败: {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'wb') as f:
        f.write(buf.tobytes())
    return str(path)
```

**运行方式**

```bash
# 精度评估（默认读 runs/train/exp7/weights/best.pt + 90 张验证集）
python test.py
python test.py --device 0                          # 指定 GPU
python test.py --weights runs/train/exp7/weights/last.pt --conf-thres 0.25

# 检测预览（默认读 dataset/infer 100 张，输出到 runs/detect/exp7）
python detect.py --device 0
python detect.py --source dataset/infer --save-txt        # 同时输出框坐标 txt
python detect.py --source 某张图.jpg --conf-thres 0.6     # 单图 + 提高阈值
```

---

## 附：完整运行流程（七部分串起来）

```bash
# 0) 装依赖
pip install -r requirements.txt

# 1)（二）数据准备：已经有 dataset 就直接跳过
python prepare_data.py

# 2)（三）(四)（五）是模块：分别由 dataset / model / loss 类提供，被下面的脚本自动 import，不单独运行

# 3)（六）训练
python train.py --epochs 30 --batch-size 16 --img-size 320 --device 0 --workers 4 --name exp7
#    -> 权重落在 runs/train/exp7/weights/{last.pt, best.pt}

# 4)（七）评估
python test.py --device 0
#    -> Precision / Recall / mAP@0.5

# 5)（七）预览
python detect.py --device 0 --save-txt
#    -> 图片落在 runs/detect/exp7/，坐标在 runs/detect/exp7/labels/
```

**各模块之间的数据流转（一句话版）**

```
prepare_data.py  dataset/images + annotations_xml
                 → labels/*.txt + train.txt/valid.txt + captcha.yaml
                        ↓（被 datasets.py 读取）
LoadImagesAndLabels → letterbox + 标签坐标映射 → (img, targets)
                        ↓
Model(Darknet53 + FPN + Detect) → 训练返回三尺度原始特征 / 推理返回 6300 个解码框
                        ↓
ComputeLoss → (框 CIoU + 置信度 BCE + 类别 BCE) → 反传更新
                        ↓
validate（train.py 内）→ P / R / mAP@0.5 → 决定 best.pt
                        ↓
test.py 复用 validate 出最终指标；detect.py 走 NMS + scale_coords + 画框保存
```

**本项目实测结果（可直接作为报告结论）**

| 指标 | 数值 |
|---|---|
| 训练配置 | 30 epochs，batch 16，img 320，SGD(lr 0.01, momentum 0.937)，CosineAnnealing |
| 训练耗时 | 约 50~60 s / epoch（RTX 4060 Laptop，约 30 分钟） |
| mAP@0.5 | **0.9507** |
| Precision | **0.8547** |
| Recall | **0.9489** |
| 验证集规模 | 90 张 / 372 个真值目标 |
| 检测预览 | `dataset/infer` 100 张全部出图，框基本落在汉字上 |

> 阈值说明：`test.py` 用 `conf 0.001` 是为了把 P-R 曲线画全（mAP 口径）；
> `detect.py` 用 `conf 0.5 / iou 0.3` 是为了"看得舒服"——本数据目标非常密集，
> 阈值放低会出现大量重叠框（实测 0.25 时每图 20+ 个框）。

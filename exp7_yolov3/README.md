# 实验七　使用 PyTorch 实现 YOLOv3 的验证码识别

> 对应教材《Python 深度学习实战——基于 PyTorch》第 12 章。
> 课程：神经网络与深度学习　　实验类型：目标检测综合实验

## 一、实验目的

1. 理解 YOLOv3 的基本原理：Darknet-53 主干、三尺度检测头、先验框与边界框预测；
2. 掌握目标检测项目的完整流程：数据采集与标注、XML 标签转 YOLO 格式、数据集划分、模型训练、测试评估与结果预览；
3. 能够使用 PyTorch 完成验证码中汉字目标的定位与分类，并根据 loss、mAP 等指标分析训练效果。

## 二、实验任务

给定带纹理背景的汉字验证码图片（`dataset/images`，共 600 张已标注样本），训练一个
YOLOv3 单类检测模型，定位图中每一个文字目标（类别 `chinese`），并在未标注图片
（`dataset/infer`）上预览检测框。

## 三、目录结构

```
exp7_yolov3_captcha/
├── prepare_data.py        # 数据准备：XML 标注 -> YOLO txt，划分训练/验证集
├── train.py               # 模型训练入口
├── test.py                # 验证集精度评估（Precision / Recall / mAP@0.5）
├── detect.py              # 检测预览：画框并保存结果图
├── requirements.txt       # 依赖清单（兼容新版 Python / PyTorch）
├── models/
│   ├── common.py          # Conv / Bottleneck / Concat 基础模块
│   ├── yolo.py            # Darknet-53 主干 + FPN 颈部 + Detect 检测头
│   └── yolov3-captcha.yaml# 模型类别数与先验框配置
├── utils/
│   ├── datasets.py         # 训练/验证/推理图像加载器与基础增强
│   ├── loss.py             # CIoU 框回归 + 置信度 BCE + 类别 BCE 损失
│   ├── general.py          # 坐标变换、IoU、letterbox、NMS 等工具
│   ├── torch_utils.py      # 设备选择、权重初始化、模型统计
│   └── plots.py           # 检测框可视化
└── dataset/
    ├── images/             # 600 张已标注验证码图片
    ├── labels/            # 600 个 YOLO 格式标签（cls cx cy w h，归一化）
    ├── annotations_xml/   # LabelImg 导出的原始 XML 标注
    ├── infer/             # 待检测预览图片（示例 100 张）
    ├── captcha.yaml       # 数据集配置：train/val 路径、类别数、类名
    ├── captcha.names       # 类别名文件
    ├── train.txt           # 训练集图片清单（510 张）
    └── valid.txt           # 验证集图片清单（90 张）
```

## 四、环境安装

建议 Python 3.10 ~ 3.12、PyTorch 2.x（无 GPU 可使用 CPU，完整训练建议配备 CUDA GPU）。

```bash
pip install -r requirements.txt
```

## 五、实验步骤

### 1. 数据准备（已随包完成，可重新生成）

```bash
python prepare_data.py --dataset dataset --val-ratio 0.15 --seed 42
```

脚本解析 `annotations_xml/` 中的 XML 标注，提取目标类别与边界框，转换为 YOLO 归一化
格式 `class cx cy w h` 写入 `labels/`，并按 15% 比例划分验证集，生成
`train.txt`、`valid.txt`、`captcha.yaml`。

### 2. 模型训练

```bash
# 完整训练（建议 GPU）
python train.py --epochs 50 --batch-size 8 --img-size 320 --data dataset/captcha.yaml

# CPU 快速冒烟测试（少量图片、少量轮次，仅验证流程可跑通）
python train.py --epochs 6 --batch-size 4 --img-size 256 --subset 80 --workers 0 --name smoke
```

常用参数：

| 参数 | 含义 |
| --- | --- |
| `--epochs` | 训练轮数 |
| `--batch-size` | 批大小 |
| `--img-size` | 输入图像尺寸（边长，自动对齐 32 的倍数） |
| `--data` | 数据集配置 yaml |
| `--weights` | 预训练权重路径，留空从零训练 |
| `--device` | 设备号，如 `0`；无 GPU 填 `cpu` |
| `--subset` | 调试用，仅取前 N 张图片，0 表示全部 |

训练过程中每轮输出 loss、Precision、Recall、mAP@0.5；权重保存到
`runs/train/<name>/weights/`（`last.pt` 为最新一轮，`best.pt` 为最优一轮）。

### 3. 模型测试

```bash
python test.py --weights runs/train/exp7/weights/best.pt --data dataset/captcha.yaml
```

在验证集上计算 Precision、Recall 与 mAP@0.5。

> 说明：`--conf-thres` 默认 0.001（统计 mAP 需要低阈值把所有候选都算进去），
> `--iou-thres` 默认 0.5；只想看部署时的实际精度可以加 `--conf-thres 0.25`。

### 4. 检测预览

```bash
python detect.py --weights runs/train/exp7/weights/best.pt --source dataset/infer --save-txt
```

结果图片保存到 `runs/detect/<name>/`，`--save-txt` 同时输出框坐标 txt。
默认 `--conf-thres 0.5`、`--iou-thres 0.3`：验证码里的文字非常密集，
阈值调低会画出大量重复框；想要更多候选框可自行降低。

## 六、实验要点与重难点

- **重点**：YOLOv3 三尺度预测原理；YOLO 标签格式（归一化中心点宽高）；训练—验证—预览完整流程。
- **难点**：先验框与目标的匹配；CIoU 框回归损失；小目标（验证码文字）在 P3/8 尺度上的检测；
  训练不足时背景误检较多，需通过增加轮数、调整输入尺寸与置信度阈值改善。
- **注意**：CPU 训练速度较慢，冒烟测试仅验证流程；正式评估精度请在 GPU 上完成完整训练。

## 七、常见问题

1. **提示无法读取图像 / 找不到标签**：确认 `dataset/captcha.yaml` 中 train/val 清单路径正确，
   且 `images/` 与 `labels/` 中下标文件名一一对应。
2. **CUDA 内存不足**：减小 `--batch-size`，或使用 `--device cpu` 排查。
3. **检测框过多/过少**：调整 `detect.py` 的 `--conf-thres`（置信度阈值）与 `--iou-thres`（NMS IoU 阈值）。
4. **随包 smoke 权重**：`runs/train/exp7/weights/` 下是 30 轮训练得到的权重
   （验证集 mAP@0.5 ≈ 0.951，P ≈ 0.855，R ≈ 0.949），`test.py`、`detect.py` 默认路径即为它，
   可以直接用来复现结果。

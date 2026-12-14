# 实验九：用 PyTorch 进行视频处理（短视频版权检测）

对应教材第 14 章《实战：用 PyTorch 进行视频处理》，目标是检测某个短视频是否为
某个版权长视频的片段。完整流程：**数据准备 → 关键帧提取 → ResNet-18 特征提取 →
L2 正则化 → 相似度初筛 → 帧级对齐细筛 → 输出匹配时间段**。

## 一、环境要求

- Python 3.10 ~ 3.12（已在 Python 3.12 验证）
- PyTorch 2.x（CPU / CUDA 版本均可），torchvision 与 torch 版本匹配
- 系统建议安装 FFmpeg / ffprobe（用于抽取 I 帧）；未安装时代码自动回退到 OpenCV 均匀抽帧

安装依赖：

```bash
pip install -r requirements.txt
# CPU 版 PyTorch 参考命令
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
```

## 二、目录与文件

| 文件 | 对应章节 | 作用 |
| --- | --- | --- |
| `config.py` | 14.3 / 14.4 | 路径、模型尺寸、初筛细筛阈值等全局配置 |
| `dataset.py` | 14.2.1 | `MyDataset`：继承 `Dataset`，重写 `__init__ / __getitem__ / __len__` |
| `keyframe_extractor.py` | 14.2.2 | `KeyFrameExtractor`：FFmpeg/ffprobe 抽 I 帧与时间戳，OpenCV 兜底 |
| `feature_extractor.py` | 14.3.1 | `Img2Vec`：ResNet-18 + 前向钩子提取 512 维帧特征 |
| `similarity.py` | 14.3.2 / 14.3.3 | L2 归一化、`cal_sims`、`cal_dists` 余弦距离相似度 |
| `frame_alignment.py` | 14.3.4 | DAG 最长路径帧级对齐 `get_frame_alignment` |
| `train.py` | 14.4.1 | 初筛（Top-20）+ 帧级细筛，输出匹配视频与时间段 |
| `main.py` | 全章 | 真实数据 / 内置演示两种入口 |

## 三、运行方式

### 1. 内置演示（无需下载数据集，验证流水线正确性）

```bash
python main.py --demo
```

演示自动生成模拟帧：`r2` 复制了 `q1` 的一段帧（加噪声），预期检测结果 `q1 -> r2`。

### 2. 真实数据集（CCF 视频版权检测开源数据集）

按如下目录放置数据：

```
data/
├── query/    # 侵权短视频 MP4（约 3000 个）
├── refer/   # 版权长视频 MP4（约 200 个）
└── train.csv# 对应关系与匹配时间段（可选，用于评估）
```

执行：

```bash
python main.py --data-root ./data
```

关键帧输出到 `frames/`，匹配结果写入 `predictions.csv`
（列：query_video, refer_video, query_ms, refer_ms, score）。

## 四、相对教材示例代码的现代化适配

- 移除已弃用的 `Variable`，直接使用张量；
- ResNet-18 权重改用 `ResNet18_Weights.DEFAULT` 枚举，避免 `weights=` 字符串告警；
- 特征层输出经全局平均池化后展平，形状更稳健；
- `DataLoader` 多进程置 `num_workers=0`，兼容 Windows / 无共享内存环境；
- FFmpeg 命令改为参数列表 + `subprocess.run`，避免 shell 转义问题；
- 相似度与对齐逻辑补全空向量、零范数、无匹配路径等边界处理。

## 五、关键超参数（`config.py`）

| 参数 | 默认值 | 含义 |
| --- | --- | --- |
| `IMG_SIZE` | 224 | ResNet 输入尺寸 |
| `BATCH_SIZE` | 16 | 特征抽取批大小 |
| `PRE_TOP_K` | 20 | 初筛保留的候选长视频数量 |
| `FRAME_TOP_K` | 3 | 每帧候选匹配帧数量 |
| `MIN_SIM` | 0.85 | 帧级匹配最低余弦相似度 |
| `MAX_STEP` | 10 | 对齐路径允许的最大帧序号跨度 |

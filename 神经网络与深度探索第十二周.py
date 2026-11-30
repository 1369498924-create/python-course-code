# -*- coding: utf-8 -*-
"""实验六 音频转 MIDI（音符序列）—— 11 层卷积网络实现
================================================================================
整条流水线（与实验指导一一对应）：
1) 音频分段与预处理：预加重 0.97、重采样 16 kHz、帧移 10 ms
2) 常数 Q 变换 CQT：87 个音高 bin（MIDI 21~107）
3) 每段取 87×173 的对数幅度谱图 —— 模型输入
4) 11 层卷积（Conv2d + BatchNorm2d + ReLU）堆叠
5) 自适应池化压到 87×6 -> 展平 522 维
6) 全连接 + Sigmoid 多标签输出（87 音高 × 6 时间片）
7) BCEWithLogitsLoss 训练，RMSE / MAE / ACC / P / R / F1 评估
   优化器 Adam，学习率策略 ReduceLROnPlateau，另加早停
数据来源（两种模式自动切换）：
1) 真实模式：脚本目录或 ./data 下存在同名 .wav/.mp3 + .mid 配对，就用真实数据
2) 合成模式：找不到真实配对，就用内置谐波合成"歌曲"+ 与之严格对应的真值音符事件，
   仍然走完全相同的 CQT 预处理流水线
运行方式：
python 神经网络与深度探索第十二周.py            # 正常跑，跑完弹窗显示结果图
python 神经网络与深度探索第十二周.py --no-show   # 只保存图片，不弹窗
================================================================================
"""

from __future__ import annotations    # 启用延迟注解求值，可以放心写 list[int]、dict[str, float] 这类新语法
import argparse                        # 解析命令行参数（--no-show / --epochs / --patience / --batch-size）
import csv                             # 输出逐轮训练日志 training_log.csv
import json                            # 输出超参数与最终结果 hyperparams.json
import os                              # 目录创建、路径拼接、文件存在性判断
import sys                             # 读取 sys.argv，在导入 pyplot 之前就判断有没有 --no-show
import time                            # 统计数据集构建与训练耗时
from typing import Dict, List, Tuple   # 类型注解：字典 / 列表 / 元组
import librosa                         # 音频读写、CQT 变换、MIDI 音高转频率
import matplotlib                      # 选绘图后端，这一步必须早于 import pyplot


def fix_qt_plugin_path() -> bool:  # 定义函数：修复 Qt 插件路径，返回 Qt 是否可用
    r"""修复 Qt 平台插件路径（本机 0xC0000409 崩溃的根因）。
    本机 venv 里的 Qt5Core.dll 由 Anaconda 编译，运行时会把 Qt 根目录推断成 D:\conda，
    于是去 D:\conda\platforms 找平台插件而失败，表现为：
    弹出 "Could not find the Qt platform plugin windows" 后进程挂死，
    或在 savefig 阶段直接以 0xC0000409 崩溃退出。
    解决办法是把插件目录显式指回 venv 内 PyQt5 自带的 Qt5\plugins。
    返回 True 表示 Qt 可用，可以正常弹窗出图。
    """
    try:                                                                # 下面每一步都可能因环境差异失败，统一兜底
        import importlib.util                                           # 用来定位 PyQt5 装在哪个目录
        spec = importlib.util.find_spec("PyQt5")                        # 查 PyQt5 包的模块规格
        if spec is None or not spec.submodule_search_locations:         # 没装 PyQt5 或找不到包目录
            return False                                                # 判定 Qt 不可用
        qt5_dir = os.path.join(list(spec.submodule_search_locations)[0], "Qt5")  # venv 里的 PyQt5\Qt5 目录
        plugins = os.path.join(qt5_dir, "plugins")                      # Qt 插件总目录
        if not os.path.isdir(os.path.join(plugins, "platforms")):       # platforms 子目录不存在
            return False                                                # 没有 qwindows.dll，判定不可用
        os.environ.setdefault("QT_PLUGIN_PATH", plugins)                # 把插件总目录强制指向 venv 内路径
        os.environ.setdefault("QT_QPA_PLATFORM_PLUGIN_PATH", os.path.join(plugins, "platforms"))  # 再指定平台插件目录
        from PyQt5.QtWidgets import QApplication                        # 真正导入 Qt 应用对象
        app = QApplication.instance() or QApplication([])               # 已有实例就复用，否则新建一个空应用
        return app is not None                                          # 建成功说明 Qt 可用
    except Exception:                                                   # 任何异常都只说明这台机器弹不了窗
        return False                                                    # 交回 False，调用处会退回 Agg 后端


KEEP_OPEN = False                                                    # 标记：绘图后是否保留 figure，最后由 plt.show() 统一弹窗
if "--no-show" in sys.argv:                                          # 命令行带了 --no-show：只要图片文件，不要窗口
    matplotlib.use("Agg", force=True)                                # 切到不画界面的 Agg 后端
    print("[绘图] --no-show：使用 Agg 无界面后端，不弹窗")              # 提示当前后端
elif fix_qt_plugin_path():                                           # 否则先尝试把 Qt 插件路径修好
    matplotlib.use("qtagg", force=True)                              # 修好了就用 qtagg，可以真实弹窗
    KEEP_OPEN = True                                                 # 标记：结尾要调 plt.show()
    print("[绘图] Qt 后端已就绪：训练结束后弹出结果图，关闭窗口后脚本结束")  # 提示
else:                                                                # Qt 修不好
    matplotlib.use("Agg", force=True)                                # 退回 Agg，只存文件
    print("[绘图] Qt 不可用，退回 Agg，改用系统图片查看器打开结果图")      # 提示

import matplotlib.pyplot as plt                                      # 现在才导入 pyplot，此时后端已经固定
import numpy as np                                                   # 数值计算：波形、谱图、标签
import torch                                                         # 深度学习框架
import torch.nn as nn                                                # 网络层与损失函数
import torch.optim as optim                                          # 优化器与学习率调度器
from torch.utils.data import DataLoader, Dataset                     # 批加载器与数据集基类

try:                                                                 # 尝试导入 MIDI 解析库
    import mido                                                      # 读取 .mid 文件里的音符事件
    HAS_MIDO = True                                                  # 标记：真实配对模式可用
except Exception:                                                    # 没装 mido 也不影响合成模式
    HAS_MIDO = False                                                 # 标记：跳过真实配对查找


# ==============================================================================
# 一、实验配置：所有超参数集中在这里，便于写进 json 复现
# ==============================================================================
SEED = 42                                    # 全局随机种子，固定后每次跑结果一致
SR = 16000                                   # 采样率 16 kHz
PRE_EMPH = 0.97                              # 预加重系数，一阶差分抬高高频
WIN_LEN_MS = 25                              # 分析帧长 25 ms（仅作参考说明，CQT 不需要固定窗长）
HOP_LENGTH = 160                             # 帧移 160 个采样点
HOP_MS = HOP_LENGTH / SR * 1000              # 帧移换算成毫秒 = 10 ms
IN_FRAMES = 173                              # 输入时间方向的帧数
PITCH_LOW = 21                               # 音高下界：MIDI 21 就是钢琴最低音 A0
N_PITCH = 87                                 # 音高个数：MIDI 21~107 正好 87 个
IN_HEIGHT = N_PITCH                          # 输入的高（音高）维 = 87
IN_WIDTH = IN_FRAMES                         # 输入的宽（时间）维 = 173
OUT_SLICES = 6                               # 一个 0.5 s 标签段内部再切成 6 个时间片
OUT_HEIGHT = N_PITCH                         # 输出的高（音高）维 = 87
OUT_WIDTH = OUT_SLICES                       # 输出的宽（时间）维 = 6
OUT_DIM = OUT_HEIGHT * OUT_WIDTH             # 输出总维度 = 87×6 = 522
SEG_SEC = 0.5                                # 标签切片长度 0.5 s
FPS = SR / HOP_LENGTH                        # 帧率 = 16000/160 = 100 帧每秒
AUDIO_WIN_SEC = IN_FRAMES * HOP_LENGTH / SR  # 音频窗长度 = 173×10 ms = 1.73 s
WIN_LEAD_SEC = AUDIO_WIN_SEC / 2 - SEG_SEC / 2  # 音频窗相对标签段的前移量 = 0.615 s，让标签段落在窗中心
BATCH_SIZE = 8                               # 批大小
EPOCHS = 30                                  # 最多训练轮数
LR = 3.0e-4                                  # 初始学习率
VAL_RATIO = 0.2                              # 验证集占全部歌曲的比例
SCHED_FACTOR = 0.5                           # 学习率衰减系数：每次降一半
SCHED_PATIENCE = 3                           # 连续 3 轮验证损失不降就降学习率
THRESHOLD = 0.5                              # Sigmoid 概率转 0/1 的判定阈值
CONV_OUT_CH = 64                             # 最后一层卷积的输出通道数（下面配置里也是 64）
N_SYNTH_SONGS = 100                          # 合成歌曲数量
SYNTH_SECONDS = 6.0                          # 每首合成歌曲时长
EARLY_STOP_PATIENCE = 10                     # 验证损失连续 10 轮无改善就早停
EARLY_STOP_MIN_DELTA = 1e-4                  # 判定"有改善"的最小下降幅度，避免浮点抖动误判

# 卷积网络结构：(输出通道, 卷积核边长, (音高方向步长, 时间方向步长), padding)
# 音高方向步长恒为 1（保住 87 行，后面才能池化到 87×6），时间方向前 4 层步长 1、之后为 2 逐层压缩
CONV_CFG = [  # 11 层卷积结构表：每行一个卷积块（通道数, 核边长, 步长, padding）
    (4, 3, (1, 1), 1),                       # 第 1 层：1 -> 4 通道，3×3 小核，时间步长 1
    (8, 3, (1, 1), 1),                       # 第 2 层：4 -> 8 通道
    (12, 3, (1, 1), 1),                      # 第 3 层：8 -> 12 通道
    (16, 3, (1, 1), 1),                      # 第 4 层：12 -> 16 通道
    (24, 3, (1, 2), 1),                      # 第 5 层：16 -> 24 通道，时间方向步长 2 开始压缩
    (32, 3, (1, 2), 1),                      # 第 6 层：24 -> 32 通道
    (32, 3, (1, 2), 1),                      # 第 7 层：32 -> 32 通道
    (48, 3, (1, 2), 1),                      # 第 8 层：32 -> 48 通道
    (48, 3, (1, 2), 1),                      # 第 9 层：48 -> 48 通道
    (64, 3, (1, 2), 1),                      # 第 10 层：48 -> 64 通道
    (64, 3, (1, 2), 1),                      # 第 11 层：64 -> 64 通道，共 11 层卷积
]  # 结构表到此结束

# ==============================================================================
# 二、随机种子与运行设备
# ==============================================================================
def set_seed(seed: int = SEED) -> None:  # 定义函数：固定所有随机源
    """固定所有随机源，保证实验可复现。"""
    np.random.seed(seed)                        # 固定 numpy 的随机源（合成数据、划分都用它）
    torch.manual_seed(seed)                     # 固定 PyTorch CPU 侧随机源（权重初始化、shuffle）
    torch.cuda.manual_seed_all(seed)            # 固定所有 GPU 的随机源
    torch.backends.cudnn.deterministic = True   # 让 cuDNN 走确定性算法，结果可复现
    torch.backends.cudnn.benchmark = False      # 关闭自动选最快卷积算法，避免结果抖动


def get_device() -> torch.device:  # 定义函数：选择 GPU 或 CPU
    """有 GPU 就用 GPU，否则回退 CPU。"""
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")  # 自动判断可用设备


# ==============================================================================
# 三、音频预处理：预加重 + 常数 Q 变换 CQT
# ==============================================================================
def pre_emphasis(y: np.ndarray, coef: float = PRE_EMPH) -> np.ndarray:  # 定义函数：一阶差分预加重
    """一阶差分预加重：y[n] = x[n] - coef * x[n-1]，抬高高频、压住低频。"""
    if y.size == 0:                             # 空音频直接返回，避免后面索引越界
        return y                                # 原样返回
    out = np.append(y[0], y[1:] - coef * y[:-1])  # 首点保留，其余做一阶差分
    return out.astype(np.float32)               # 统一成 float32，省显存也够精度


def wave_to_cqt(y: np.ndarray) -> np.ndarray:  # 定义函数：波形转 CQT 对数幅度谱
    """常数 Q 变换：以 MIDI 21 为最低音高，共 87 个对数频率 bin。
    librosa.cqt 内部会按各音高的中心频率改变滤波窗长度（低频窗长、高频窗短），
    这就是 CQT 与固定窗长的 STFT 的本质区别，所以不需要人为指定 25 ms 窗。
    最后取幅度、转 dB，得到对数幅度谱，形状 [87, 帧数]。
    """
    cqt = librosa.cqt(                          # 调 librosa 的常数 Q 变换
        y,                                      # 输入波形（已做过预加重）
        sr=SR,                                  # 采样率 16 kHz
        hop_length=HOP_LENGTH,                  # 帧移 160，保证帧率 100 帧/秒
        fmin=librosa.midi_to_hz(PITCH_LOW),      # 最低频率：MIDI 21 对应的 27.5 Hz
        n_bins=N_PITCH,                         # 一共 87 个 bin，正好一个 bin 一个音高
        bins_per_octave=12,                     # 每个八度 12 个 bin，与十二平均律对齐
    )  # librosa.cqt 参数到此结束
    mag = np.abs(cqt).astype(np.float64)        # 取复数幅度并升到 float64，减少后续对数误差
    return 20.0 * np.log10(mag + 1e-8)          # 幅度转 dB，加 1e-8 防止 log(0)


def song_segments(spec: np.ndarray, n_seg: int) -> List[np.ndarray]:  # 定义函数：整曲谱图按 0.5 s 切段并标准化
    """把整首曲子的 CQT 谱按 0.5 s 一档切段，每段取 173 帧（1.73 s 窗），
    窗以 0.5 s 标签段为中心，首尾越界部分用 0 填充；
    每段再做"减均值除标准差"的标准化，抵消不同歌曲的音量差异。
    """
    segs: List[np.ndarray] = []                 # 存所有切好的谱图片段
    total_frames = spec.shape[1]                # 整首曲子一共多少帧
    for i in range(n_seg):                      # 逐段切
        f0 = int(round((i * SEG_SEC - WIN_LEAD_SEC) * FPS))  # 该段音频窗的起始帧号（可能为负）
        f1 = f0 + IN_FRAMES                     # 该段音频窗的结束帧号（不含）
        seg = np.zeros((IN_HEIGHT, IN_WIDTH), dtype=np.float32)  # 先铺一张全 0 的谱图
        a, b = max(0, f0), min(total_frames, f1)  # 与真实帧范围求交，去掉越界部分
        if b > a:                               # 交集非空才填数据
            seg[:, a - f0:b - f0] = spec[:, a:b]  # 把真实谱图贴到对应列位置
        seg = (seg - seg.mean()) / (seg.std() + 1e-6)  # 逐样本标准化，减均值除标准差（加 1e-6 防除零）
        segs.append(seg.astype(np.float32))     # 存成 float32，随后堆成批量张量
    return segs                                 # 返回 n_seg 张 87×173 的谱图


def events_to_label(events: List[Tuple[float, float, int]], seg_idx: int) -> np.ndarray:  # 定义函数：音符事件转 87×6 的 0/1 标签
    """由音符事件（起始秒、结束秒、MIDI 音高）生成 87×6 的 0/1 标签。
    标签段覆盖 [seg_idx*0.5, seg_idx*0.5 + 0.5)，内部等分成 6 个时间片；
    只要某个音符与某个时间片有重叠，就把对应格子记成 1（多标签），最后展平成 522 维。
    """
    label = np.zeros((OUT_HEIGHT, OUT_WIDTH), dtype=np.float32)  # 先建一张全 0 的 87×6 标签
    t0 = seg_idx * SEG_SEC                      # 当前标签段的起点时间（秒）
    cell = SEG_SEC / OUT_SLICES                 # 单个时间片的长度 = 0.5/6 秒
    for (onset, offset, note) in events:        # 逐个音符事件处理
        row = note - PITCH_LOW                  # 音高换算成行号（0~86）
        if not (0 <= row < N_PITCH):            # 超出 87 个音高范围的音符直接丢掉
            continue                            # 跳过这个音符
        for j in range(OUT_SLICES):             # 遍历 6 个时间片
            a = t0 + j * cell                   # 该时间片的起点时间
            b = a + cell                        # 该时间片的终点时间
            if min(offset, b) - max(onset, a) > 1e-6:  # 音符与时间片的重叠长度大于 0
                label[row, j] = 1.0             # 说明这一刻在发声，记 1
    return label.reshape(-1)                    # 展平成 522 维，和网络输出对齐


# ==============================================================================
# 四、合成数据：谐波叠加波形 + 严格对应的真值音符事件
# ==============================================================================
def synth_song(seed: int, duration: float = SYNTH_SECONDS) -> Tuple[np.ndarray, List[Tuple[float, float, int]]]:  # 定义函数：合成一首歌曲及其真值音符事件
    """合成一首"歌曲"：按 0.5 s 一档随机发声若干个音高（有和弦感），
    每个音用正弦基频 + 2 次 + 3 次谐波叠加，加指数衰减包络和轻微底噪；
    同时返回与之严格对应的音符事件列表，用来生成标签。
    """
    rng = np.random.RandomState(seed)           # 每首歌独立随机源，保证同一 seed 结果确定
    n = int(duration * SR)                      # 总采样点个数
    y = np.zeros(n, dtype=np.float32)           # 用来累积整首歌的波形
    events: List[Tuple[float, float, int]] = []  # 记录 (起始秒, 结束秒, 音高)
    t = 0.0                                     # 当前写入的时间位置（秒）
    while t < duration - SEG_SEC:               # 循环铺音符，留出最后 0.5 s 不越界
        n_notes = int(rng.choice([2, 2, 3, 3, 4]))  # 这一档同时响几个音（2~4 个，偏 2、3）
        center = int(rng.randint(30, 86))       # 随机选一个音区中心
        notes = rng.choice(np.arange(center - 5, center + 6), size=n_notes, replace=False)  # 在中心附近挑音，且不重复
        notes = np.clip(notes, PITCH_LOW + 2, PITCH_LOW + N_PITCH - 3)  # 夹住音高，避免越过 87 个 bin 的边界
        dur = float(rng.choice([0.5, 0.75, 1.0, 1.25]))  # 这一档每个音的持续时间
        for note in notes:                      # 逐个音合成波形
            f0 = librosa.midi_to_hz(float(note))  # 音高转基频（Hz）
            s_idx = int(t * SR)                 # 起始采样点
            e_idx = min(n, int((t + dur) * SR))  # 结束采样点，且不超过总长度
            if e_idx <= s_idx:                  # 极端情况：区间为空
                continue                        # 跳过这个音
            idx = np.arange(e_idx - s_idx)      # 该音内部的采样序号
            env = np.exp(-idx / (SR * 0.35))    # 指数衰减包络，时间常数 0.35 s，像钢琴的衰减
            wave = np.zeros(len(idx), dtype=np.float32)  # 用来累加各次谐波
            for h, amp in ((1, 1.0), (2, 0.45), (3, 0.2)):  # 基频满幅，2 次谐波 0.45，3 次谐波 0.2
                f = f0 * h                      # 该次谐波的频率
                if f < SR / 2 - 100:            # 只要不越过奈奎斯特频率（留 100 Hz 余量）
                    wave += (amp * np.sin(2 * np.pi * f * idx / SR)).astype(np.float32)  # 叠加正弦分量
            y[s_idx:e_idx] += (env * wave * 0.22).astype(np.float32)  # 乘包络与幅度后再混进整首歌
            events.append((t, min(t + dur, duration), int(note)))     # 记录真值音符事件
        t += dur + float(rng.choice([0.0, 0.05, 0.1]))  # 推进时间，偶尔留一点空隙
    y += rng.randn(n).astype(np.float32) * 0.008  # 叠一点点高斯底噪，让数据不至于过分干净
    peak = float(np.max(np.abs(y))) + 1e-8       # 找波形峰值（加 1e-8 防 0 除）
    y = (y / peak * 0.9).astype(np.float32)      # 归一化到 ±0.9，统一音量
    return y, events                             # 返回波形和真值事件


def build_synthetic_dataset(cache_path: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:  # 定义函数：构建合成数据集（带 npz 缓存）
    """生成（或从缓存读取）合成数据集，返回三个数组：
    X: [N, 87, 173] float32 谱图特征
    Y: [N, 522] float32 多标签
    G: [N] int32 每个样本属于第几首歌（按曲划分训练/验证时要用，避免相邻切片泄漏）
    """
    if os.path.isfile(cache_path):              # 缓存文件已存在就直接读，省下几十秒预处理时间
        data = np.load(cache_path)              # 读 npz
        print(f"[数据] 命中缓存 {os.path.basename(cache_path)}，直接加载 "  # 这行与下一行拼成一条打印语句，报告命中的缓存文件
              f"（{data['X'].shape[0]} 个样本）")  # 打印命中缓存的样本数
        return data["X"], data["Y"], data["G"]  # 直接返回缓存里的三个数组
    print(f"[数据] 未找到真实音频 - MIDI 配对，改用内置合成数据 "  # 这行与下一行拼成一条打印语句，报告改用合成数据
          f"（{N_SYNTH_SONGS} 首 × {SYNTH_SECONDS} s）跑通完整流水线 ")  # 提示走合成模式
    X, Y, G = [], [], []                        # 三个列表，分别收特征、标签、歌曲编号
    t_start = time.time()                       # 记录开始时间，用于打印进度
    for s in range(N_SYNTH_SONGS):              # 逐首合成
        wav, events = synth_song(seed=1000 + s)  # 用固定 seed 合成第 s 首及其真值事件
        y = pre_emphasis(wav)                   # 第一步预处理：预加重
        spec = wave_to_cqt(y)                   # 第二步预处理：CQT 得到 87×T 对数谱
        n_seg = max(1, int((SYNTH_SECONDS - SEG_SEC) / SEG_SEC))  # 这首能切几段（6 s 约切 11 段）
        segs = song_segments(spec, n_seg)       # 按 0.5 s 一档切成 n_seg 张谱图
        for i, seg in enumerate(segs):          # 逐段配对标签
            X.append(seg)                       # 存谱图特征
            Y.append(events_to_label(events, i))  # 存第 i 段的 522 维标签
            G.append(s)                         # 记下它属于第 s 首
        if (s + 1) % 10 == 0 or s == N_SYNTH_SONGS - 1:  # 每处理 10 首或最后一首时报一次进度
            print(f"  已处理 {s + 1:>2d}/{N_SYNTH_SONGS} 首，累计 {len(X)} 个样本，"  # 这行与下一行拼成一条打印语句，报告预处理进度
                  f" 耗时 {time.time() - t_start:.1f} s")  # 打印进度与累计样本数
    X = np.stack(X).astype(np.float32)          # 列表堆成数组 [N, 87, 173]
    Y = np.stack(Y).astype(np.float32)          # 列表堆成数组 [N, 522]
    G = np.asarray(G, dtype=np.int32)           # 歌曲编号转成整型数组
    np.savez_compressed(cache_path, X=X, Y=Y, G=G)  # 压缩存盘，下次直接命中缓存
    print(f"[数据] 合成数据集完成：X={X.shape}，Y={Y.shape}，"  # 这行与下一行拼成一条打印语句，报告形状与标签稀疏度
          f" 正样本比例 ={Y.mean():.3f}，缓存已写入 {cache_path}")  # 打印形状与标签稀疏程度
    return X, Y, G                              # 返回三个数组


# ==============================================================================
# 五、真实数据接口：脚本目录或 ./data 下存在 同名音频 + .mid 配对时启用
# ==============================================================================
def find_real_pairs() -> List[Tuple[str, str]]:  # 定义函数：查找同名音频 + MIDI 配对文件
    """在脚本目录与 ./data 下查找同名音频 / MIDI 配对（音频支持 wav/mp3/flac/ogg）。"""
    if not HAS_MIDO:                            # 没装 mido 就解析不了 MIDI
        return []                               # 直接返回空，等同"没有真实数据"
    roots = [SCRIPT_DIR, os.path.join(SCRIPT_DIR, "data")]  # 两个搜索根目录
    audio_exts = (".wav", ".mp3", ".flac", ".ogg")          # 支持的音频后缀
    pairs: List[Tuple[str, str]] = []           # 存 (音频路径, MIDI 路径)
    for root in roots:                          # 逐个根目录扫
        if not os.path.isdir(root):             # 目录不存在就跳过
            continue                            # 继续下一个根目录
        for name in os.listdir(root):           # 遍历目录里的文件
            base, ext = os.path.splitext(name)  # 拆出主名和后缀
            if ext.lower() not in audio_exts:   # 不是音频后缀就跳过
                continue                        # 继续下一个文件
            for mext in (".mid", ".midi", ".MID"):  # 尝试三种 MIDI 后缀写法
                midi_path = os.path.join(root, base + mext)  # 拼同名的 MIDI 路径
                if os.path.isfile(midi_path):   # 找到配对
                    pairs.append((os.path.join(root, name), midi_path))  # 记下这一对
                    break                       # 同一首只算一次
    return pairs                                # 返回全部配对


def read_midi_events(path: str) -> Tuple[List[Tuple[float, float, int]], float]:  # 定义函数：解析 MIDI 文件得到音符事件
    """解析 MIDI 文件，返回 (音符事件列表, 曲长估计秒)。
    速度变化（set_tempo）按逐段累加近似处理，够用即可。
    """
    mid = mido.MidiFile(path)                   # 读入 MIDI 文件
    ticks_per_beat = mid.ticks_per_beat         # 每拍多少 tick
    tempo = 500000                              # 默认 120 BPM（一个四分音符 500000 微秒）
    sec_per_tick = tempo / 1e6 / ticks_per_beat  # 每个 tick 对应多少秒
    events: List[Tuple[float, float, int]] = []  # 音符事件列表
    opened: Dict[int, List[float]] = {}         # 已按下但还没抬起的音符：音高 -> 起始时间栈
    last_sec = 0.0                              # 记录文件里出现过的最大时间，用来收尾未闭合音符
    for track in mid.tracks:                    # 逐条轨道扫描
        abs_sec = 0.0                           # 这条轨道的绝对时间归零
        for msg in track:                       # 逐条消息扫描（delta 时间累加成绝对时间）
            abs_sec += msg.time * sec_per_tick  # 累加这一条消息的间隔
            if msg.type == "set_tempo":         # 遇到变速消息
                tempo = msg.tempo               # 更新当前 tempo
                sec_per_tick = tempo / 1e6 / ticks_per_beat  # 重新计算 tick 对应的秒数
            elif msg.type == "note_on" and msg.velocity > 0:  # 力度大于 0 的 note_on 才算按下
                opened.setdefault(msg.note, []).append(abs_sec)  # 记录该音高的起始时间
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):  # 抬起音符
                stack = opened.get(msg.note)    # 取该音高还没闭合的起始时间
                if stack:                       # 有对应的按下记录
                    onset = stack.pop(0)        # 取出最早的那个起始时间（先按先放）
                    events.append((onset, abs_sec, int(msg.note)))  # 生成一条完整音符事件
                    last_sec = max(last_sec, abs_sec)  # 更新时间轴末尾
    for note, stack in opened.items():          # 处理文件结束时仍未抬起的音符
        for onset in stack:                     # 逐个补上
            events.append((onset, max(last_sec, onset + 0.05), int(note)))  # 强行收尾，至少给 0.05 s 时长
    events.sort(key=lambda e: e[0])             # 按起始时间排序，便于后续按段取用
    return events, last_sec                     # 返回事件列表和曲长估计


def build_real_dataset(pairs: List[Tuple[str, str]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:  # 定义函数：构建真实数据集
    """逐首走真实流水线：音频 -> 预加重 -> CQT -> 切段；MIDI -> 音符事件 -> 87×6 标签。"""
    print(f"[数据] 检测到 {len(pairs)} 组真实音频 - MIDI 配对，使用真实数据 ")  # 提示走真实模式
    X, Y, G = [], [], []                        # 收集特征、标签、歌曲编号
    for s, (wav_path, midi_path) in enumerate(pairs):  # 逐首处理
        try:                                    # 音频读取可能失败（文件损坏、缺 ffmpeg）
            wav, _ = librosa.load(wav_path, sr=SR, mono=True)  # 统一重采样到 16 kHz 单声道
        except Exception as exc:                # 读到一半出错
            print(f"  跳过 {os.path.basename(wav_path)}：读取失败（{exc}）")  # 打印原因并跳过
            continue                            # 处理下一首
        events, midi_len = read_midi_events(midi_path)  # 解析出音符事件和曲长
        y = pre_emphasis(wav)                   # 预加重
        spec = wave_to_cqt(y)                   # CQT 对数谱
        duration = min(len(wav) / SR, midi_len if midi_len > 0 else len(wav) / SR)  # 取音频与 MIDI 时长的较小值
        n_seg = max(1, int((duration - SEG_SEC) / SEG_SEC))  # 能切多少段
        segs = song_segments(spec, n_seg)       # 切成 n_seg 张谱图
        for i, seg in enumerate(segs):          # 逐段配标签
            X.append(seg)                       # 存特征
            Y.append(events_to_label(events, i))  # 存标签
            G.append(s)                         # 记歌曲编号
        print(f"  {os.path.basename(wav_path)}：{n_seg} 段 ")  # 打印这首切了几段
    if not X:                                   # 一首都没成功
        return (np.zeros((0, IN_HEIGHT, IN_WIDTH), np.float32),  # 返回空特征
                np.zeros((0, OUT_DIM), np.float32),               # 返回空标签
                np.zeros((0,), np.int32))                         # 返回空歌曲编号
    return (np.stack(X).astype(np.float32),     # 特征堆成数组
            np.stack(Y).astype(np.float32),     # 标签堆成数组
            np.asarray(G, np.int32))            # 歌曲编号转数组


# ==============================================================================
# 六、Dataset 封装：把 numpy 数组包成 PyTorch 数据集
# ==============================================================================
class CQTMidiDataset(Dataset):  # 定义数据集类：把 numpy 数组包成 PyTorch Dataset
    """__getitem__ 返回 (x, y)：x 形状 [1, 87, 173]，y 形状 [522]。"""
    def __init__(self, features: np.ndarray, labels: np.ndarray):  # 构造函数：numpy 转张量并补通道维
        self.x = torch.from_numpy(features).unsqueeze(1)  # [N, 87, 173] -> [N, 1, 87, 173]，补一个通道维
        self.y = torch.from_numpy(labels)                  # [N, 522]，多标签真值

    def __len__(self) -> int:  # 返回样本总数
        return self.x.shape[0]                             # 样本数，DataLoader 靠它算轮数

    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, torch.Tensor]:  # 按索引返回一个 (特征, 标签) 样本对
        return self.x[idx], self.y[idx]                    # 取出第 idx 个样本的特征和标签


# ==============================================================================
# 七、11 层卷积网络
# ==============================================================================
class Audio2MidiCNN(nn.Module):  # 定义 11 层卷积网络
    """Conv2d -> BatchNorm2d -> ReLU 堆叠 11 层：
    - 卷积核统一 3×3 小核，多层叠加扩大等效感受野，同时压住运算量
    - 音高方向步长恒为 1，保住 87 行；时间方向前 4 层步长 1、之后步长 2 逐层压缩
    - 自适应均值池化把特征图固定成 87×6，无论前面压到多少都能接上
    - 展平 522 维后接全连接，输出 522 个 logits（sigmoid 由 BCEWithLogitsLoss 内部完成）
    """
    def __init__(self):  # 构造函数：按配置逐层搭建网络
        super().__init__()                                 # 初始化父类 nn.Module
        layers: List[nn.Module] = []                       # 用列表按顺序收集各层
        in_ch = 1                                          # 输入通道数：单通道谱图
        for out_ch, ksize, stride, pad in CONV_CFG:        # 按配置逐层堆叠
            layers.append(nn.Conv2d(in_ch, out_ch, kernel_size=ksize, stride=stride, padding=pad, bias=False))  # 卷积层（bias 交给 BN，故关掉）
            layers.append(nn.BatchNorm2d(out_ch))          # 批归一化，稳定训练、加速收敛
            layers.append(nn.ReLU(inplace=True))           # 激活函数，inplace 省内存
            in_ch = out_ch                                 # 下一层的输入通道数等于本层输出通道数
        self.conv_blocks = nn.Sequential(*layers)          # 11 个卷积块串成一个整体
        self.pool = nn.AdaptiveAvgPool2d((OUT_HEIGHT, OUT_WIDTH))  # 自适应池化，固定输出 87×6
        self.fc = nn.Linear(CONV_OUT_CH * OUT_HEIGHT * OUT_WIDTH, OUT_DIM)  # 64×87×6 -> 522，一一对应

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # 前向传播：卷积 -> 池化 -> 展平 -> 全连接
        x = self.conv_blocks(x)                            # [B, 1, 87, 173] -> [B, 64, H', W']
        x = self.pool(x)                                   # 压成 [B, 64, 87, 6]
        x = torch.flatten(x, 1)                            # 展平成 [B, 33408]
        return self.fc(x)                                  # 全连接输出 [B, 522] 的 logits


# ==============================================================================
# 八、评价指标
# ==============================================================================
def batch_metrics(logits: torch.Tensor, target: torch.Tensor) -> Dict[str, float]:  # 定义函数：计算一个 batch 的全部指标
    """一个 batch 的指标：
    BCE —— 二元交叉熵（logits 形式，内部自带 sigmoid，数值更稳）
    RMSE / MAE —— 概率与 0/1 真值的误差，衡量"打分"是否准
    ACC / PRE / REC / F1 —— 阈值 0.5 二值化后的多标签分类指标
    """
    prob = torch.sigmoid(logits)                                       # logits 转概率 0~1
    bce = nn.functional.binary_cross_entropy_with_logits(logits, target).item()  # 二元交叉熵损失
    mae = torch.mean(torch.abs(prob - target)).item()                   # 平均绝对误差
    rmse = torch.sqrt(torch.mean((prob - target) ** 2)).item()          # 均方根误差
    pred_bin = (prob >= THRESHOLD).float()                              # 概率过阈值变 0/1
    tp = float((pred_bin * target).sum().item())                        # 真正例：预测 1 且真值 1
    fp = float((pred_bin * (1 - target)).sum().item())                  # 假正例：预测 1 但真值 0
    fn = float(((1 - pred_bin) * target).sum().item())                  # 假反例：预测 0 但真值 1
    tn = float(((1 - pred_bin) * (1 - target)).sum().item())            # 真反例：预测 0 且真值 0
    acc = (tp + tn) / max(tp + tn + fp + fn, 1.0)                       # 准确率（分母兜底防 0 除）
    pre = tp / max(tp + fp, 1.0)                                        # 精确率
    rec = tp / max(tp + fn, 1.0)                                        # 召回率
    f1 = 2 * pre * rec / max(pre + rec, 1e-9)                           # F1 值
    return {"bce": bce, "rmse": rmse, "mae": mae, "acc": acc, "pre": pre, "rec": rec, "f1": f1}  # 一起返回


def run_epoch(model, loader, criterion, optimizer=None) -> Dict[str, float]:  # 定义函数：跑一轮训练或评估
    """跑一轮：optimizer 不为 None 时训练（含反向传播与参数更新），否则只做评估。"""
    training = optimizer is not None                                    # 判断这次是训练还是评估
    model.train(training)                                               # 训练模式开 BN/Dropout，评估模式关掉
    agg = {k: 0.0 for k in ("bce", "rmse", "mae", "acc", "pre", "rec", "f1")}  # 各指标累加器
    n_batch = 0                                                          # 已处理的 batch 数
    torch.set_grad_enabled(training)                                     # 评估时关掉梯度，省显存提速
    for x, y in loader:                                                  # 逐批取数据
        x, y = x.to(DEVICE), y.to(DEVICE)                                # 数据搬到 GPU / CPU
        if training:                                                     # 训练时才需要清梯度
            optimizer.zero_grad(set_to_none=True)                        # 清空上一步的梯度（更省内存）
        logits = model(x)                                                # 前向传播
        loss = criterion(logits, y)                                      # 计算 BCE 损失
        if training:                                                     # 训练时才反向传播
            loss.backward()                                              # 反向传播求梯度
            optimizer.step()                                             # 按梯度更新参数
        metrics = batch_metrics(logits.detach(), y)                      # 算这一批的各项指标（先 detach 断图）
        metrics["bce"] = loss.item()                                     # 用官方 loss 覆盖手算的 BCE，保持口径一致
        for k in agg:                                                    # 逐项累加
            agg[k] += metrics[k]                                         # 累加
        n_batch += 1                                                     # batch 计数加一
    torch.set_grad_enabled(True)                                         # 恢复全局梯度开关，避免影响后续
    return {k: v / max(n_batch, 1) for k, v in agg.items()}              # 求平均并返回


# ==============================================================================
# 九、绘图
# ==============================================================================
def plot_curves(history: List[Dict[str, float]], out_path: str) -> None:  # 定义函数：绘制三栏训练曲线
    """一张图三栏：训练/验证的 BCE、RMSE、MAE 随 epoch 的变化。"""
    epochs = [h["epoch"] for h in history]                          # 横轴：轮次
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))               # 一横排三栏，宽 15 高 4.2
    axes[0].plot(epochs, [h["train_bce"] for h in history], label="Train BCE", marker="o", ms=3)  # 训练集 BCE
    axes[0].plot(epochs, [h["val_bce"] for h in history], label="Val BCE", marker="s", ms=3)      # 验证集 BCE
    axes[0].set_title("BCE Loss")                                   # 标题
    axes[0].set_xlabel("Epoch")                                     # 横轴标签
    axes[0].set_ylabel("Loss")                                      # 纵轴标签
    axes[1].plot(epochs, [h["train_rmse"] for h in history], label="Train RMSE", marker="o", ms=3)  # 训练集 RMSE
    axes[1].plot(epochs, [h["val_rmse"] for h in history], label="Val RMSE", marker="s", ms=3)      # 验证集 RMSE
    axes[1].set_title("RMSE")                                       # 标题
    axes[1].set_xlabel("Epoch")                                     # 横轴标签
    axes[1].set_ylabel("RMSE")                                      # 纵轴标签
    axes[2].plot(epochs, [h["train_mae"] for h in history], label="Train MAE", marker="o", ms=3)    # 训练集 MAE
    axes[2].plot(epochs, [h["val_mae"] for h in history], label="Val MAE", marker="s", ms=3)        # 验证集 MAE
    axes[2].set_title("MAE")                                        # 标题
    axes[2].set_xlabel("Epoch")                                     # 横轴标签
    axes[2].set_ylabel("MAE")                                       # 纵轴标签
    for ax in axes:                                                 # 三栏统一加网格和图例
        ax.grid(alpha=0.3)                                          # 淡网格，方便读数
        ax.legend()                                                 # 显示图例
    fig.tight_layout()                                              # 自动收紧边距
    fig.savefig(out_path, dpi=150)                                  # 存图，150 dpi 够打印
    if not KEEP_OPEN:                                               # 不保留窗口的模式下
        plt.close(fig)                                              # 关掉 figure，避免内存堆积
    print(f"[输出] 训练曲线已保存：{out_path}")                       # 打印保存路径


def plot_prediction(model, dataset, out_path: str, index: int = None) -> None:  # 定义函数：绘制真值 / 概率 / 二值化三张对照图
    """取一个验证样本，画「真实标签 / 预测概率 / 二值化结果」三张 87×6 对照图，
    默认挑正样本（音符）最多的那个样本，方便看模型有没有抓准音符位置。"""
    model.eval()                                                    # 切评估模式
    if index is None:                                               # 没指定样本就自动挑
        counts = dataset.y.sum(dim=1).cpu().numpy()                 # 每个样本的标签总和（发声格子数）
        index = int(counts.argmax())                                # 挑发声最多的那个样本
    x, y = dataset[index]                                           # 取出该样本的特征和真值
    with torch.no_grad():                                           # 只推理，不建计算图
        logits = model(x.unsqueeze(0).to(DEVICE))                   # 补 batch 维后前向
        prob = torch.sigmoid(logits).cpu().numpy()[0].reshape(OUT_HEIGHT, OUT_WIDTH)  # 概率图 87×6
        truth = y.numpy().reshape(OUT_HEIGHT, OUT_WIDTH)            # 真值图 87×6
    midi_ticks = np.arange(0, OUT_HEIGHT + 1, 24)                   # 每 24 个半音（两个八度）打一个刻度
    midi_labels = [str(PITCH_LOW + i) for i in midi_ticks]          # 刻度位置对应的真实 MIDI 音高号
    fig, axes = plt.subplots(1, 3, figsize=(14, 6.5))               # 三栏对照图
    grids = [                                                       # 三个子图的数据与样式
        (truth, "Greys", "Ground truth (MIDI label)"),              # 第一栏：真值
        (prob, "magma", "Prediction probability (Sigmoid)"),        # 第二栏：预测概率
        ((prob >= THRESHOLD).astype(float), "Greys", f"Prediction binarized (thr={THRESHOLD})"),  # 第三栏：二值化
    ]  # 三个子图的配置列表到此结束
    for ax, (mat, cmap, title) in zip(axes, grids):                 # 逐栏绘制
        pc = ax.pcolormesh(np.arange(OUT_WIDTH + 1), np.arange(OUT_HEIGHT + 1), mat,  # 这行与下一行拼成一次调用，画带格线的 87×6 热力图
                           cmap=cmap, vmin=0, vmax=1, edgecolors="#888888", linewidth=0.4)  # 画格子热力图，描出格线
        ax.set_title(title)                                         # 子图标题
        ax.set_xlabel("Time slice (6 cells inside 0.5 s)")          # 横轴：0.5 s 里的 6 个时间片
        ax.set_ylabel("MIDI pitch")                                 # 纵轴：音高
        ax.set_yticks(midi_ticks)                                   # 纵轴刻度位置
        ax.set_yticklabels(midi_labels)                             # 纵轴刻度写成 MIDI 号
        ax.invert_yaxis()                                           # 翻转纵轴，高音在上，符合乐谱习惯
        fig.colorbar(pc, ax=ax, fraction=0.046, pad=0.04)           # 每栏配一个色条
    fig.suptitle(f"Validation sample #{index}: ground truth vs prediction", fontsize=11)  # 总标题带样本号
    fig.tight_layout()                                              # 收紧边距
    fig.savefig(out_path, dpi=150)                                  # 存图
    if not KEEP_OPEN:                                               # 不保留窗口时
        plt.close(fig)                                              # 关闭 figure
    print(f"[输出] 预测对照图已保存：{out_path}")                      # 打印保存路径


# ==============================================================================
# 十、主流程
# ==============================================================================
def main() -> None:  # 定义函数：整个实验的主流程
    parser = argparse.ArgumentParser(description="实验六：音频转 MIDI（11 层卷积网络）")  # 建参数解析器
    parser.add_argument("--no-show", action="store_true", help="不弹出图片窗口，只保存文件")  # 只看文件不弹窗
    parser.add_argument("--epochs", type=int, default=EPOCHS, help="训练轮数（默认 30）")      # 训练轮数
    parser.add_argument("--patience", type=int, default=EARLY_STOP_PATIENCE,  # 这行与下一行拼成一条语句，添加早停耐心参数
                        help="早停耐心轮数，0 表示关闭早停、跑满全部轮次（默认 10）")          # 早停耐心
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE, help="批大小（默认 8）")  # 批大小
    args = parser.parse_args()                                      # 解析命令行
    global DEVICE                                                   # 设备要在全局用，先声明
    set_seed(SEED)                                                  # 固定所有随机源
    DEVICE = get_device()                                           # 选 GPU 或 CPU
    print("=" * 78)                                                 # 分隔线
    print("实验六 音频转 MIDI（音符序列）—— 11 层卷积网络")            # 标题
    print("=" * 78)                                                 # 分隔线
    print(f"[环境] 设备 ={DEVICE} torch={torch.__version__} "  # 这行与下一行拼成一条语句，打印设备与库版本
          f"numpy={np.__version__} librosa={librosa.__version__}")   # 打印版本信息，方便排错
    print(f"[超参] SR={SR} 预加重 ={PRE_EMPH} 帧移 ={HOP_MS:.1f} ms "  # 这三行拼成一条语句，打印采样与维度超参
          f" 帧长参考 ={WIN_LEN_MS} ms 输入 ={IN_HEIGHT} x {IN_WIDTH} 输出 ={OUT_HEIGHT} x {OUT_WIDTH}"  # 续行：帧长参考与输入输出维度
          f" 平坦 ={OUT_DIM}")                                       # 打印核心超参
    print(f"[超参] Epochs={args.epochs} Batch={args.batch_size} LR={LR} "  # 这三行拼成一条语句，打印训练相关超参
          f" 调度 = ReduceLROnPlateau (factor={SCHED_FACTOR}, patience={SCHED_PATIENCE}) "  # 续行：学习率调度配置
          f" 早停 ={' 关闭 (跑满)' if args.patience == 0 else f'patience={args.patience}'} "  # 续行：早停配置与随机种子
          f" 种子 ={SEED}")                                          # 打印训练相关超参
    print(f"[窗口] 音频窗 {AUDIO_WIN_SEC:.2f} s（{IN_FRAMES} 帧 x 10ms），"  # 这行与下一行拼成一条语句，打印音频窗与标签段的几何关系
          f" 标签段 {SEG_SEC} s -> {OUT_SLICES} 个时间片，相对标签段前移 {WIN_LEAD_SEC:.3f} s")  # 打印窗与标签的几何关系

    # ---------- 1. 数据准备：有真实配对走真实模式，否则走合成模式 ----------
    print("-" * 78)                                                 # 分隔线
    cache_path = os.path.join(                                      # 合成数据的缓存路径
        OUT_DIR, f"synth_dataset_{N_SYNTH_SONGS}songs_{SYNTH_SECONDS:g}s.npz")  # 文件名带上歌曲数与时长
    pairs = find_real_pairs()                                       # 先找真实配对
    if pairs:                                                       # 找到就用真实数据
        X, Y, G = build_real_dataset(pairs)                         # 构建真实数据集
        data_desc = f" 真实数据 {len(pairs)} 首 "                    # 记录数据来源描述
    else:                                                           # 没找到走合成模式
        X, Y, G = build_synthetic_dataset(cache_path)               # 构建（或读缓存）合成数据集
        data_desc = f" 内置合成数据 {N_SYNTH_SONGS} 首（{SYNTH_SECONDS} s / 首）"  # 记录数据来源描述
    if X.shape[0] < 4:                                              # 样本太少没法划分
        raise RuntimeError(" 有效样本不足 4 个，无法划分训练 / 验证集，请检查数据。")  # 直接报错退出
    print(f"[数据] 总样本 {X.shape[0]}，正样本比例 {Y.mean():.3f}（标签稀疏程度）")  # 打印样本量与标签稀疏度

    # ---------- 2. 划分数据集：按歌曲分组划分，避免同一首的相邻切片同时出现在训练和验证 ----------
    songs = np.unique(G)                                            # 所有歌曲编号
    rng = np.random.RandomState(SEED)                               # 用固定种子建划分用的随机源
    rng.shuffle(songs)                                              # 打乱歌曲顺序
    n_val_song = max(1, int(round(len(songs) * VAL_RATIO)))          # 验证集分几首（至少 1 首）
    val_songs = set(songs[:n_val_song].tolist())                     # 验证集歌曲集合
    train_songs = set(songs[n_val_song:].tolist())                   # 训练集歌曲集合
    train_idx = np.array([i for i, g in enumerate(G) if g in train_songs])  # 训练样本下标
    val_idx = np.array([i for i, g in enumerate(G) if g in val_songs])      # 验证样本下标
    print(f"[划分] 训练 {len(train_idx)} 段（{len(train_songs)} 首）/ "  # 这行与下一行拼成一条语句，打印训练/验证划分结果
          f" 验证 {len(val_idx)} 段（{len(val_songs)} 首），按曲分组划分 ")  # 打印划分结果
    train_ds = CQTMidiDataset(X[train_idx], Y[train_idx])            # 训练集
    val_ds = CQTMidiDataset(X[val_idx], Y[val_idx])                  # 验证集
    g = torch.Generator()                                           # 单独的随机数生成器，控制 shuffle
    g.manual_seed(SEED)                                             # 固定 shuffle 的随机序列
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True,  # 这行与下一行拼成一次调用，构造打乱的训练批加载器
                              num_workers=0, generator=g, drop_last=False)  # 训练批加载器，打乱、单进程加载
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False,  # 这行与下一行拼成一次调用，构造不打乱的验证批加载器
                            num_workers=0)                          # 验证批加载器，不打乱

    # ---------- 3. 模型 / 损失 / 优化器 / 学习率策略 ----------
    model = Audio2MidiCNN().to(DEVICE)                              # 建网络并搬到设备
    n_param = sum(p.numel() for p in model.parameters())             # 统计可训练参数总数
    print(f"[模型] 11 层卷积 + 自适应池化 + 全连接，参数量 {n_param:,}")  # 打印参数量
    criterion = nn.BCEWithLogitsLoss()                              # 多标签损失，内部自带 sigmoid
    optimizer = optim.Adam(model.parameters(), lr=LR)                # Adam 优化器
    scheduler = optim.lr_scheduler.ReduceLROnPlateau(                # 验证损失不降就降学习率
        optimizer, mode="min", factor=SCHED_FACTOR, patience=SCHED_PATIENCE)  # 调度器参数：监控验证 BCE 的最小值

    # ---------- 4. 训练与评估：每轮跑训练 + 验证，按验证 BCE 保存最佳模型 ----------
    print("-" * 78)                                                 # 分隔线
    history: List[Dict[str, float]] = []                             # 逐轮记录
    best_val_bce = float("inf")                                     # 历史最佳验证 BCE，初始无穷大
    best_epoch = 0                                                  # 最佳轮次
    no_improve = 0                                                  # 连续无改善计数（给早停用）
    best_path = os.path.join(OUT_DIR, "best_audio2midi.pth")         # 最佳权重保存路径
    t_start = time.time()                                           # 训练计时开始
    for epoch in range(1, args.epochs + 1):                         # 从第 1 轮跑到设定轮数
        tr = run_epoch(model, train_loader, criterion, optimizer)    # 跑一轮训练
        va = run_epoch(model, val_loader, criterion, optimizer=None)  # 跑一轮验证
        scheduler.step(va["bce"])                                    # 用验证 BCE 驱动学习率调度
        cur_lr = optimizer.param_groups[0]["lr"]                     # 读当前学习率（可能刚被衰减）
        if va["bce"] < best_val_bce - EARLY_STOP_MIN_DELTA:          # 验证 BCE 有实质下降
            best_val_bce = va["bce"]                                 # 更新最佳值
            best_epoch = epoch                                       # 更新最佳轮次
            no_improve = 0                                           # 无改善计数清零
            torch.save(model.state_dict(), best_path)                 # 落盘当前最佳权重
            flag = " 保存最佳模型"                                     # 标记这次存了
        else:                                                        # 没有实质改善
            no_improve += 1                                          # 无改善计数加一
            flag = ""                                                # 不加标记
        rec = {                                                      # 这一轮的所有指标
            "epoch": epoch, "lr": cur_lr,                            # 轮次与学习率
            "train_bce": tr["bce"], "train_rmse": tr["rmse"], "train_mae": tr["mae"],  # 训练集三项误差
            "train_acc": tr["acc"], "train_f1": tr["f1"],            # 训练集分类指标
            "val_bce": va["bce"], "val_rmse": va["rmse"], "val_mae": va["mae"],        # 验证集三项误差
            "val_acc": va["acc"], "val_pre": va["pre"], "val_rec": va["rec"], "val_f1": va["f1"],  # 验证集分类指标
        }  # 本轮记录字典到此结束
        history.append(rec)                                          # 记进历史
        print(f"Epoch [{epoch:02d}/{args.epochs}] LR={cur_lr:.7f} |"  # 这三行拼成一条语句，打印本轮训练与验证日志
              f"Train BCE={tr['bce']:.4f} RMSE={tr['rmse']:.4f} MAE={tr['mae']:.4f} F1={tr['f1']:.3f} |"  # 续行：训练集四项指标
              f"Val BCE={va['bce']:.4f} RMSE={va['rmse']:.4f} MAE={va['mae']:.4f} F1={va['f1']:.3f}{flag}")  # 打印本轮日志
        if args.patience > 0 and no_improve >= args.patience:        # 连续多轮无改善且没关早停
            print(f"[早停] 验证 BCE 连续 {args.patience} 轮无改善，在第 {epoch} 轮提前结束训练")  # 提示早停
            break                                                    # 跳出训练循环
    train_time = time.time() - t_start                               # 训练总耗时
    print(f"[训练] 完成，用时 {train_time:.1f} s，最佳轮次 Epoch {best_epoch}（共执行 {len(history)} 轮）")  # 打印训练总结

    # ---------- 5. 载入最佳模型做最终评估 ----------
    model.load_state_dict(torch.load(best_path, map_location=DEVICE))  # 读回最佳权重
    final = run_epoch(model, val_loader, criterion, optimizer=None)    # 在验证集上重算一遍指标
    print("-" * 78)                                                 # 分隔线
    print("[评估] 载入最佳模型，验证集最终指标：")                      # 提示
    print(f"BCE={final['bce']:.4f} RMSE={final['rmse']:.4f} MAE={final['mae']:.4f}")  # 打印误差类指标
    print(f"ACC={final['acc']:.4f} Precision={final['pre']:.4f}"  # 这行与下一行拼成一条语句，打印验证集分类指标
          f"Recall={final['rec']:.4f} F1={final['f1']:.4f}")         # 打印分类类指标

    # ---------- 6. 保存日志、超参、图表与结果摘要 ----------
    log_path = os.path.join(OUT_DIR, "training_log.csv")             # 逐轮日志路径
    with open(log_path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig 让 Excel 直接看中文不乱码
        writer = csv.DictWriter(f, fieldnames=list(history[0].keys()))  # 用第一轮的键做表头
        writer.writeheader()                                        # 写表头
        writer.writerows(history)                                   # 写全部行
    print(f"[输出] 逐轮训练日志：{log_path}")                          # 打印路径
    hyper = {                                                        # 汇总所有超参与结果
        "实验": "实验六 音频转 MIDI（音符序列）",                       # 实验名
        "数据来源": data_desc,                                          # 真实还是合成
        "随机种子": SEED,                                              # 随机种子
        "采样率": SR,                                                  # 采样率
        "预加重系数": PRE_EMPH,                                        # 预加重系数
        "帧移采样点": HOP_LENGTH,                                      # 帧移采样点
        "帧移毫秒": HOP_MS,                                            # 帧移毫秒
        "帧长参考毫秒": WIN_LEN_MS,                                     # 帧长参考
        "音频窗秒": AUDIO_WIN_SEC,                                     # 音频窗长度
        "标签段秒": SEG_SEC,                                           # 标签段长度
        "输入尺寸": [IN_HEIGHT, IN_WIDTH],                              # 输入维度
        "输出尺寸": [OUT_HEIGHT, OUT_WIDTH],                            # 输出维度
        "全连接节点": OUT_DIM,                                          # 展平后的节点数
        "音高范围": [PITCH_LOW, PITCH_LOW + N_PITCH - 1],               # MIDI 音高范围
        "批大小": args.batch_size,                                     # 批大小
        "训练轮数": args.epochs,                                       # 设定轮数
        "初始学习率": LR,                                              # 初始学习率
        "早停耐心": "关闭 (跑满)" if args.patience == 0 else args.patience,  # 早停设置
        "学习率策略": f"ReduceLROnPlateau (factor={SCHED_FACTOR}, patience={SCHED_PATIENCE})",  # 调度策略
        "优化器": "Adam",                                              # 优化器
        "损失函数": "BCEWithLogitsLoss",                               # 损失函数
        "判定阈值": THRESHOLD,                                         # 二值化阈值
        "验证集比例": VAL_RATIO,                                        # 验证集占比
        "卷积结构": [list(c) for c in CONV_CFG],                        # 11 层卷积配置
        "参数量": n_param,                                             # 参数量
        "最佳轮次": best_epoch,                                        # 最佳轮次
        "实际执行轮数": len(history),                                   # 实际跑了几轮
        "训练用时秒": round(train_time, 2),                             # 训练耗时
        "最终验证指标": {k: round(v, 5) for k, v in final.items()},      # 最终指标
    }  # 超参与结果字典到此结束
    with open(os.path.join(OUT_DIR, "hyperparams.json"), "w", encoding="utf-8") as f:  # 写超参文件
        json.dump(hyper, f, ensure_ascii=False, indent=2)            # 保留中文、缩进 2 便于阅读
    print(f"[输出] 超参与结果记录：{os.path.join(OUT_DIR, 'hyperparams.json')}")  # 打印路径
    curve_path = os.path.join(OUT_DIR, "training_curves.png")         # 曲线图路径
    plot_curves(history, curve_path)                                 # 画训练曲线
    pred_path = os.path.join(OUT_DIR, "prediction_sample.png")        # 预测对照图路径
    plot_prediction(model, val_ds, pred_path)                        # 画预测对照图
    summary_path = os.path.join(OUT_DIR, "experiment_summary.txt")    # 结果摘要路径
    with open(summary_path, "w", encoding="utf-8") as f:             # 写摘要
        f.write(" 实验六 音频转 MIDI（音符序列）—— 结果摘要 \n")         # 标题
        f.write("=" * 60 + "\n")                                     # 分隔线
        f.write(f" 数据来源：{data_desc}\n")                            # 数据来源
        f.write(f" 样本总数：{X.shape[0]}，训练 {len(train_idx)} / 验证 {len(val_idx)}（按曲划分）\n")  # 样本量
        f.write(f" 输入维度：1x {IN_HEIGHT} x {IN_WIDTH}（音高 x 时间）\n")  # 输入维度
        f.write(f" 输出维度：{OUT_HEIGHT} x {OUT_WIDTH} = {OUT_DIM}（音高 x 6 个时间片）\n")  # 输出维度
        f.write(f" 模型参数量：{n_param:,}\n")                          # 参数量
        f.write(f" 最佳轮次：{best_epoch} / {args.epochs}，"  # 拼上后两行，写入训练过程摘要
                f" 实际执行 {len(history)} 轮 "  # 续行：实际执行轮数
                f"（早停 ={' 关闭，跑满全部轮次 ' if args.patience == 0 else f'patience={args.patience}'}），"  # 续行：早停设置与训练耗时
                f" 训练用时 {train_time:.1f} s\n")                     # 训练过程摘要
        f.write(f" 最终验证 BCE={final['bce']:.4f} RMSE={final['rmse']:.4f} "  # 拼上下一行，写入最终验证指标
                f"MAE={final['mae']:.4f} ACC={final['acc']:.4f} F1={final['f1']:.4f}\n")  # 最终指标
        f.write(f" 首轮验证 BCE={history[0]['val_bce']:.4f} -> 末轮 {history[-1]['val_bce']:.4f}\n")  # 收益对比
    print(f"[输出] 结果摘要：{summary_path}")                          # 打印路径
    print("=" * 78)                                                  # 分隔线
    print(" 实验完成。产物目录：", OUT_DIR)                            # 收尾提示

    # ---------- 7. 展示图片：Qt 可用就弹窗，否则调系统看图器 ----------
    if not args.no_show:                                             # 用户没要求"别弹窗"
        if KEEP_OPEN:                                                # Qt 可用
            print("[显示] 正在弹出结果图窗口，关闭全部窗口后脚本结束……")   # 提示
            plt.show()                                               # 一次性弹出所有 figure
        else:                                                        # Qt 不可用
            for p in (curve_path, pred_path):                        # 逐个打开图片
                try:                                                 # 打开可能失败（没默认看图软件）
                    os.startfile(p)                                  # Windows 上等同双击文件
                except Exception as exc:                             # 打开失败
                    print(f"（自动打开图片失败：{exc}，可手动打开 {p}）")  # 提示手动打开


if __name__ == "__main__":                                           # 只有直接运行脚本时才执行下面几行
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))           # 脚本所在目录，用于定位数据与输出
    OUT_DIR = os.path.join(SCRIPT_DIR, "exp6_output")                 # 产物输出目录
    os.makedirs(OUT_DIR, exist_ok=True)                              # 目录不存在就创建
    DEVICE = torch.device("cpu")                                     # 先给个默认设备，main() 里会覆盖成真实设备
    main()                                                           # 启动主流程

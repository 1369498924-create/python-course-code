# -*- coding: utf-8 -*-
"""
IMDB 影评情感分析（LSTM / GRU）—— 纯 PyTorch 实现，离线可跑
================================================================
为什么换数据源：
    原代码从 http://ai.stanford.edu/ 下载 aclImdb_v1.tar.gz，该地址在国内已无法连通
    （WinError 10060 / ConnectTimeout）。本脚本改用已下载到本地的
    Keras 官方数据包 imdb.npz + imdb_word_index.json，运行时完全不联网。

数据位置（已存在，不要再删）：
    C:\\Users\\方越\\PycharmProjects3\\data\\imdb\\imdb.npz
    C:\\Users\\方越\\PycharmProjects3\\data\\imdb\\imdb_word_index.json

依赖（你的 .venv 里已全部具备）：
    torch  numpy  matplotlib  torchinfo  tqdm
"""

import os
import re
import json
import random

import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader

import matplotlib
matplotlib.use("Agg")   # 只保存图片、不弹窗：避免在没有图形界面的环境里保存图片时崩溃
import matplotlib.pyplot as plt
from torchinfo import summary
from tqdm import tqdm

# ==================================================================
# 0. 全局配置
# ==================================================================
DATA_DIR = r"C:\Users\方越\PycharmProjects3\data\imdb"
NPZ_PATH = os.path.join(DATA_DIR, "imdb.npz")
WORD_INDEX_PATH = os.path.join(DATA_DIR, "imdb_word_index.json")
OUT_DIR = r"C:\Users\方越\PycharmProjects3\outputs"

# 超参数（可自行调整）
NUM_WORDS = 10000      # 词表只保留最高频的 10000 个词，其余映射为 <unk>
MAX_LEN = 200          # 每条评论截断/补齐到 200 个词
BATCH_SIZE = 64
EMBED_DIM = 64
HIDDEN_DIM = 64
NUM_LAYERS = 1
DROPOUT = 0.3
LR = 1e-3
EPOCHS = 5
CELL_TYPE = "lstm"     # "lstm" 或 "gru"，改这一个字就能切换模型
SEED = 42

# 特殊符号编号约定（重映射后的统一编号）
PAD_IDX = 0            # 补位
UNK_IDX = 1            # 未登录词
VOCAB_SIZE = NUM_WORDS + 2   # 0:pad, 1:unk, 2..NUM_WORDS+1:高频词

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")


# ==================================================================
# 1. 数据集加载与预处理
# ==================================================================
def load_raw_data():
    """读取本地 imdb.npz。

    返回的每一条评论已经是「词索引序列」（整数列表），索引值就是
    imdb_word_index.json 里的 value，1 表示最高频词 the，数字越大越罕见。
    """
    if not os.path.exists(NPZ_PATH):
        raise FileNotFoundError(
            f"找不到数据文件：{NPZ_PATH}\n"
            f"请确认 data/imdb 目录完整，或重新从 "
            f"https://storage.googleapis.com/tensorflow/tf-keras-datasets/imdb.npz 下载。"
        )
    data = np.load(NPZ_PATH, allow_pickle=True)
    x_train, y_train = data["x_train"], data["y_train"]
    x_test, y_test = data["x_test"], data["y_test"]
    return x_train, y_train, x_test, y_test


def load_word_index():
    """读取 word -> 原始编号 的映射，用于把文本还原、以及预测时编码新句子。"""
    with open(WORD_INDEX_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def encode_sequence(raw_seq, num_words=NUM_WORDS, max_len=MAX_LEN):
    """把原始编号序列重映射成统一编号，并做截断 + 补 0。

    重映射规则：
        原始编号 t <= num_words  ->  新编号 t + 1 （占用 2 ~ num_words+1）
        原始编号 t >  num_words  ->  UNK_IDX(1)
        长度不足 max_len 的部分  ->  PAD_IDX(0)
    """
    ids = [int(t) + 1 if int(t) <= num_words else UNK_IDX for t in raw_seq[:max_len]]
    if len(ids) < max_len:
        ids += [PAD_IDX] * (max_len - len(ids))
    return ids


def decode_sequence(raw_seq, word_index):
    """把原始编号序列还原成英文文本，用于人工检查预处理是否正确。"""
    id2word = {v: k for k, v in word_index.items()}
    return " ".join(id2word.get(int(t), "<unk>") for t in raw_seq)


class IMDBDataset(Dataset):
    """把「原始编号序列 + 0/1 标签」包装成 PyTorch 数据集。"""

    def __init__(self, raw_seqs, labels, num_words=NUM_WORDS, max_len=MAX_LEN):
        self.raw_seqs = raw_seqs
        self.labels = labels
        self.num_words = num_words
        self.max_len = max_len

    def __len__(self):
        return len(self.raw_seqs)

    def __getitem__(self, idx):
        ids = encode_sequence(self.raw_seqs[idx], self.num_words, self.max_len)
        return (torch.tensor(ids, dtype=torch.long),
                torch.tensor(float(self.labels[idx]), dtype=torch.float32))


def show_preprocess_demo(raw_seqs, labels, word_index):
    """打印一条样本的预处理全过程，便于写实验报告 / 检查数据。"""
    i = 0
    print("\n========== 数据加载与预处理检查 ==========")
    print(f"训练集条数：{len(raw_seqs)}")
    print(f"第 {i} 条样本的真实标签：{'正面 (1)' if labels[i] == 1 else '负面 (0)'}")
    print(f"第 {i} 条样本原始词数：{len(raw_seqs[i])}")
    print(f"第 {i} 条样本原始编号前 20 个：{list(raw_seqs[i][:20])}")
    text = decode_sequence(raw_seqs[i], word_index)
    print(f"第 {i} 条样本还原成英文（截前 60 词）：\n  {text[:300]}...")
    ids = encode_sequence(raw_seqs[i])
    unk_cnt = sum(1 for v in ids if v == UNK_IDX)
    pad_cnt = sum(1 for v in ids if v == PAD_IDX)
    print(f"重映射 + 截断/补齐后长度：{len(ids)}")
    print(f"  其中 <unk> 个数：{unk_cnt}，<pad> 补位个数：{pad_cnt}")
    print(f"  重映射后编号前 20 个：{ids[:20]}")
    print(f"词表规模：{VOCAB_SIZE}（1 个 <pad> + 1 个 <unk> + {NUM_WORDS} 个高频词）")


# ==================================================================
# 2. LSTM / GRU 模型
# ==================================================================
class SentimentRNN(nn.Module):
    """情感二分类模型：Embedding -> Dropout -> LSTM/GRU -> Dropout -> Linear。

    输入：[B, L] 的词编号
    输出：[B, 1] 的 logit（未过 sigmoid）
    """

    def __init__(self, vocab_size, embed_dim, hidden_dim, num_layers,
                 dropout, cell_type="lstm", pad_idx=PAD_IDX):
        super().__init__()
        # 词嵌入层；padding_idx 让补位符的向量固定为 0 且不参与梯度更新
        self.embedding = nn.Embedding(vocab_size, embed_dim, padding_idx=pad_idx)
        self.dropout1 = nn.Dropout(dropout)

        if cell_type.lower() == "gru":
            self.rnn = nn.GRU(embed_dim, hidden_dim, num_layers=num_layers,
                              batch_first=True, dropout=dropout if num_layers > 1 else 0.0)
        else:
            self.rnn = nn.LSTM(embed_dim, hidden_dim, num_layers=num_layers,
                               batch_first=True, dropout=dropout if num_layers > 1 else 0.0)

        self.dropout2 = nn.Dropout(dropout)
        self.fc = nn.Linear(hidden_dim, 1)

    def forward(self, x):
        # x: [B, L]
        mask = (x != PAD_IDX)                     # [B, L] 真实词位置为 True
        lengths = mask.sum(dim=1).clamp(min=1)     # 每条评论真实长度

        emb = self.dropout1(self.embedding(x))     # [B, L, E]
        out, _ = self.rnn(emb)                     # [B, L, H]

        # ! 关键：不能用 out[:, -1, :]。
        # 因为 padding 补在句尾，最后一个位置往往是 <pad>，会取到"空"状态的隐向量。
        # 正确做法是取每条评论「最后一个真实词」位置的隐状态。
        idx = (lengths - 1).view(-1, 1, 1).expand(-1, 1, out.size(2))
        last_hidden = out.gather(1, idx).squeeze(1)   # [B, H]

        return self.fc(self.dropout2(last_hidden))    # [B, 1]


# ==================================================================
# 3. 训练与评估
# ==================================================================
def train_one_epoch(model, loader, criterion, optimizer):
    model.train()
    total_loss, correct, total = 0.0, 0, 0
    for texts, labels in tqdm(loader, desc="Train", leave=False):
        texts, labels = texts.to(device), labels.to(device)
        optimizer.zero_grad()
        logits = model(texts).squeeze(1)
        loss = criterion(logits, labels)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=5.0)  # 防梯度爆炸
        optimizer.step()

        total_loss += loss.item() * labels.size(0)
        preds = (torch.sigmoid(logits) >= 0.5).float()
        correct += (preds == labels).sum().item()
        total += labels.size(0)
    return total_loss / total, correct / total


@torch.no_grad()
def evaluate(model, loader, criterion):
    model.eval()
    total_loss, correct, total = 0.0, 0, 0
    for texts, labels in tqdm(loader, desc="Eval", leave=False):
        texts, labels = texts.to(device), labels.to(device)
        logits = model(texts).squeeze(1)
        loss = criterion(logits, labels)

        total_loss += loss.item() * labels.size(0)
        preds = (torch.sigmoid(logits) >= 0.5).float()
        correct += (preds == labels).sum().item()
        total += labels.size(0)
    return total_loss / total, correct / total


def plot_curves(history, save_path):
    """绘制训练 / 验证的损失与准确率曲线。"""
    plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei"]
    plt.rcParams["axes.unicode_minus"] = False

    epochs = range(1, len(history["train_loss"]) + 1)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))

    axes[0].plot(epochs, history["train_loss"], "b-o", label="训练损失")
    axes[0].plot(epochs, history["val_loss"], "r-o", label="验证损失")
    axes[0].set_title("损失曲线 (Loss)")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Loss")
    axes[0].legend()
    axes[0].grid(alpha=0.3)

    axes[1].plot(epochs, history["train_acc"], "b-o", label="训练准确率")
    axes[1].plot(epochs, history["val_acc"], "r-o", label="验证准确率")
    axes[1].set_title("准确率曲线 (Accuracy)")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Accuracy")
    axes[1].legend()
    axes[1].grid(alpha=0.3)

    fig.tight_layout()
    fig.savefig(save_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"损失/准确率曲线已保存：{save_path}")


# ==================================================================
# 4. 单条文本预测 + 预测结果可视化
# ==================================================================
def encode_sentence(sentence, word_index, num_words=NUM_WORDS, max_len=MAX_LEN):
    """把一句英文编码成模型输入。

    必须与训练时保持完全一致的预处理：小写、去标点、按空格切词、
    低频词映射为 <unk>、截断到 max_len、尾部补 0。
    """
    sentence = sentence.lower()
    sentence = re.sub(r"[^a-z0-9']", " ", sentence)   # 只保留字母数字和撇号
    words = sentence.split()

    ids = []
    for w in words[:max_len]:
        orig = word_index.get(w)
        if orig is None or orig > num_words:
            ids.append(UNK_IDX)
        else:
            ids.append(orig + 1)
    if len(ids) < max_len:
        ids += [PAD_IDX] * (max_len - len(ids))
    return ids


@torch.no_grad()
def predict_sentiment(sentence, model, word_index, save_path=None):
    """预测一条评论，打印概率与类别，并保存一张预测结果图。"""
    model.eval()
    ids = encode_sentence(sentence, word_index)
    tensor = torch.tensor(ids, dtype=torch.long).unsqueeze(0).to(device)

    logit = model(tensor).squeeze(1)
    prob_pos = torch.sigmoid(logit).item()
    prob_neg = 1.0 - prob_pos
    label = 1 if prob_pos >= 0.5 else 0
    result = "正面评论 (Positive)" if label == 1 else "负面评论 (Negative)"

    print("\n" + "=" * 60)
    print("评论原文：")
    print(sentence)
    print(f"输入序列长度：{len([v for v in ids if v != PAD_IDX])} 个真实词（补齐到 {MAX_LEN}）")
    print(f"正面概率：{prob_pos:.4f}    负面概率：{prob_neg:.4f}")
    print(f"预测结果：{result}")
    print("=" * 60)

    # --- 预测结果图 ---
    plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei"]
    plt.rcParams["axes.unicode_minus"] = False
    fig, ax = plt.subplots(figsize=(9, 4))
    colors = ["#d9534f", "#2e7d32"]
    bars = ax.barh(["负面 (Negative)", "正面 (Positive)"], [prob_neg, prob_pos],
                   color=[colors[0], colors[1]], height=0.45)
    ax.set_xlim(0, 1)
    ax.set_xlabel("预测概率")
    ax.set_title(f"情感预测结果：{result}   (阈值 0.5)")
    for b, v in zip(bars, [prob_neg, prob_pos]):
        ax.text(min(v + 0.02, 0.85), b.get_y() + b.get_height() / 2,
                f"{v:.4f}", va="center", fontsize=11)
    ax.axvline(0.5, color="gray", linestyle="--", linewidth=1)
    ax.grid(alpha=0.25, axis="x")
    fig.tight_layout()
    if save_path:
        fig.savefig(save_path, dpi=300, bbox_inches="tight")
        print(f"预测结果图已保存：{save_path}")
    plt.close(fig)
    return prob_pos, label, result


# ==================================================================
# 5. 主流程
# ==================================================================
def main(quick=False):
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    random.seed(SEED)
    os.makedirs(OUT_DIR, exist_ok=True)

    print(f"使用设备：{device}")
    print(f"RNN 单元：{CELL_TYPE.upper()}")

    # ---------- (1) 加载 + 预处理 ----------
    x_train_raw, y_train_raw, x_test_raw, y_test_raw = load_raw_data()
    word_index = load_word_index()
    show_preprocess_demo(x_train_raw, y_train_raw, word_index)

    n_all = len(x_train_raw)
    if quick:  # 冒烟测试模式：从全量里随机抽少量数据，几十秒出结果
        all_idx = random.Random(SEED).sample(range(n_all), 4000)
        print("\n[QUICK 模式] 从全量随机抽取 4000 条训练样本 / 1000 条测试样本")
    else:
        all_idx = list(range(n_all))

    # ! 关键：这份数据的标签是「前 12500 条全是正面、后 12500 条全是负面」，
    # 直接按顺序切分会得到纯正类或纯负类的训练集 / 验证集，
    # 模型只要全猜同一类就能拿到 100% 的假准确率。所以必须先随机打乱索引再切分。
    random.Random(SEED).shuffle(all_idx)
    val_size = min(4000, int(len(all_idx) * 0.2))
    val_idx, train_idx = all_idx[:val_size], all_idx[val_size:]

    y_arr = np.asarray(y_train_raw)
    print(f"训练子集正样本比例：{y_arr[train_idx].mean():.4f}   "
          f"验证子集正样本比例：{y_arr[val_idx].mean():.4f}")

    train_ds = torch.utils.data.Subset(IMDBDataset(x_train_raw, y_train_raw), train_idx)
    val_ds = torch.utils.data.Subset(IMDBDataset(x_train_raw, y_train_raw), val_idx)

    if quick:
        test_idx = random.Random(SEED + 1).sample(range(len(x_test_raw)), 1000)
    else:
        test_idx = list(range(len(x_test_raw)))
    test_ds = torch.utils.data.Subset(IMDBDataset(x_test_raw, y_test_raw), test_idx)

    train_loader = DataLoader(train_ds, batch_size=BATCH_SIZE, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=BATCH_SIZE, shuffle=False, num_workers=0)
    test_loader = DataLoader(test_ds, batch_size=BATCH_SIZE, shuffle=False, num_workers=0)
    print(f"训练样本：{len(train_ds)}   验证样本：{len(val_ds)}   测试样本：{len(test_ds)}")

    # ---------- (2) 模型 + 结构/参数量打印 ----------
    model = SentimentRNN(
        vocab_size=VOCAB_SIZE, embed_dim=EMBED_DIM, hidden_dim=HIDDEN_DIM,
        num_layers=NUM_LAYERS, dropout=DROPOUT, cell_type=CELL_TYPE,
    ).to(device)

    print("\n========== 模型结构 ==========")
    print(model)
    print("\n========== 各层输出形状与参数量 ==========")
    summary(model, input_size=(BATCH_SIZE, MAX_LEN), dtypes=[torch.long], device=device)

    total_params = sum(p.numel() for p in model.parameters())
    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"总参数量：{total_params:,}    可训练参数量：{trainable_params:,}")

    # ---------- (3) 训练 ----------
    criterion = nn.BCEWithLogitsLoss()
    optimizer = optim.Adam(model.parameters(), lr=LR)

    history = {"train_loss": [], "train_acc": [], "val_loss": [], "val_acc": []}
    epochs = 1 if quick else EPOCHS
    best_val_acc = 0.0
    best_state = None

    for epoch in range(1, epochs + 1):
        tr_loss, tr_acc = train_one_epoch(model, train_loader, criterion, optimizer)
        val_loss, val_acc = evaluate(model, val_loader, criterion)

        history["train_loss"].append(tr_loss)
        history["train_acc"].append(tr_acc)
        history["val_loss"].append(val_loss)
        history["val_acc"].append(val_acc)

        print(f"Epoch {epoch:2d}/{epochs} | "
              f"Train Loss {tr_loss:.4f}  Train Acc {tr_acc:.4f} | "
              f"Val Loss {val_loss:.4f}  Val Acc {val_acc:.4f}")

        if val_acc > best_val_acc:  # 保存表现最好的一轮权重
            best_val_acc = val_acc
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
        print(f"已恢复验证集最优权重（Val Acc = {best_val_acc:.4f}）")

    # 训练曲线
    plot_curves(history, os.path.join(OUT_DIR, "loss_acc_curve.png"))

    # ---------- (5) 测试集评估 ----------
    test_loss, test_acc = evaluate(model, test_loader, criterion)
    print(f"\n========== 测试集评估 ==========")
    print(f"Test Loss = {test_loss:.4f}    Test Accuracy = {test_acc:.4f}")
    print(f"（测试集共 {len(test_ds)} 条，预测正确 {int(round(test_acc * len(test_ds)))} 条）")

    # ---------- (6) 应用模型预测 ----------
    test_text = (
        "The ultimate story of friendship, of hope, and of life, and overcoming "
        "adversity. I understand why so many class this as the best film of all "
        "time, it isn't mine, but I get it. If you haven't seen it, or haven't "
        "seen it for some time, you need to watch it, it's amazing."
    )
    predict_sentiment(test_text, model, word_index,
                      save_path=os.path.join(OUT_DIR, "prediction_result.png"))

    # 再补两条对照，验证模型不是瞎猜
    predict_sentiment(
        "This movie is a boring, pointless waste of two hours. Terrible acting "
        "and a stupid script, I almost fell asleep.",
        model, word_index,
        save_path=os.path.join(OUT_DIR, "prediction_negative.png"))

    return model, word_index, history


if __name__ == "__main__":
    main()

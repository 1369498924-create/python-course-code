# -*- coding: utf-8 -*-
"""
实验八：使用 PyTorch 实现基于预训练模型（BERT）的文本情感分析（SST-2 二分类）

实验环境：
    Python 3.12 / PyTorch 2.6.0+cu124 / Transformers 5.19.0 / NVIDIA RTX 4060 Laptop (8GB)

数据目录：
    data/train.tsv  训练集，表头 sentence<TAB>label（约 6.7 万条）
    data/dev.tsv    验证集，表头 sentence<TAB>label（872 条）
    data/test.tsv   测试集，无标签，表头 index<TAB>sentence（1821 条）

运行示例：
    python train_sst2_bert.py --do_train --do_eval --data_dir ./data \
        --model_name_or_path ./models/bert-base-uncased \
        --output_dir ./output/bert_sst2 --max_seq_length 128 \
        --per_gpu_train_batch_size 64 --learning_rate 2e-5 --num_train_epochs 3.0
"""

import argparse
import csv
import json
import logging
import os
import random
import time

import numpy as np
import torch
from torch.utils.data import Dataset

from transformers import (
    AutoConfig,
    AutoModelForSequenceClassification,
    AutoTokenizer,
    Trainer,
    TrainingArguments,
    set_seed,
)

logger = logging.getLogger(__name__)

# SST-2 为二分类任务：标签 0=负面(negative)，1=正面(positive)
LABEL_LIST = ["0", "1"]
NUM_LABELS = len(LABEL_LIST)


# --------------------------------------------------------------------------- #
# （二）数据准备：读取 SST-2 TSV 文本
# --------------------------------------------------------------------------- #
def read_tsv(data_dir, split, max_samples=None):
    """读取 train.tsv / dev.tsv，返回 (句子列表, 标签列表)。

    - 用 csv.reader 以制表符为分隔符解析，这是解析 TSV 的标准做法；
    - train.tsv 带表头（sentence\tlabel），dev.tsv 无表头，
      这里用“首行第二列是否为 0/1”来判断是否需要跳过表头；
    - 过滤空行、列数不足、句子为空或标签为空的脏样本，保证后续编码不出错。
    """
    file_path = os.path.join(data_dir, f"{split}.tsv")
    rows = []
    with open(file_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f, delimiter="\t")
        for row in reader:
            if row:                      # 跳过完全空的行
                rows.append(row)

    # 首行第二列不是 0/1 → 说明是表头，整行丢弃
    if rows and len(rows[0]) >= 2 and rows[0][1].strip() not in ("0", "1"):
        rows = rows[1:]

    texts, labels = [], []
    for row in rows:
        if not row or len(row) < 2:
            continue
        text = row[0].strip()
        label = row[1].strip()
        if not text or label == "":
            continue
        texts.append(text)               # 评论文本
        labels.append(int(label))        # 情感标签 0/1

    # 可选：只取前 N 条，便于 CPU 环境或课堂快速验证
    if max_samples is not None and max_samples > 0:
        texts = texts[:max_samples]
        labels = labels[:max_samples]

    logger.info("读取 %s 完成：%d 条样本", split, len(texts))
    return texts, labels


# --------------------------------------------------------------------------- #
# （三）数据集加载：SST2Dataset
# --------------------------------------------------------------------------- #
class SST2Dataset(Dataset):
    """把“句子 + 标签”封装成 PyTorch 数据集。

    核心点：
    1. Tokenizer 一次性批量编码：truncation=True 截断超长句子，
       padding='max_length' 把短句补到固定长度，保证一个 batch 内张量形状一致；
    2. 编码结果包含 input_ids（词索引）与 attention_mask（真实词=1，填充=0）；
    3. __getitem__ 把 Python list 转成 long 张量，并附加 labels 字段，
       这样 Trainer 才能自动计算交叉熵损失。
    """

    def __init__(self, texts, labels, tokenizer, max_seq_length):
        self.texts = texts
        self.labels = labels
        self.tokenizer = tokenizer
        self.max_seq_length = max_seq_length
        # 批量编码：截断到最大长度，并填充到该长度
        self.encodings = tokenizer(
            texts,
            truncation=True,
            max_length=max_seq_length,
            padding="max_length",
        )

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, index):
        # encodings 的每个 value 都是 list[list[int]]，取第 index 条再转成张量
        item = {
            key: torch.tensor(value[index], dtype=torch.long)
            for key, value in self.encodings.items()
        }
        item["labels"] = torch.tensor(self.labels[index], dtype=torch.long)
        return item


# --------------------------------------------------------------------------- #
# （五）评估指标：分类准确率
# --------------------------------------------------------------------------- #
def compute_accuracy(eval_pred):
    """Trainer 回调：eval_pred=(模型 logits, 真实标签)，返回准确率。

    logits 形状为 [batch, 2]，argmax 取概率较大的类别作为预测结果，
    再与真实标签逐条比较，统计一致比例即为 accuracy。
    """
    logits, labels = eval_pred
    preds = np.argmax(logits, axis=-1)
    return {"acc": float((preds == labels).mean())}


# --------------------------------------------------------------------------- #
# 命令行参数（参数名保留教材原版风格）
# --------------------------------------------------------------------------- #
def parse_args():
    parser = argparse.ArgumentParser(
        description="Fine-tune BERT for SST-2 sentiment classification (PyTorch)"
    )
    parser.add_argument("--data_dir", default="./data", type=str,
                        help="数据目录，包含 train.tsv / dev.tsv / test.tsv")
    parser.add_argument("--model_name_or_path", default="./models/bert-base-uncased",
                        type=str, help="预训练模型名称或本地模型路径")
    parser.add_argument("--task_name", default="SST-2", type=str)
    parser.add_argument("--output_dir", default="./output/bert_sst2", type=str,
                        help="模型与评估结果输出目录")

    parser.add_argument("--max_seq_length", default=128, type=int,
                        help="输入序列最大长度，超长截断、不足填充")
    parser.add_argument("--do_train", action="store_true")
    parser.add_argument("--do_eval", action="store_true")
    parser.add_argument("--do_lower_case", action="store_true",
                        help="uncased 模型应开启，把输入统一转小写")
    parser.add_argument("--max_train_samples", default=None, type=int)
    parser.add_argument("--max_eval_samples", default=None, type=int)

    parser.add_argument("--per_gpu_train_batch_size", default=32, type=int)
    parser.add_argument("--per_gpu_eval_batch_size", default=64, type=int)
    parser.add_argument("--learning_rate", default=2e-5, type=float)
    parser.add_argument("--weight_decay", default=0.0, type=float)
    parser.add_argument("--adam_epsilon", default=1e-8, type=float)
    parser.add_argument("--max_grad_norm", default=1.0, type=float,
                        help="梯度裁剪阈值，防止梯度爆炸")
    parser.add_argument("--num_train_epochs", default=3.0, type=float)
    parser.add_argument("--warmup_ratio", default=0.1, type=float,
                        help="线性预热占总训练步数的比例")
    parser.add_argument("--logging_steps", default=50, type=int)
    parser.add_argument("--save_steps", default=1000, type=int)
    parser.add_argument("--seed", default=42, type=int)

    parser.add_argument("--no_cuda", action="store_true")
    parser.add_argument("--fp16", action="store_true")

    return parser.parse_args()


def main():
    args = parse_args()
    logging.basicConfig(
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        level=logging.INFO,
    )

    # 固定随机种子：保证数据打乱顺序、初始化、dropout 都可复现
    set_seed(args.seed)
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)

    # 设备选择：优先 CUDA，其次 CPU
    use_cpu = args.no_cuda or not torch.cuda.is_available()
    device = torch.device("cpu" if use_cpu else "cuda")
    logger.info("使用设备：%s", device)
    if not use_cpu:
        logger.info("GPU 型号：%s", torch.cuda.get_device_name(0))

    os.makedirs(args.output_dir, exist_ok=True)

    # ------------------------------------------------------------------ #
    # （四）模型结构：分词器 + BERT + 二分类序列分类头
    # ------------------------------------------------------------------ #
    # AutoTokenizer：WordPiece 子词切分 + 词表映射，输出 input_ids/attention_mask
    tokenizer = AutoTokenizer.from_pretrained(
        args.model_name_or_path, do_lower_case=args.do_lower_case
    )
    if hasattr(tokenizer, "do_lower_case"):
        tokenizer.do_lower_case = args.do_lower_case

    # AutoConfig：把 num_labels 改成 2，让原来的 MLM 头替换为二分类头
    config = AutoConfig.from_pretrained(
        args.model_name_or_path,
        num_labels=NUM_LABELS,
        finetuning_task=args.task_name,
    )
    # from_pretrained 加载预训练权重：编码器 12 层参数来自预训练，
    # 只有 classifier（768→2 的全连接层）是随机初始化、随训练从零学习
    model = AutoModelForSequenceClassification.from_pretrained(
        args.model_name_or_path, config=config
    )
    logger.info("模型加载完成：分类类别数=%d，参数量=%.1fM",
                NUM_LABELS, sum(p.numel() for p in model.parameters()) / 1e6)

    # ------------------------------------------------------------------ #
    # 构造训练集与验证集
    # ------------------------------------------------------------------ #
    train_dataset = None
    if args.do_train:
        train_texts, train_labels = read_tsv(args.data_dir, "train", args.max_train_samples)
        train_dataset = SST2Dataset(train_texts, train_labels, tokenizer, args.max_seq_length)

    eval_dataset = None
    if args.do_eval:
        eval_texts, eval_labels = read_tsv(args.data_dir, "dev", args.max_eval_samples)
        eval_dataset = SST2Dataset(eval_texts, eval_labels, tokenizer, args.max_seq_length)

    # ------------------------------------------------------------------ #
    # （五）Trainer 训练配置
    # ------------------------------------------------------------------ #
    # 计算总训练步数，用于按比例设置线性预热步数
    # 总步数 = 每轮批数 × 轮数；warmup_steps 取总步数的 10%
    steps_per_epoch = (len(train_dataset) + args.per_gpu_train_batch_size - 1) // args.per_gpu_train_batch_size
    total_steps = max(1, int(steps_per_epoch * args.num_train_epochs))
    warmup_steps = int(total_steps * args.warmup_ratio)
    logger.info("总训练步数=%d，预热步数=%d", total_steps, warmup_steps)

    training_args = TrainingArguments(
        output_dir=args.output_dir,
        per_device_train_batch_size=args.per_gpu_train_batch_size,
        per_device_eval_batch_size=args.per_gpu_eval_batch_size,
        learning_rate=args.learning_rate,
        weight_decay=args.weight_decay,
        adam_epsilon=args.adam_epsilon,
        max_grad_norm=args.max_grad_norm,
        num_train_epochs=args.num_train_epochs,
        warmup_steps=warmup_steps,             # 线性预热，避免前期大梯度破坏预训练权重
        logging_steps=args.logging_steps,
        save_steps=args.save_steps,
        eval_strategy="epoch" if args.do_eval else "no",   # 每轮结束在 dev 上评估
        save_strategy="no",
        seed=args.seed,
        fp16=args.fp16 and not use_cpu,        # 混合精度，显存占用约减半、速度更快
        lr_scheduler_type="linear",            # 学习率线性衰减
        report_to=[],                          # 不接入 tensorboard/wandb
    )

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=train_dataset,
        eval_dataset=eval_dataset,
        compute_metrics=compute_accuracy,
        processing_class=tokenizer,
    )

    # ------------------------------------------------------------------ #
    # （六）模型训练与保存
    # ------------------------------------------------------------------ #
    if args.do_train:
        logger.info("***** 开始训练：样本=%d，轮数=%s，批大小=%d *****",
                    len(train_dataset), args.num_train_epochs,
                    args.per_gpu_train_batch_size)
        t0 = time.time()
        trainer.train()
        logger.info("训练耗时 %.1f 分钟", (time.time() - t0) / 60)

        # 保存微调后的权重与分词器，predict.py 可直接 from_pretrained 重新加载
        trainer.save_model(args.output_dir)
        tokenizer.save_pretrained(args.output_dir)
        logger.info("模型已保存到：%s", args.output_dir)

    # 把 Trainer 的训练日志（每步 loss、每轮 eval_acc 等）落盘，便于画曲线
    log_path = os.path.join(args.output_dir, "trainer_log.json")
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(trainer.state.log_history, f, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------ #
    # （七）验证评估：在 dev.tsv 上计算准确率
    # ------------------------------------------------------------------ #
    if args.do_eval:
        logger.info("***** 开始在 dev 集上评估 *****")
        results = trainer.evaluate()
        logger.info("评估结果：%s", results)

        eval_file = os.path.join(args.output_dir, "eval_results.txt")
        with open(eval_file, "w", encoding="utf-8") as f:
            for key, value in sorted(results.items()):
                f.write(f"{key} = {value}\n")
        logger.info("评估结果已写入：%s", eval_file)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""
实验八训练启动脚本。

作用：用一条命令启动全量微调——训练 3 轮、批大小 64、学习率 2e-5、序列长度 128，
训练结束后自动在 dev.tsv 上评估准确率，并把模型保存到 output/bert_sst2。

运行：python run_train.py
"""

import os
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

command = [
    sys.executable,
    os.path.join(BASE_DIR, "train_sst2_bert.py"),
    "--model_name_or_path", os.path.join(BASE_DIR, "models", "bert-base-uncased"),
    "--task_name", "SST-2",
    "--do_train",
    "--do_eval",
    "--do_lower_case",
    "--data_dir", os.path.join(BASE_DIR, "data"),
    "--max_seq_length", "64",
    "--per_gpu_train_batch_size", "32",
    "--per_gpu_eval_batch_size", "64",
    "--learning_rate", "2e-5",
    "--num_train_epochs", "3.0",
    "--warmup_ratio", "0.1",
    "--logging_steps", "50",
    "--fp16",
    "--output_dir", os.path.join(BASE_DIR, "output", "bert_sst2"),
]

if __name__ == "__main__":
    print("启动训练命令：", " ".join(command))
    subprocess.run(command, check=True)


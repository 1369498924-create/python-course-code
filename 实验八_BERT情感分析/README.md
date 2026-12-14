# 实验八：使用 PyTorch 实现基于预训练模型（BERT）的文本情感分析

## 1. 实验目的

1. 理解基于预训练模型的文本情感分析完整流程：数据读取 → 分词编码 → 模型加载 → 微调训练 → 验证评估 → 情感预测，理解 SST-2 电影评论二分类任务的标签规律。
2. 掌握 HuggingFace Transformers 的 `AutoTokenizer` 分词编码（截断、填充、attention mask）方法，掌握 `torch.utils.data.Dataset` 数据集封装与张量整理。
3. 掌握 BERT 双向 Transformer 编码器与序列分类头原理，掌握交叉熵损失、Adam 优化器与线性预热调度，基于 `Trainer` 完成训练—验证—预测完整流水线。

## 2. 实验环境

| 项目 | 配置 |
| --- | --- |
| 操作系统 | Windows 11 |
| 编程语言 | Python 3.12.7 |
| 深度学习框架 | PyTorch 2.6.0 + cu124 |
| 预训练模型库 | HuggingFace Transformers 5.19.0、Accelerate 1.16.0 |
| 显卡 | NVIDIA GeForce RTX 4060 Laptop GPU（8 GB 显存） |
| 预训练模型 | bert-base-uncased（12 层、768 隐藏维、约 110M 参数） |
| 数据集 | SST-2：训练 67349 条、验证 872 条、测试 1821 条 |

## 3. 目录结构

```
实验八_BERT情感分析/
├── data/                     # SST-2 数据
│   ├── train.tsv             # 训练集（句子 + 标签）
│   ├── dev.tsv               # 验证集（用于评估准确率）
│   └── test.tsv              # 测试集（无标签，待预测）
├── models/bert-base-uncased/ # 预训练权重与词表（离线加载，避免联网）
├── output/
│   ├── bert_sst2/            # 微调后模型、分词器、eval_results.txt、trainer_log.json
│   └── plots/                # 实验报告用图（loss 曲线、准确率柱状图）
├── train_sst2_bert.py        # 主程序：数据读取、编码、模型加载、Trainer 训练与评估
├── run_train.py              # 训练启动脚本（全量 3 轮 / batch 32 / lr 2e-5）
├── predict.py                # 加载微调模型，对 test.tsv 或单条评论预测
└── plot_results.py           # 把训练日志画成曲线图
```

## 4. 运行方式

```bash
# 完整训练 + 验证评估（GPU，3 轮，约 20 分钟）
python run_train.py

# 对 test.tsv 批量预测，输出 data/predictions.tsv
python predict.py --model_dir ./output/bert_sst2 --data_dir ./data

# 单条新评论预测
python predict.py --model_dir ./output/bert_sst2 --input_text "I love this movie, it is wonderful."

# 画训练曲线
python plot_results.py
```

## 5. 关键超参数

| 参数 | 取值 | 说明 |
| --- | --- | --- |
| max_seq_length | 64 | 输入最大长度，超长截断、不足填充 |
| per_device_train_batch_size | 32 | 单批训练样本数 |
| learning_rate | 2e-5 | Adam 初始学习率（微调常用小学习率） |
| num_train_epochs | 3 | 训练轮数 |
| warmup_ratio | 0.1 | 前 10% 步数线性预热 |
| lr_scheduler_type | linear | 学习率线性衰减 |
| max_grad_norm | 1.0 | 梯度裁剪阈值 |
| fp16 | True | 混合精度训练 |


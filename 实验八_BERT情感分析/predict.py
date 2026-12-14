# -*- coding: utf-8 -*-
"""
实验八情感预测脚本。

两种用法：
1. 批量预测 data/test.tsv（无标签），输出 predictions.tsv：
   index, sentence, label, positive_prob
2. 单条新评论预测：
   python predict.py --input_text "I love this movie, it is wonderful."

运行：
    python predict.py --model_dir ./output/bert_sst2 --data_dir ./data
"""

import argparse
import csv
import os

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

LABEL_NAMES = {0: "negative(负面)", 1: "positive(正面)"}


def load_model(model_dir, device):
    """加载微调后的分词器与模型，并切到推理模式（关闭 dropout）。"""
    tokenizer = AutoTokenizer.from_pretrained(model_dir)
    model = AutoModelForSequenceClassification.from_pretrained(model_dir)
    model.to(device)
    model.eval()
    return tokenizer, model


@torch.no_grad()
def predict_texts(texts, tokenizer, model, device, max_seq_length=128):
    """批量推理：返回 (预测标签列表, 正面类别概率列表)。

    - softmax 把两类 logits 转成概率分布，两概率之和为 1；
    - argmax 取概率较大者作为预测类别；
    - 取第 1 列（正面）概率作为置信度输出，越接近 1 越正面。
    """
    enc = tokenizer(
        texts,
        truncation=True,
        max_length=max_seq_length,
        padding=True,                 # 推理时按 batch 内最长序列动态填充即可
        return_tensors="pt",
    )
    enc = {k: v.to(device) for k, v in enc.items()}
    logits = model(**enc).logits
    probs = torch.softmax(logits, dim=-1)
    preds = torch.argmax(probs, dim=-1).cpu().tolist()
    positive_prob = probs[:, 1].cpu().tolist()
    return preds, positive_prob


def main():
    parser = argparse.ArgumentParser(description="SST-2 BERT 情感预测")
    parser.add_argument("--model_dir", default="./output/bert_sst2", type=str,
                        help="微调后保存的模型目录")
    parser.add_argument("--data_dir", default="./data", type=str)
    parser.add_argument("--input_text", default=None, type=str,
                        help="可选：单条待预测文本")
    parser.add_argument("--output_file", default="predictions.tsv", type=str)
    parser.add_argument("--max_seq_length", default=128, type=int)
    parser.add_argument("--no_cuda", action="store_true")
    args = parser.parse_args()

    use_cpu = args.no_cuda or not torch.cuda.is_available()
    device = torch.device("cpu" if use_cpu else "cuda")

    tokenizer, model = load_model(args.model_dir, device)

    # —— 方式一：单条文本预测 —— #
    if args.input_text is not None:
        preds, probs = predict_texts([args.input_text], tokenizer, model,
                                     device, args.max_seq_length)
        print(f"文本：{args.input_text}")
        print(f"预测情感：{LABEL_NAMES[preds[0]]}，正面概率：{probs[0]:.4f}")
        return

    # —— 方式二：批量预测 test.tsv —— #
    test_path = os.path.join(args.data_dir, "test.tsv")
    indexes, sentences = [], []
    with open(test_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f, delimiter="\t")
        next(reader, None)            # 跳过表头 index / sentence
        for row in reader:
            if not row or len(row) < 2:
                continue
            indexes.append(row[0].strip())
            sentences.append(row[1].strip())

    preds, probs = predict_texts(sentences, tokenizer, model, device,
                                 args.max_seq_length)

    out_path = os.path.join(args.data_dir, args.output_file)
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow(["index", "sentence", "label", "positive_prob"])
        for idx, sent, label, prob in zip(indexes, sentences, preds, probs):
            writer.writerow([idx, sent, label, f"{prob:.4f}"])
    print(f"批量预测完成，共 {len(sentences)} 条，结果写入：{out_path}")


if __name__ == "__main__":
    main()

"""Qwen2.5-7B-Instruct 校园食堂问答 QLoRA 微调。

8GB 显存：4bit NF4 + LoRA + gradient checkpointing，单条 512 token。
训练数据来自 模型训练/构建问答数据.py，不访问网络。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import (AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig,
                          Trainer, TrainingArguments)

BASE = Path(r"D:\本地大模型\models\Qwen2.5-7B-Instruct-HF")
DATA = Path(r"D:\本地大模型\models\qa\qa_train.jsonl")
OUT = Path(r"D:\本地大模型\models\qa_lora")
OUT.mkdir(parents=True, exist_ok=True)
MAX_LEN = 512


def load_rows():
    rows = [json.loads(x) for x in DATA.read_text(encoding="utf-8").splitlines() if x.strip()]
    # 小样本先跑通，环境变量 QA_TRAIN_LIMIT 可限制条数
    limit = int(os.getenv("QA_TRAIN_LIMIT", "0"))
    return rows[:limit] if limit else rows


def main():
    tok = AutoTokenizer.from_pretrained(BASE, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    def encode(item):
        msgs = item["messages"]
        prompt_ids = tok.apply_chat_template(msgs[:-1], tokenize=True,
                                             add_generation_prompt=True)
        full_ids = tok.apply_chat_template(msgs, tokenize=True,
                                           add_generation_prompt=False)
        if len(full_ids) > MAX_LEN:
            full_ids = full_ids[:MAX_LEN]
        labels = [-100] * min(len(prompt_ids), len(full_ids)) + full_ids[len(prompt_ids):]
        labels = labels[:len(full_ids)]
        return {"input_ids": full_ids, "labels": labels,
                "attention_mask": [1] * len(full_ids)}

    rows = load_rows()
    ds = Dataset.from_list(rows).map(encode, remove_columns=["messages"])
    print(f"训练样本 {len(ds)}，最大长度 {MAX_LEN}", flush=True)

    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                             bnb_4bit_compute_dtype=torch.bfloat16,
                             bnb_4bit_use_double_quant=True)
    model = AutoModelForCausalLM.from_pretrained(
        BASE, quantization_config=bnb, device_map={"": 0},
        torch_dtype=torch.bfloat16, trust_remote_code=True)
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model.config.use_cache = False
    lora = LoraConfig(
        r=int(os.getenv("QA_LORA_R", "8")), lora_alpha=16, lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"],
        bias="none", task_type="CAUSAL_LM")
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    def collator(batch):
        max_len = max(len(x["input_ids"]) for x in batch)
        input_ids, labels, masks = [], [], []
        for x in batch:
            pad = max_len - len(x["input_ids"])
            input_ids.append(x["input_ids"] + [tok.pad_token_id] * pad)
            labels.append(x["labels"] + [-100] * pad)
            masks.append(x["attention_mask"] + [0] * pad)
        return {"input_ids": torch.tensor(input_ids, dtype=torch.long),
                "labels": torch.tensor(labels, dtype=torch.long),
                "attention_mask": torch.tensor(masks, dtype=torch.long)}

    args = TrainingArguments(
        output_dir=str(OUT), per_device_train_batch_size=1,
        gradient_accumulation_steps=8, num_train_epochs=1,
        learning_rate=float(os.getenv("QA_LR", "1e-4")), bf16=True,
        logging_steps=10, save_steps=200, save_total_limit=2,
        optim="paged_adamw_8bit", gradient_checkpointing=True,
        max_grad_norm=0.3, warmup_ratio=0.03, lr_scheduler_type="cosine",
        report_to="none", remove_unused_columns=False, dataloader_num_workers=0)

    trainer = Trainer(model=model, args=args, train_dataset=ds, data_collator=collator)
    trainer.train()
    model.save_pretrained(str(OUT / "adapter"))
    tok.save_pretrained(str(OUT / "adapter"))
    (OUT / "train_meta.json").write_text(json.dumps({
        "base": str(BASE), "samples": len(ds), "max_len": MAX_LEN,
        "r": lora.r, "alpha": lora.lora_alpha, "lr": args.learning_rate,
        "epochs": args.num_train_epochs,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"LoRA 已保存 {OUT / 'adapter'}")


if __name__ == "__main__":
    main()

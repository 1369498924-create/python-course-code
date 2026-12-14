"""Qwen2.5-7B-Instruct 校园食堂问答 QLoRA 微调（v2 数据）。

和旧脚本的区别：
- 数据换成 构建问答数据 v2 生成的 qa_train_v2.jsonl（同一事实多种说法，不是背模板）
- system prompt 与线上 大模型问答.SYSTEM_PROMPT 保持一致，并带【当前信息】，
  让模型学会从上下文读日期，而不是编一个 2023 年
- 训练完直接跑三条样例，肉眼对比是不是还在复读

8GB 显存：4bit NF4 + LoRA + gradient checkpointing，单条 512 token。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import (AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig,
                          Trainer, TrainingArguments)

BASE = Path(os.getenv("QA_BASE", r"D:\本地大模型\models\Qwen2.5-7B-Instruct-HF"))
DATA = Path(r"D:\本地大模型\models\qa\qa_train_v2.jsonl")
OUT = Path(os.getenv("QA_OUT", r"D:\本地大模型\models\qa_lora_v2"))
OUT.mkdir(parents=True, exist_ok=True)
MAX_LEN = int(os.getenv("QA_MAX_LEN", "512"))
# bf16：全参数上卡，计算快，但要求模型放进 8GB（3B 可以，7B 不行）
# 4bit：7B 才能塞下，但 Windows 上 bnb 反量化走 PyTorch 实现，每步慢几十倍
PRECISION = os.getenv("QA_PRECISION", "4bit")


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load_rows():
    rows = [json.loads(x) for x in DATA.read_text(encoding="utf-8").splitlines() if x.strip()]
    limit = int(os.getenv("QA_TRAIN_LIMIT", "0"))
    return rows[:limit] if limit else rows


def main():
    log(f"显存 {torch.cuda.memory_allocated()/1e9:.2f}GB 已用 / "
        f"{torch.cuda.get_device_properties(0).total_memory/1e9:.2f}GB")
    tok = AutoTokenizer.from_pretrained(BASE, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    def encode(item):
        msgs = item["messages"]
        prompt_ids = tok.apply_chat_template(msgs[:-1], tokenize=True, add_generation_prompt=True)
        full_ids = tok.apply_chat_template(msgs, tokenize=True, add_generation_prompt=False)
        if len(full_ids) > MAX_LEN:
            full_ids = full_ids[:MAX_LEN]
        labels = [-100] * min(len(prompt_ids), len(full_ids)) + full_ids[len(prompt_ids):]
        labels = labels[:len(full_ids)]
        return {"input_ids": full_ids, "labels": labels, "attention_mask": [1] * len(full_ids)}

    rows = load_rows()
    ds = Dataset.from_list(rows).map(encode, remove_columns=["messages"])
    lens = [len(x) for x in ds["input_ids"]]
    log(f"训练样本 {len(ds)}，长度 平均 {sum(lens)//len(lens)} / 最大 {max(lens)}，截断上限 {MAX_LEN}")

    if PRECISION == "bf16":
        log("加载 bf16 基座（全卡，训练快）…")
        model = AutoModelForCausalLM.from_pretrained(
            BASE, device_map={"": 0}, torch_dtype=torch.bfloat16, trust_remote_code=True)
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()
        model.config.use_cache = False
    else:
        bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                 bnb_4bit_compute_dtype=torch.bfloat16,
                                 bnb_4bit_use_double_quant=True)
        log("加载 4bit 基座…")
        model = AutoModelForCausalLM.from_pretrained(
            BASE, quantization_config=bnb, device_map={"": 0},
            torch_dtype=torch.bfloat16, trust_remote_code=True)
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
        model.config.use_cache = False
    lora = LoraConfig(
        r=int(os.getenv("QA_LORA_R", "16")), lora_alpha=32, lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"],
        bias="none", task_type="CAUSAL_LM")
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()
    log(f"加载完成，显存 {torch.cuda.memory_allocated()/1e9:.2f}GB")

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
        output_dir=str(OUT / "checkpoints"), per_device_train_batch_size=1,
        gradient_accumulation_steps=int(os.getenv("QA_GA", "8")),
        num_train_epochs=float(os.getenv("QA_EPOCHS", "1")),
        learning_rate=float(os.getenv("QA_LR", "1e-4")), bf16=True,
        logging_steps=5, save_steps=300, save_total_limit=1,
        optim="paged_adamw_8bit", gradient_checkpointing=True,
        max_grad_norm=0.3, warmup_ratio=0.03, lr_scheduler_type="cosine",
        report_to="none", remove_unused_columns=False, dataloader_num_workers=0)

    trainer = Trainer(model=model, args=args, train_dataset=ds, data_collator=collator)
    log("开始训练")
    trainer.train()
    model.save_pretrained(str(OUT / "adapter"))
    tok.save_pretrained(str(OUT / "adapter"))
    (OUT / "train_meta.json").write_text(json.dumps({
        "base": str(BASE), "data": str(DATA), "samples": len(ds), "max_len": MAX_LEN,
        "r": lora.r, "alpha": lora.lora_alpha, "lr": args.learning_rate,
        "epochs": args.num_train_epochs, "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"LoRA 已保存 {OUT / 'adapter'}")

    # 训练完立刻自测：看说法有没有变化
    model.eval()
    samples = [
        ("今天几号", "- 本轮不需要饮食数据"),
        ("晚饭吃什么", "- 当前推荐：宫保鸡丁(每100克120千卡)、清炒西兰花(每100克45千卡)\n- 本轮只回答推荐菜"),
        ("红烧肉热量多少", "- 菜品「红烧肉」：每100克 470千卡，常见一份约 250g（1175千卡）"),
    ]
    sys_text = rows[0]["messages"][0]["content"]
    for q, facts in samples:
        msgs = [{"role": "system", "content": sys_text},
                {"role": "user", "content": f"【用户数据】\n{facts}\n\n【用户问题】\n{q}"}]
        ids = tok.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_tensors="pt").to(0)
        with torch.no_grad():
            out = model.generate(ids, max_new_tokens=160, do_sample=True, temperature=0.7,
                                 top_p=0.9, repetition_penalty=1.05,
                                 pad_token_id=tok.pad_token_id)
        ans = tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True).strip()
        log(f"自测「{q}」→ {ans}")
    log("DONE")


if __name__ == "__main__":
    main()

"""把训练好的 LoRA adapter 合并进 3B 基座，产出可直接转 GGUF 的完整 HF 目录。

3B bf16 约 6.1GB，CPU 合并峰值内存约 9GB，16GB 内存能过；
7B 就别走这条路了，内存会打爆。
"""
import os
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

BASE = Path(os.getenv("QA_BASE", r"D:\本地大模型\models\Qwen2.5-3B-Instruct-HF"))
ADAPTER = Path(os.getenv("QA_ADAPTER", r"D:\本地大模型\models\qa_lora_v2\adapter"))
OUT = Path(os.getenv("QA_MERGED", r"D:\本地大模型\models\Qwen2.5-3B-Instruct-Merged"))
OUT.mkdir(parents=True, exist_ok=True)

print("加载基座（CPU, bf16）…", flush=True)
model = AutoModelForCausalLM.from_pretrained(
    BASE, torch_dtype=torch.bfloat16, device_map="cpu",
    low_cpu_mem_usage=True, trust_remote_code=True)
print("挂 adapter…", flush=True)
model = PeftModel.from_pretrained(model, str(ADAPTER))
print("合并…", flush=True)
model = model.merge_and_unload()
print("保存…", flush=True)
model.save_pretrained(str(OUT), safe_serialization=True, max_shard_size="2GB")
AutoTokenizer.from_pretrained(str(ADAPTER)).save_pretrained(str(OUT))
print("MERGED", OUT, flush=True)

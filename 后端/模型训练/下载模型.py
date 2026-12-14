"""从 HF 镜像下载指定文件，支持断点续传。"""
import os
import sys
from pathlib import Path

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
from huggingface_hub import hf_hub_download

repo, filename, local_dir = sys.argv[1], sys.argv[2], sys.argv[3]
print(hf_hub_download(repo, filename, local_dir=local_dir), flush=True)
print(Path(local_dir, filename).stat().st_size, flush=True)

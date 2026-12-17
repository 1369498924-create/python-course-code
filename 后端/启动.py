r"""PyCharm 里直接右键运行这个文件就行（也可以在 Terminal 里：python 启动.py）

PyCharm 配置步骤：
1. File → Open，选择 后端 文件夹
2. Settings → Project → Python Interpreter → 选择本目录可用的虚拟环境解释器
3. 右键 启动.py → Run '启动'
4. 浏览器打开 http://127.0.0.1:8000/docs 看接口文档
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import uvicorn

from 应用.配置 import HOST, LLM_BASE_URL, LLM_MODEL, PORT


def lan_ip() -> str:
    """取本机局域网 IP，方便手机上的小程序连接"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def port_in_use(port: int) -> bool:
    """探测 8000 端口是否已被占用，用来判断是不是已经有一个后端在跑。"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def backend_alive(port: int) -> bool:
    """检查已有后端是否真的健康（不只是端口通，还要 /api/health 返回正常），决定是复用还是重启。"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data.get("database") == "connected"
    except Exception:
        return False


def _http_ok(url: str, timeout: float = 2) -> bool:
    """带短超时的 GET 请求，返回是否 2xx，探测端口和健康接口的底层实现。"""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


def ensure_local_llm() -> None:
    """当 LLM 指向本机时，自动拉起 llama.cpp；已经在运行就直接复用。"""
    base = (LLM_BASE_URL or "").strip().rstrip("/")
    if not base or ("127.0.0.1" not in base and "localhost" not in base):
        return
    api_root = base[:-3].rstrip("/") if base.endswith("/v1") else base
    if _http_ok(f"{api_root}/health"):
        print(f"本地大模型已在运行：{api_root}/v1")
        return

    server = Path(os.getenv(
        "LOCAL_LLM_SERVER", r"D:\本地大模型\llama.cpp\llama-server.exe"))
    model = Path(os.getenv(
        "LOCAL_LLM_MODEL", r"D:\本地大模型\models\qwen2.5-3b-qa-Q4_K_M.gguf"))
    port_text = api_root.rsplit(":", 1)[-1]
    port = int(port_text) if port_text.isdigit() else 11434

    if not server.exists() or not model.exists():
        print("本地大模型未就绪：找不到 llama-server.exe 或模型文件，问答先走模板回复。")
        print(f"  服务端：{server}")
        print(f"  模型：{model}")
        return

    if not port_in_use(port):
        log_path = Path(r"D:\本地大模型\llama-server.log")
        log = open(log_path, "a", encoding="utf-8")
        cmd = [
            str(server), "-m", str(model),
            "--host", "127.0.0.1", "--port", str(port),
            "-ngl", "99", "-c", "4096", "--threads", "10",
            "--parallel", "1",
            "--alias", LLM_MODEL or "qwen2.5-3b-qa",
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(cmd, cwd=str(server.parent), stdout=log, stderr=log,
                         creationflags=flags)
        print(f"正在加载本地模型（首次约 10~30 秒）：{model.name}")

    for _ in range(120):
        if _http_ok(f"{api_root}/health", timeout=1):
            print(f"本地大模型已就绪：{api_root}/v1")
            return
        time.sleep(1)
    print("本地大模型启动超时，后端继续启动，问答会先走模板回复。")


def ensure_local_vlm() -> None:
    """拉起本地视觉大模型（3B/7B 由环境变量决定），只在本机识别时兜底，走 CPU 不抢文本模型显存"""
    base = os.getenv("VLM_BASE_URL", "http://127.0.0.1:11435/v1").strip().rstrip("/")
    if not base or ("127.0.0.1" not in base and "localhost" not in base):
        return
    api_root = base[:-3].rstrip("/") if base.endswith("/v1") else base
    if _http_ok(f"{api_root}/health"):
        print(f"本地视觉大模型已在运行：{api_root}/v1")
        return

    server = Path(os.getenv("LOCAL_VLM_SERVER", r"D:\本地大模型\llama.cpp\llama-server.exe"))
    model = Path(os.getenv(
        "LOCAL_VLM_MODEL", r"D:\本地大模型\models\Qwen2.5-VL-3B\Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf"))
    mmproj = Path(os.getenv(
        "LOCAL_VLM_MMPROJ", r"D:\本地大模型\models\Qwen2.5-VL-3B\mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf"))
    port_text = api_root.rsplit(":", 1)[-1]
    port = int(port_text) if port_text.isdigit() else 11435

    for p in (server, model, mmproj):
        if not p.exists():
            print(f"视觉大模型未就绪，跳过兜底识别：缺文件 {p}")
            return
    if mmproj.stat().st_size < 700_000_000:
        print(f"视觉大模型未就绪，mmproj 尚未下载完成：{mmproj.stat().st_size} 字节")
        return
    # 7B 主模型约 4.68GB，文件太小说明只下了一半，不能拿去启动
    if "7B" in model.name and model.stat().st_size < 4_600_000_000:
        print(f"视觉大模型未就绪，主模型尚未下载完成：{model.stat().st_size} 字节")
        return

    if not port_in_use(port):
        log_path = Path(r"D:\本地大模型\llama-vl-server.log")
        log_handle = open(log_path, "a", encoding="utf-8")
        cmd = [
            str(server), "-m", str(model), "--mmproj", str(mmproj),
            "--host", "127.0.0.1", "--port", str(port),
            "-ngl", "0", "-c", "2048", "--threads", "10",
            "--parallel", "1", "--alias", os.getenv("VLM_MODEL", "qwen2.5-vl-3b"),
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(cmd, cwd=str(server.parent), stdout=log_handle, stderr=log_handle,
                         creationflags=flags)
        print(f"正在加载本地视觉大模型（CPU 模式，首次约 20~60 秒）：{model.name}")

    for _ in range(120):
        if _http_ok(f"{api_root}/health", timeout=2):
            print(f"本地视觉大模型已就绪：{api_root}/v1")
            _预热视觉模型(api_root)
            return
        time.sleep(1)
    print("本地视觉大模型启动超时，识别会先走本地分类器和 CLIP。")


def _预热视觉模型(api_root: str) -> None:
    """后台先空跑一次：视觉模型第一次推理要建缓存，不预热的话用户第一张照片要等近一分钟"""
    import threading

    def run() -> None:
        try:
            # 1x1 白色 JPEG，只为触发一次完整推理
            tiny = ("data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL"
                    "DBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPDs0NDT/wAALCAABAAEBARE"
                    "A/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEA"
                    "AD8AKp//2Q==")
            payload = json.dumps({
                "model": os.getenv("VLM_MODEL", "qwen2.5-vl-3b"),
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": "一句话描述这张图"},
                    {"type": "image_url", "image_url": {"url": tiny}},
                ]}],
                "max_tokens": 16, "temperature": 0, "stream": False,
            }).encode("utf-8")
            req = urllib.request.Request(api_root + "/v1/chat/completions", data=payload,
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=240) as resp:
                resp.read()
            print("视觉模型已预热，第一张照片不用再等加载。")
        except Exception as exc:
            print(f"视觉模型预热跳过：{exc}")

    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    ensure_local_llm()
    ensure_local_vlm()

    if port_in_use(PORT):
        ip = lan_ip()
        if backend_alive(PORT):
            print(f"后端已经在运行，不用重复启动。")
            print(f"接口文档：http://127.0.0.1:{PORT}/docs")
            print(f"数据后台：http://127.0.0.1:{PORT}/admin")
            print(f"小程序用：http://{ip}:{PORT}/api")
            sys.exit(0)
        print(f"端口 {PORT} 被其他程序占用，后端没有启动。")
        print(f"先执行：Get-NetTCPConnection -LocalPort {PORT} -State Listen | ForEach-Object {{ Stop-Process -Id $_.OwningProcess -Force }}")
        sys.exit(2)

    ip = lan_ip()
    print(f"接口文档：http://127.0.0.1:{PORT}/docs")
    print(f"数据后台：http://127.0.0.1:{PORT}/admin")
    print(f"小程序用：http://{ip}:{PORT}/api   ")
    print("-" * 60)
    uvicorn.run("应用.主程序:app", host=HOST, port=PORT, reload=True)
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

from 应用.配置 import HOST, LLM_BASE_URL, PORT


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
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def backend_alive(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data.get("database") == "connected"
    except Exception:
        return False


def _http_ok(url: str, timeout: float = 2) -> bool:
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
        "LOCAL_LLM_MODEL", r"D:\本地大模型\models\Qwen2.5-7B-Instruct-Q4_K_M.gguf"))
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
            "--alias", "qwen2.5-7b-instruct",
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


if __name__ == "__main__":
    ensure_local_llm()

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
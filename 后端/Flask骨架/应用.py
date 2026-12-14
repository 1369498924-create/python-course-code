"""Flask 骨架：校园食堂营养助手的统一接入层。

职责（对应课程“以 Flask 为骨架，把模型封装为 REST 接口”）：
  1. 统一入口：小程序只认 http://<ip>:8080/api/*，不再直连推理服务；
  2. 统一跨域、统一错误、统一日志、超时兜底；
  3. 把请求转发给本地模型服务（FastAPI，127.0.0.1:8000），由它完成识别/推荐/问答。

启动：python 应用.py            # 默认 8080，上游 8000
环境变量：GATEWAY_PORT、UPSTREAM、TIMEOUT
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

from flask import Flask, Response, jsonify, request
from flask_cors import CORS

UPSTREAM = os.getenv("UPSTREAM", "http://127.0.0.1:8000").rstrip("/")
PORT = int(os.getenv("GATEWAY_PORT", "8080"))
TIMEOUT = float(os.getenv("TIMEOUT", "90"))          # 识别/问答耗时较长，给足余量

# static_folder=None：关掉 Flask 自带的 /static 规则，否则会抢先匹配返回 404，
# 让下面把我们自己的 /static/* 转发规则接管，图片才能透传到 8000
app = Flask(__name__, static_folder=None)
CORS(app, resources={r"/api/*": {"origins": "*"}})

# 逐跳首部不能原样转发
HOP_HEADERS = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade", "host", "content-length",
    "accept-encoding",
}


def _forward(method: str, path: str):
    """把一次请求原样转发到上游，返回 (status, headers, body)。"""
    query = request.query_string.decode("utf-8", "ignore")
    url = f"{UPSTREAM}/{path}" + (f"?{query}" if query else "")
    body = request.get_data() if method in ("POST", "PUT", "PATCH", "DELETE") else None
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:      # 上游返回 4xx/5xx：把原始响应透传
        return e.code, dict(e.headers or {}), e.read()
    except urllib.error.URLError as e:
        raise ConnectionError(str(getattr(e, "reason", e)))
    except TimeoutError:
        raise TimeoutError()


@app.before_request
def _mark():
    request._started = time.time()


@app.after_request
def _log(resp: Response):
    started = getattr(request, "_started", None)
    cost = (time.time() - started) * 1000 if started else 0
    if request.path.startswith("/api/"):
        app.logger.info("%s %s -> %s %.0fms", request.method, request.full_path.rstrip("?"),
                        resp.status_code, cost)
    return resp


@app.route("/api/<path:sub>", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
def gateway(sub: str):
    if request.method == "OPTIONS":
        return ("", 204)
    path = "api/" + sub
    try:
        status, headers, body = _forward(request.method, path)
    except TimeoutError:
        return jsonify(code=504, message="模型服务响应超时，请稍后重试", data=None), 504
    except ConnectionError:
        return jsonify(code=503, message="模型服务未启动，请先运行 8000 端口的推理服务", data=None), 503

    out = Response(body, status=status)
    for k, v in headers.items():
        if k.lower() in HOP_HEADERS or k.lower() == "content-length":
            continue
        out.headers[k] = v
    return out


@app.route("/static/<path:sub>", methods=["GET"])
def static_proxy(sub: str):
    """把 /static/*（帖子配图、头像、海报等）转发给上游，真机走 8080 也能取到图片。

    之前只转发 /api/*，小程序图片地址拼的是 8080，结果所有 /static 请求 404，
    表现为社区帖子图、头像在真机上全是空白。
    """
    try:
        status, headers, body = _forward("GET", "static/" + sub)
    except Exception:                     # noqa: BLE001
        return jsonify(code=503, message="图片服务不可用"), 503
    out = Response(body, status=status)
    for k, v in headers.items():
        if k.lower() in HOP_HEADERS:
            continue
        out.headers[k] = v
    if "Cache-Control" not in out.headers:
        out.headers["Cache-Control"] = "public, max-age=86400"
    return out


@app.route("/food_images/<path:sub>", methods=["GET"])
def food_images_proxy(sub: str):
    """菜品图片同理：首页/菜单里的 /food_images/* 也要能从 8080 取到。"""
    try:
        status, headers, body = _forward("GET", "food_images/" + sub)
    except Exception:                     # noqa: BLE001
        return jsonify(code=503, message="图片服务不可用"), 503
    out = Response(body, status=status)
    for k, v in headers.items():
        if k.lower() in HOP_HEADERS:
            continue
        out.headers[k] = v
    if "Cache-Control" not in out.headers:
        out.headers["Cache-Control"] = "public, max-age=86400"
    return out


@app.route("/health")
def health():
    """网关自身 + 上游状态，答辩时可直接打开看链路是否通。"""
    upstream, detail = "down", ""
    try:
        with urllib.request.urlopen(f"{UPSTREAM}/api/health", timeout=5) as r:
            detail = json.loads(r.read().decode("utf-8"))
            upstream = "up"
    except Exception as e:                      # noqa: BLE001
        detail = str(e)
    return jsonify(gateway="up", upstream=upstream, upstreamUrl=UPSTREAM,
                   detail=detail, port=PORT)


@app.route("/")
def index():
    rows = "".join(
        f"<li><b>{m}</b> /api/{p}</li>"
        for m, p in [("GET", "health"), ("POST", "auth/login"), ("POST", "识别/菜品"),
                     ("GET", "菜品/列表"), ("POST", "推荐/三餐"), ("POST", "问答/提问")]
    )
    return f"""<!doctype html><meta charset="utf-8">
<title>校园食堂营养助手 · Flask 接入层</title>
<style>body{{font-family:system-ui,'Microsoft YaHei';background:#f3f8f4;color:#14321f;padding:40px}}
.card{{max-width:720px;margin:0 auto;background:#fff;border-radius:18px;padding:32px 36px;
box-shadow:0 12px 30px rgba(15,60,35,.10)}}h1{{font-size:22px;margin:0 0 6px}}
p{{color:#5b6f60;line-height:1.7}}code{{background:#eef5ef;padding:2px 6px;border-radius:6px}}
li{{line-height:1.9;color:#25402c}}</style>
<div class="card"><h1>校园食堂营养助手 · Flask 接入层</h1>
<p>骨架：Flask（本服务，8080）→ 模型与业务服务：FastAPI（8000）→ MySQL + 本地模型。</p>
<p>上游地址 <code>{UPSTREAM}</code>；健康检查 <code>/health</code>；统一接口前缀 <code>/api</code>。</p>
<ul>{rows}</ul></div>"""


if __name__ == "__main__":
    print(f"Flask 接入层启动：http://0.0.0.0:{PORT}  →  {UPSTREAM}")
    app.run(host="0.0.0.0", port=PORT, threaded=True)

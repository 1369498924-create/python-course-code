"""
知析 CampusText AI —— 本地推理微服务

职责：只做模型前向计算，不含任何业务逻辑，不连数据库，不访问公网。
监听 127.0.0.1:8001，由 Spring Boot 主服务通过内网 HTTP 调用。

启动：uvicorn app:app --host 127.0.0.1 --port 8001
"""

import logging
import os
import time

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("infer")

# 本机 llama.cpp server（OpenAI 兼容协议，全本地部署）
LLM_BASE = os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5-7b-instruct")

app = FastAPI(title="CampusText Infer Service", version="0.1.0")


class EmbedReq(BaseModel):
    texts: list[str] = Field(..., min_length=1)


class ClassifyReq(BaseModel):
    text: str
    task: str = "topic"


class RerankReq(BaseModel):
    query: str
    docs: list[str] = Field(..., min_length=1)


class GenerateReq(BaseModel):
    prompt: str
    max_tokens: int = 256
    temperature: float = 0.3


@app.get("/health")
def health():
    return {"status": "ok", "llm_base": LLM_BASE, "llm_model": LLM_MODEL}


@app.post("/infer/generate")
async def generate(req: GenerateReq):
    """文本生成：转发本机 llama-server，全程离线"""
    t0 = time.time()
    payload = {
        "model": LLM_MODEL,
        "messages": [{"role": "user", "content": req.prompt}],
        "max_tokens": req.max_tokens,
        "temperature": req.temperature,
        "stream": False,
    }
    try:
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.post(f"{LLM_BASE}/v1/chat/completions", json=payload)
    except Exception as e:
        log.error("调用本机 LLM 失败: %s", e)
        raise HTTPException(status_code=503, detail="本机大模型服务不可用")

    if r.status_code != 200:
        raise HTTPException(status_code=502, detail=f"LLM 返回异常: {r.status_code}")

    data = r.json()
    text = data["choices"][0]["message"]["content"]
    return {
        "text": text,
        "ms": int((time.time() - t0) * 1000),
        "usage": data.get("usage", {}),
    }


@app.post("/infer/embed")
def embed(req: EmbedReq):
    """文本向量：模型就绪后替换为 onnxruntime 推理"""
    raise HTTPException(status_code=503, detail="向量模型尚未加载，请先执行 scripts/init_models.py")


@app.post("/infer/classify")
def classify(req: ClassifyReq):
    raise HTTPException(status_code=503, detail="分类模型尚未加载，请先执行 scripts/init_models.py")


@app.post("/infer/rerank")
def rerank(req: RerankReq):
    raise HTTPException(status_code=503, detail="重排模型尚未加载，请先执行 scripts/init_models.py")

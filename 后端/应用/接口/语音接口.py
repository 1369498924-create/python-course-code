"""语音转文字：本机 Vosk 中文小模型，不依赖微信同声传译插件授权，也不依赖外部 ffmpeg。

小程序录音（mp3）上传到这里，先用 PyAV 解成 16k 单声道，再交给 Vosk 识别。
模型只在第一次请求时加载，之后常驻内存。
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np
from fastapi import APIRouter, File, HTTPException, UploadFile

router = APIRouter(prefix="/api/speech", tags=["speech"])

# Vosk 的 C++ 后端不吃中文路径（放在“后端\模型”下会报找不到模型文件），
# 所以模型统一放到纯英文目录；可用环境变量 VOSK_MODEL 覆盖。
import os

模型目录 = Path(os.environ.get("VOSK_MODEL", r"C:\vosk-cn"))
_锁 = threading.Lock()
_model = None


def _加载模型():
    """懒加载 Vosk 中文模型：第一次调用时真正加载，之后常驻内存；用双检锁保证并发请求下只加载一次。模型目录为空时直接报错，提示用户等下载完成。"""
    global _model
    if _model is not None:
        return _model
    with _锁:
        if _model is not None:
            return _model
        if not 模型目录.exists() or not any(模型目录.iterdir()):
            raise RuntimeError("语音模型还没下载完成，请稍后重试")
        from vosk import Model, SetLogLevel

        SetLogLevel(-1)
        _model = Model(str(模型目录))
        return _model


def _解码(audio_bytes: bytes, suffix: str):
    """微信录音是 mp3。用 PyAV 自带解码器转 16k 单声道，不调用外部 ffmpeg。"""
    import io

    try:
        import av

        with av.open(io.BytesIO(audio_bytes)) as container:
            stream = container.streams.audio[0]
            resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
            frames = []
            for frame in container.decode(stream):
                for out in resampler.resample(frame):
                    frames.append(out.to_ndarray().reshape(-1))
        if not frames:
            raise RuntimeError("没有解出音频帧")
        wav = np.concatenate(frames).astype("float32")
        return wav, 16000
    except Exception:
        # 少数 wav/flac 走 soundfile
        import io as _io

        import soundfile as sf

        wav, sr = sf.read(_io.BytesIO(audio_bytes), dtype="float32")
        if wav.ndim > 1:
            wav = wav.mean(axis=1)
        if sr != 16000:
            from math import gcd

            from scipy.signal import resample_poly

            g = gcd(int(sr), 16000)
            wav = resample_poly(wav, 16000 // g, int(sr) // g).astype("float32")
            sr = 16000
        return wav, sr


@router.post("/transcribe")
async def transcribe(audio: UploadFile = File(...)):
    """语音转文字主入口：先校验有没有文件、是否为空、是否超过 12MB，再解码成波形；波形太短直接返回空文本，否则交给 Vosk 识别并去掉分词空格，返回纯中文文本。"""
    # 方法：语音识别：本地 Vosk 中文小模型离线识别，音频解码成 16k 单声道 PCM 后逐段出文字，不调用云端。
    if not audio.filename:
        raise HTTPException(400, "没有收到录音文件")
    data = await audio.read()
    if not data:
        raise HTTPException(400, "录音是空的")
    if len(data) > 12 * 1024 * 1024:
        raise HTTPException(400, "录音超过 12MB，请录短一点")

    try:
        wav, sr = _解码(data, Path(audio.filename).suffix)
        if len(wav) < 800:
            return {"text": "", "message": "录音太短，没听清"}

        from vosk import KaldiRecognizer

        model = _加载模型()
        rec = KaldiRecognizer(model, 16000)
        pcm = np.clip(wav, -1.0, 1.0)
        pcm = (pcm * 32767).astype("int16").tobytes()
        rec.AcceptWaveform(pcm)
        text = json.loads(rec.FinalResult()).get("text", "").replace(" ", "").strip()
        return {"text": text, "message": "识别完成" if text else "没听清，再说一遍"}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"语音识别失败：{exc}")

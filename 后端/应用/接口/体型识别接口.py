"""体型识别接口：取选项、拍照分析、保存当前/目标身材"""
import os
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel

from ..安全 import current_user_id
from ..功能实现 import 体型识别

router = APIRouter(prefix="/api/shape", tags=["shape"])

允许后缀 = {".jpg", ".jpeg", ".png", ".webp"}
最大字节 = 6 * 1024 * 1024


class ShapeBody(BaseModel):
    bodyShape: str = ""
    targetShape: str = ""


@router.get("/options")
def get_options():
    """身材 / 目标身材 / 饮食限制 / 疾病 的可选项（前端直接渲染）"""
    return {"data": 体型识别.选项()}


@router.post("/analyze")
async def analyze_shape(
    image: UploadFile | None = File(None),
    bodyShape: str = Form(""),
    user_id: int = Depends(current_user_id),
):
    """按身高体重算 BMI/BMR/TDEE/体脂率；传了照片就再叠一层轮廓比例估算

    照片只在内存/临时文件里过一遍，不落盘、不入库。
    """
    临时路径 = None
    if image is not None and image.filename:
        后缀 = Path(image.filename).suffix.lower()
        if 后缀 not in 允许后缀:
            return {"ok": False, "message": "只支持 jpg / png / webp 照片"}
        content = await image.read()
        if not content:
            return {"ok": False, "message": "照片是空的，重新拍一张"}
        if len(content) > 最大字节:
            return {"ok": False, "message": "照片超过 6MB，压缩后再传"}
        临时路径 = os.path.join(tempfile.gettempdir(), f"shape_{uuid.uuid4().hex}{后缀}")
        Path(临时路径).write_bytes(content)

    try:
        result = 体型识别.识别(user_id, [临时路径] if 临时路径 else None, bodyShape)
    finally:
        if 临时路径 and os.path.exists(临时路径):
            try:
                os.remove(临时路径)
            except OSError:
                pass
    return result


@router.post("/save")
def save_shape(body: ShapeBody, user_id: int = Depends(current_user_id)):
    """保存用户手动选定的当前身材和目标身材（比如苹果型想练成沙漏型），后续推荐和首页身材卡片都用这份数据。"""
    return 体型识别.保存(user_id, body.bodyShape, body.targetShape)

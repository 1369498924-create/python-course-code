"""饮食记录导出接口：把本人记录导成 Excel（xlsx），方便发给医生"""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from ..安全 import current_user_id
from ..功能实现 import 饮食导出

router = APIRouter(prefix="/api/export", tags=["export"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/meals")
def export_meals(start: str | None = None, end: str | None = None,
                 user_id: int = Depends(current_user_id)):
    """start / end 都是 YYYY-MM-DD；不传默认最近 30 天"""
    try:
        content, filename, 餐数, 明细数 = 饮食导出.导出(user_id, start, end)
    except Exception as exc:
        raise HTTPException(500, f"导出失败：{exc}")
    if 餐数 == 0:
        raise HTTPException(404, "所选范围内没有饮食记录，先在记录页记一餐再导出")

    # filename* 用 RFC 5987 编码，中文文件名在下载/转发时不乱码
    disposition = (
        "attachment; filename=\"meal_records.xlsx\"; "
        f"filename*=UTF-8''{quote(filename)}"
    )
    return Response(
        content=content,
        media_type=XLSX,
        headers={
            "Content-Disposition": disposition,
            "X-Export-Records": str(餐数),
            "X-Export-Items": str(明细数),
        },
    )

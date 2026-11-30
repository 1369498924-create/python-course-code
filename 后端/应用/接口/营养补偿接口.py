"""营养补偿接口：第二天登录弹窗 / 用户确认是否把差额加进今天"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..安全 import current_user_id
from ..功能实现 import 营养补偿

router = APIRouter(prefix="/api/compensation", tags=["compensation"])


class DecideBody(BaseModel):
    accept: bool = True


@router.get("/prompt")
def compensation_prompt(user_id: int = Depends(current_user_id)):
    """今天该不该弹、弹什么：补偿选择 或 鼓励语"""
    return 营养补偿.提示(user_id)


@router.post("/decide")
def compensation_decide(body: DecideBody, user_id: int = Depends(current_user_id)):
    """用户点了「加进今天 / 不用」后调用，当天不再重复弹"""
    return 营养补偿.决定(user_id, bool(body.accept))

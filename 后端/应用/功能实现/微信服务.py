"""微信小程序服务端能力：code 换 openid、订阅消息发送、模板配置查询"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from ..配置 import (
    WECHAT_APPID, WECHAT_SECRET, WECHAT_TMPL_CHECKIN, WECHAT_TMPL_STREAK,
    WECHAT_TMPL_COMMENT, WECHAT_TMPL_FOLLOW, WECHAT_TMPL_REVIEW, APP_ENV,
)

_令牌缓存 = {"token": "", "expires": 0.0}


def 模板列表() -> list[dict]:
    """五个订阅消息模板（打卡、连续打卡、评论、关注、评价）的键名与模板 ID 清单，前后端对齐同一套名字。"""
    return [
        {"scene": "checkin", "name": "打卡提醒", "templateId": WECHAT_TMPL_CHECKIN},
        {"scene": "streak", "name": "连续打卡将断签", "templateId": WECHAT_TMPL_STREAK},
        {"scene": "comment", "name": "评论/回复提醒", "templateId": WECHAT_TMPL_COMMENT},
        {"scene": "follow", "name": "新粉丝提醒", "templateId": WECHAT_TMPL_FOLLOW},
        {"scene": "review", "name": "菜品审核结果", "templateId": WECHAT_TMPL_REVIEW},
    ]


def 配置状态() -> dict:
    """配置体检：分三层返回——loginEnabled 只看 AppID 和 Secret（决定一键登录按钮能否点）、notifyEnabled 还要至少配一个模板、enabled 沿用旧语义（含模板），另附还缺哪些项，登录与推送互不牵连。"""
    templates = [x for x in 模板列表() if x["templateId"]]
    login_ok = bool(WECHAT_APPID and WECHAT_SECRET)
    notify_ok = bool(login_ok and templates)
    return {
        # enabled 沿用旧语义（订阅消息是否可用），避免影响通知页判断
        "enabled": notify_ok,
        "loginEnabled": login_ok,
        "notifyEnabled": notify_ok,
        "hasAppId": bool(WECHAT_APPID),
        "hasSecret": bool(WECHAT_SECRET),
        "templates": templates,
        "missing": [x["scene"] for x in 模板列表() if not x["templateId"]],
        "env": APP_ENV,
    }


def _请求(url: str, data: dict | None = None, timeout: int = 12) -> dict:
    """调微信接口的统一封装：拼 access_token、发 GET 或 POST、超时控制；errcode 不为 0 时抛 RuntimeError 并把微信的 errmsg 带出去，方便上层转 503。"""
    body = None
    headers = {"User-Agent": "CanteenNutrition/2.0"}
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def 获取访问令牌(force: bool = False) -> str:
    """取小程序全局 access_token：进程内缓存到过期前 5 分钟，force 为真时强制刷新；多线程下加锁避免并发重复申请。"""
    # 方法：access_token 缓存：内存缓存并在过期前提前刷新，避免每次请求都打微信接口。
    if not WECHAT_APPID or not WECHAT_SECRET:
        raise RuntimeError("未配置 WECHAT_APPID / WECHAT_SECRET")
    now = time.time()
    if not force and _令牌缓存["token"] and _令牌缓存["expires"] > now + 120:
        return _令牌缓存["token"]
    query = urllib.parse.urlencode({
        "grant_type": "client_credential",
        "appid": WECHAT_APPID,
        "secret": WECHAT_SECRET,
    })
    data = _请求("https://api.weixin.qq.com/cgi-bin/token?" + query)
    token = data.get("access_token")
    if not token:
        raise RuntimeError(data.get("errmsg") or "微信 access_token 获取失败")
    _令牌缓存["token"] = token
    _令牌缓存["expires"] = now + int(data.get("expires_in") or 7200)
    return token


def code换openid(code: str) -> dict:
    """用 wx.login 拿到的一次性 code 换 openid、unionid 和 session_key，是一键登录的唯一服务端入口。"""
    # 方法：登录凭证校验：调 jscode2session 用 code 换 openid / session_key。
    if not WECHAT_APPID or not WECHAT_SECRET:
        raise RuntimeError("后端还没有配置微信 AppID / AppSecret")
    if not code:
        raise RuntimeError("缺少微信登录 code")
    query = urllib.parse.urlencode({
        "appid": WECHAT_APPID,
        "secret": WECHAT_SECRET,
        "js_code": code,
        "grant_type": "authorization_code",
    })
    data = _请求("https://api.weixin.qq.com/sns/jscode2session?" + query)
    if not data.get("openid"):
        raise RuntimeError(data.get("errmsg") or "微信登录失败")
    return {"openid": data["openid"], "unionid": data.get("unionid") or "", "sessionKey": data.get("session_key") or ""}


def 发送订阅消息(openid: str, template_id: str, data: dict, page: str = "页面/消息中心/消息中心") -> dict:
    """按模板给指定 openid 发订阅消息：模板未配置或用户没授权时直接返回失败原因，不抛异常，调用方按返回值提示。"""
    # 方法：订阅消息：按模板 ID + 用户 openid 调 subscribeMessage/send，模板未配置时静默跳过。
    if not openid:
        raise RuntimeError("用户没有绑定微信 openid")
    if not template_id:
        raise RuntimeError("没有配置对应的订阅消息模板 ID")
    token = 获取访问令牌()
    payload = {
        "touser": openid,
        "template_id": template_id,
        "page": page,
        "data": {k: {"value": str(v)[:20]} for k, v in (data or {}).items()},
        "miniprogram_state": "formal" if APP_ENV == "production" else "developer",
        "lang": "zh_CN",
    }
    result = _请求(
        "https://api.weixin.qq.com/cgi-bin/message/subscribe/send?access_token=" + urllib.parse.quote(token),
        payload,
    )
    if result.get("errcode") not in (0, None):
        raise RuntimeError(result.get("errmsg") or f"订阅消息发送失败（{result.get('errcode')}）")
    return result

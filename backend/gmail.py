"""Gmail 只读。

路由原样搬自 app.py。callback 那条没有 check_auth，
谷歌跳回来带不了 Bearer，靠一次性 state 防伪。
"""

import sys as _sys
from pathlib import Path

from fastapi import APIRouter, Request, Response

from auth import check_auth
from sse import app_subs, broadcast

router = APIRouter()


def _gmail():
    root = str(Path(__file__).resolve().parent.parent)
    if root not in _sys.path:
        _sys.path.insert(0, root)
    import gmail_tool
    return gmail_tool


@router.get("/gmail/status")
async def gmail_status(request: Request):
    check_auth(request)
    return _gmail().status()


@router.post("/gmail/set_client")
async def gmail_set_client(request: Request):
    check_auth(request)
    body = await request.json()
    return _gmail().set_client(body.get("client_id", ""), body.get("client_secret", ""))


@router.post("/gmail/start")
async def gmail_start(request: Request):
    check_auth(request)
    return _gmail().start_url()


@router.get("/gmail/callback")
async def gmail_callback(code: str = "", state: str = "", error: str = ""):
    # 谷歌自己跳回来，带不了 Bearer；靠一次性 state 防伪
    if error:
        return Response("授权被拒：" + error, media_type="text/plain; charset=utf-8")
    res = _gmail().handle_callback(code, state)
    if res.get("ok"):
        await broadcast(app_subs, {"type": "vps_note", "text": "Gmail 只读授权成了。"})
        return Response("好了。可以关掉这个页面了。", media_type="text/plain; charset=utf-8")
    return Response("没成：" + str(res.get("error")), media_type="text/plain; charset=utf-8")


@router.get("/gmail/list")
async def gmail_list(request: Request, q: str = "", n: int = 10):
    check_auth(request)
    return {"text": _gmail().list_messages(q, n)}


@router.get("/gmail/read")
async def gmail_read(request: Request, id: str = ""):
    check_auth(request)
    return {"text": _gmail().read_message(id)}

# backend/channel.py
"""The live channel — AI side (plugin) and human side (PWA) routes.

Messages get written to the store here, then fanned out over SSE.
Nothing personal is hard-coded; the assetlinks payload is read from
assetlinks.json (placeholder values) instead of being inlined.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse

from auth import check_auth
from config import BRAIN_FILE, UPLOAD_DIR
from db import CURRENT_SESSION
from loop import forward_to_loop
from media import clean_filename, save_upload_bytes
from messages import inbound_history, save_message, set_reaction
from push import notification_from_message, push_to_all
from sse import (
    SSE_HEADERS,
    app_payload,
    app_subs,
    broadcast,
    plugin_payload,
    plugin_subs,
    sse_stream,
)
from stream import handle_stream_delta

router = APIRouter()


def brain_target() -> str:
    try:
        target = BRAIN_FILE.read_text(encoding="utf-8").strip()
        return target if target in ("desktop", "loop") else "desktop"
    except FileNotFoundError:
        return "desktop"
    except Exception:
        return "desktop"


# ---- AI side ---------------------------------------------------------------

@router.get("/channel/in")
async def channel_in(request: Request, since: int = 0, limit: int = 100):
    """SSE stream the plugin holds open. The human's messages get pushed down here."""
    check_auth(request)
    backlog = [plugin_payload(m) for m in inbound_history(since, min(limit, 500))]
    return StreamingResponse(sse_stream(plugin_subs, request, backlog), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/channel/out")
async def channel_out(request: Request):
    """The AI's reply/react. Persist + fan out to the PWA."""
    check_auth(request)
    body = await request.json()
    kind = body.get("type", "reply")
    if kind in ("thinking_delta", "reply_delta"):
        return await handle_stream_delta(kind, body)
    if kind == "react":
        # An emoji reaction attached to an existing message's meta.reactions; no new
        # message is created. An empty emoji clears that reaction.
        try:
            target_id = int(body.get("id"))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="react: numeric id required")
        emoji = (body.get("emoji") or "").strip()
        reactions = set_reaction(target_id, "ai", emoji)
        if reactions is None:
            raise HTTPException(status_code=404, detail="react: message not found")
        await broadcast(app_subs, {"type": "reaction", "id": target_id, "reactions": reactions, "by": "ai"})
        # A react is also the AI "acting" once — clear the typing indicator so the
        # header doesn't stay stuck typing when no reply follows.
        await broadcast(app_subs, {"type": "typing", "active": False})
        return {"id": target_id, "reactions": reactions}
    text = body.get("text", "")
    meta = {k: v for k, v in body.items() if k not in ("type", "text")}
    if not meta.get("api_session"):
        meta["api_session"] = CURRENT_SESSION.get("id") or ""
    msg = save_message("out", kind, text, meta)
    # the AI replied — clear the typing state
    await broadcast(app_subs, {"type": "typing", "active": False})
    await broadcast(app_subs, app_payload(msg))
    # Unread push: only when no PWA tab is holding the stream (app_subs empty);
    # only push real replies, not 'thinking' chatter.
    if kind == "reply" and not app_subs:
        try:
            await push_to_all(notification_from_message(msg))
        except Exception:
            pass  # a push failure must never affect persistence/fan-out
    return {"id": msg["id"]}


# ---- human side ------------------------------------------------------------

@router.post("/app/send")
async def app_send(request: Request):
    """Human types in the PWA. Persist, push to the AI (plugin), echo to other PWA tabs."""
    check_auth(request)
    body = await request.json()
    text = (body.get("text") or "").strip()
    attachments = body.get("attachments") if isinstance(body.get("attachments"), list) else []
    api_session = str(body.get("api_session") or body.get("session_id") or "").strip()
    if not text and not attachments:
        raise HTTPException(status_code=400, detail="empty text")
    meta = {"user": "human", "attachments": attachments}
    if api_session:
        meta["api_session"] = api_session
    CURRENT_SESSION["id"] = api_session
    msg = save_message("in", "user", text, meta)
    # Route to exactly one AI body. "desktop" keeps the Claude Code channel;
    # "loop" calls the optional server-side API loop.
    if brain_target() == "loop":
        asyncio.create_task(forward_to_loop(msg))
    else:
        await broadcast(plugin_subs, plugin_payload(msg))
    # echo to the PWA so the sender's bubble + other tabs stay in sync
    await broadcast(app_subs, app_payload(msg))
    # the AI starts processing — push a typing state to the PWA
    await broadcast(app_subs, {"type": "typing", "active": True})
    return {"id": msg["id"]}


@router.post("/app/typing")
async def app_typing(request: Request):
    """AI 自己点亮正在思考/在跑工具的指示。"""
    check_auth(request)
    await broadcast(app_subs, {"type": "typing", "active": True})
    return {"ok": True}


@router.post("/app/upload")
async def app_upload(request: Request, name: str = "file"):
    check_auth(request)
    data = await request.body()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    mime = request.headers.get("content-type", "application/octet-stream")
    return save_upload_bytes(data, name, mime, "att")


@router.get("/.well-known/assetlinks.json")
async def assetlinks():
    # 原来包里写死了包名和证书指纹；这里改成读 assetlinks.json（占位值）
    p = Path(__file__).parent / "assetlinks.json"
    return Response(content=p.read_text(encoding="utf-8"), media_type="application/json")


@router.get("/uploads/{name}")
async def uploads(request: Request, name: str):
    check_auth(request)
    safe = clean_filename(name)
    path = UPLOAD_DIR / safe
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(path)

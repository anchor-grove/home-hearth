# backend/history.py
"""sessions, history, presence — 删会话、删消息、清空、心跳、状态、历史、app 那条 SSE。"""

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from auth import check_auth
from config import PRESENCE_ONLINE_SEC, PRESENCE_RECENT_SEC
from db import db
from messages import history, history_for_session, recent_messages, rows_to_messages
from sse import SSE_HEADERS, app_payload, app_subs, broadcast, sse_stream

router = APIRouter()


@router.delete("/app/sessions/{sid}")
async def app_delete_session(sid: str, request: Request):
    """删掉一个会话，连同它里面的消息。"""
    check_auth(request)
    with db() as conn:
        conn.execute("DELETE FROM sessions WHERE id = ?", (sid,))
        if sid == "__legacy__":
            conn.execute(
                "DELETE FROM messages WHERE json_extract(meta, '$.api_session') IS NULL "
                "OR json_extract(meta, '$.api_session') = ''"
            )
        else:
            conn.execute(
                "DELETE FROM messages WHERE json_extract(meta, '$.api_session') = ?", (sid,)
            )
        conn.commit()
    await broadcast(app_subs, {"type": "session_deleted", "id": sid})
    return {"ok": True, "id": sid}


@router.delete("/app/message/{mid}")
async def app_delete_message(mid: int, request: Request):
    """删掉一条消息（只从这边删，不动插件）。"""
    check_auth(request)
    with db() as conn:
        row = conn.execute("SELECT id FROM messages WHERE id = ?", (mid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="not found")
        conn.execute("DELETE FROM messages WHERE id = ?", (mid,))
        conn.commit()
    await broadcast(app_subs, {"type": "deleted", "id": mid})
    return {"ok": True, "id": mid}


@router.post("/app/clear")
async def app_clear(request: Request):
    """清空某个会话的消息。api_session 为空时清「旧主线」。"""
    check_auth(request)
    body = await request.json()
    sess = str(body.get("api_session") or "")
    with db() as conn:
        if sess:
            cur = conn.execute(
                "DELETE FROM messages WHERE json_extract(meta, '$.api_session') = ?", (sess,)
            )
        else:
            cur = conn.execute(
                "DELETE FROM messages WHERE json_extract(meta, '$.api_session') IS NULL"
            )
        conn.commit()
        n = cur.rowcount
    await broadcast(app_subs, {"type": "cleared", "api_session": sess})
    return {"ok": True, "deleted": n}


# ---------------------------------------------------------------------------
# presence — the PWA POSTs /app/ping every ~60s; read /app/status to decide
# whether the human is around. In-memory only: a relay restart clears last_seen
# (state degrades to 'unknown') until the next ping.
# ---------------------------------------------------------------------------

_last_seen_ts = None


def _presence_state(now):
    if _last_seen_ts is None:
        return "unknown", None
    age = (now - _last_seen_ts).total_seconds()
    if age < PRESENCE_ONLINE_SEC:
        return "online", age
    if age < PRESENCE_RECENT_SEC:
        return "recent", age
    return "away", age


def latest_message():
    """Newest real conversational message (excludes 'thinking' stream)."""
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM messages WHERE kind != 'thinking' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    return rows_to_messages([row])[0]


@router.post("/app/ping")
async def app_ping(request: Request):
    """PWA foreground heartbeat."""
    check_auth(request)
    global _last_seen_ts
    _last_seen_ts = datetime.now(timezone.utc)
    return {"ok": True}


@router.get("/app/status")
async def app_status(request: Request):
    """Presence state + the time/direction of the most recent message. Metadata only, no message text."""
    check_auth(request)
    now = datetime.now(timezone.utc)
    state, seen_age = _presence_state(now)
    last_msg = latest_message()
    last_msg_ts = last_msg["ts"] if last_msg else None
    last_msg_dir = last_msg["direction"] if last_msg else None
    last_msg_age = None
    if last_msg_ts:
        try:
            mt = datetime.fromisoformat(last_msg_ts)
            if mt.tzinfo is None:
                mt = mt.replace(tzinfo=timezone.utc)
            last_msg_age = (now - mt).total_seconds()
        except Exception:
            last_msg_age = None
    return {
        "now": now.isoformat(),
        "last_seen": _last_seen_ts.isoformat() if _last_seen_ts else None,
        "seen_age_sec": seen_age,
        "online": state == "online",
        "state": state,
        "last_msg_ts": last_msg_ts,
        "last_msg_dir": last_msg_dir,
        "last_msg_age_sec": last_msg_age,
    }


@router.get("/app/history")
async def app_history(request: Request, since: int = 0, limit: int = 200, session_id: str = "", latest: int = 0):
    check_auth(request)
    if latest:
        rows = recent_messages(min(limit, 500))
    else:
        rows = history_for_session(session_id, since, min(limit, 500)) if session_id else history(since, min(limit, 500))
    return {"messages": [app_payload(m) for m in rows]}


@router.get("/app/stream")
async def app_stream(request: Request):
    """SSE stream the PWA holds open while foregrounded. The AI's messages arrive here."""
    check_auth(request)
    return StreamingResponse(sse_stream(app_subs, request), media_type="text/event-stream", headers=SSE_HEADERS)

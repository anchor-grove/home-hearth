"""loop 控制与会话管理的路由。

/app/brain、/app/loop_config、/app/sessions 三条，加 /app/loop/{path} 那四条代理。
原样搬自 app.py。
"""

from datetime import datetime, timezone
import secrets

from fastapi import APIRouter, HTTPException, Request

from auth import check_auth
from config import BRAIN_FILE
from db import CURRENT_SESSION, db, now_iso
from loop import loop_json

router = APIRouter()


def brain_target() -> str:
    try:
        target = BRAIN_FILE.read_text(encoding="utf-8").strip()
        return target if target in ("desktop", "loop") else "desktop"
    except FileNotFoundError:
        return "desktop"
    except Exception:
        return "desktop"


@router.get("/app/brain")
async def get_brain(request: Request):
    check_auth(request)
    return {"target": brain_target()}


@router.post("/app/brain")
async def set_brain(request: Request):
    check_auth(request)
    body = await request.json()
    target = str(body.get("target") or "").strip()
    if target not in ("desktop", "loop"):
        raise HTTPException(status_code=400, detail="target must be 'desktop' or 'loop'")
    BRAIN_FILE.write_text(target, encoding="utf-8")
    return {"target": target}


@router.get("/app/loop_config")
async def get_loop_config(request: Request):
    check_auth(request)
    return loop_json("/loop/config")


@router.post("/app/loop_config")
async def set_loop_config(request: Request):
    check_auth(request)
    return loop_json("/loop/config", method="POST", body=await request.json())


@router.get("/app/sessions")
async def app_sessions(request: Request):
    check_auth(request)
    with db() as conn:
        rows = conn.execute(
            "SELECT id, title, created, updated FROM sessions ORDER BY updated DESC LIMIT 100"
        ).fetchall()
    return {"sessions": [dict(r) for r in rows], "active_session": ""}


@router.post("/app/sessions")
async def app_sessions_create(request: Request):
    check_auth(request)
    body = await request.json()
    title = (body.get("title") or "新对话").strip()[:40] or "新对话"
    sid = "s" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + secrets.token_hex(2)
    now = now_iso()
    with db() as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, created, updated) VALUES (?,?,?,?)",
            (sid, title, now, now),
        )
        conn.commit()
        rows = conn.execute(
            "SELECT id, title, created, updated FROM sessions ORDER BY updated DESC LIMIT 100"
        ).fetchall()
    return {
        "sessions": [dict(r) for r in rows],
        "active_session": sid,
        "created": {"id": sid, "title": title},
    }


@router.patch("/app/sessions/{session_id}")
async def app_sessions_patch(session_id: str, request: Request):
    check_auth(request)
    body = await request.json()
    with db() as conn:
        if body.get("title"):
            conn.execute(
                "UPDATE sessions SET title=?, updated=? WHERE id=?",
                (str(body["title"])[:40], now_iso(), session_id),
            )
        else:
            conn.execute(
                "UPDATE sessions SET updated=? WHERE id=?", (now_iso(), session_id)
            )
        conn.commit()
    return {"ok": True, "id": session_id}


# Generic pass-through so the PWA can reach every /loop/* endpoint of the API body
# (persona, mcp, tools, test, ...) with the one shared secret. Only http://127.0.0.1
# (LOOP_INGEST_URL's host) is ever contacted.

@router.get("/app/loop/{path:path}")
async def loop_proxy_get(request: Request, path: str):
    check_auth(request)
    return loop_json("/loop/" + path)


@router.post("/app/loop/{path:path}")
async def loop_proxy_post(request: Request, path: str):
    check_auth(request)
    raw = await request.body()
    body = json.loads(raw) if raw else {}
    return loop_json("/loop/" + path, method="POST", body=body)


@router.patch("/app/loop/{path:path}")
async def loop_proxy_patch(request: Request, path: str):
    check_auth(request)
    raw = await request.body()
    body = json.loads(raw) if raw else {}
    return loop_json("/loop/" + path, method="PATCH", body=body)


@router.delete("/app/loop/{path:path}")
async def loop_proxy_delete(request: Request, path: str):
    check_auth(request)
    return loop_json("/loop/" + path, method="DELETE")

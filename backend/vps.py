# backend/vps.py
"""Big-task authorisation tickets.

A ticket is the only way anything is allowed to touch a server. Ask for one,
a human clicks allow, and it lives for a fixed window with a fixed number of
commands inside it. Nothing here knows where the server is or what runs on it.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request

from auth import check_auth
from db import db, now_iso
from sse import app_subs, broadcast

router = APIRouter()

VPS_TICKET_MINUTES = 30
VPS_CMD_LIMIT = 40

_vps_ready = {"done": False}


def init_vps_tickets() -> None:
    if _vps_ready["done"]:
        return
    with db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS vps_tickets (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                task    TEXT NOT NULL,
                state   TEXT NOT NULL,
                created TEXT NOT NULL,
                expires TEXT,
                used    INTEGER NOT NULL DEFAULT 0,
                note    TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.commit()
    _vps_ready["done"] = True


def vps_ticket_lookup(task: str, spend: bool = False) -> dict:
    init_vps_tickets()
    task = (task or "").strip()
    now = datetime.now(timezone.utc).isoformat()
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM vps_tickets WHERE task = ? AND state = 'allowed' ORDER BY id DESC LIMIT 1",
            (task,),
        ).fetchone()
        if not row:
            return {"ok": False, "state": "none", "task": task}
        if row["expires"] and row["expires"] < now:
            conn.execute("UPDATE vps_tickets SET state = 'expired' WHERE id = ?", (row["id"],))
            conn.commit()
            return {"ok": False, "state": "expired", "id": row["id"], "task": task}
        if row["used"] >= VPS_CMD_LIMIT:
            conn.execute("UPDATE vps_tickets SET state = 'exhausted' WHERE id = ?", (row["id"],))
            conn.commit()
            return {"ok": False, "state": "exhausted", "id": row["id"], "task": task}
        used = row["used"]
        if spend:
            conn.execute("UPDATE vps_tickets SET used = used + 1 WHERE id = ?", (row["id"],))
            conn.commit()
            used += 1
    return {"ok": True, "state": "allowed", "id": row["id"], "task": task,
            "left": VPS_CMD_LIMIT - used, "expires": row["expires"]}


@router.get("/vps/ticket")
async def vps_ticket(request: Request, task: str = "", spend: int = 0):
    check_auth(request)
    return vps_ticket_lookup(task, spend=bool(spend))


@router.post("/vps/ask")
async def vps_ask(request: Request):
    check_auth(request)
    body = await request.json()
    task = (body.get("task") or "").strip()[:80]
    note = (body.get("note") or "").strip()[:200]
    if not task:
        raise HTTPException(status_code=400, detail="task required")
    init_vps_tickets()
    live = vps_ticket_lookup(task)
    if live.get("ok"):
        return live
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM vps_tickets WHERE task = ? AND state = 'pending' ORDER BY id DESC LIMIT 1",
            (task,),
        ).fetchone()
        if row:
            tid = row["id"]
        else:
            cur = conn.execute(
                "INSERT INTO vps_tickets (task, state, created, note) VALUES (?, 'pending', ?, ?)",
                (task, now_iso(), note),
            )
            tid = cur.lastrowid
            conn.commit()
    await broadcast(app_subs, {"type": "vps_ask", "id": tid, "task": task, "note": note})
    return {"ok": False, "state": "pending", "id": tid, "task": task}


@router.post("/app/vps_ticket")
async def app_vps_ticket(request: Request):
    check_auth(request)
    body = await request.json()
    try:
        tid = int(body.get("id") or 0)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="id required")
    allow = bool(body.get("allow"))
    init_vps_tickets()
    with db() as conn:
        row = conn.execute("SELECT * FROM vps_tickets WHERE id = ?", (tid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="no such ticket")
        if row["state"] != "pending":
            return {"ok": False, "state": row["state"], "id": tid}
        if allow:
            exp = (datetime.now(timezone.utc) + timedelta(minutes=VPS_TICKET_MINUTES)).isoformat()
            conn.execute("UPDATE vps_tickets SET state = 'allowed', expires = ? WHERE id = ?", (exp, tid))
            state = "allowed"
        else:
            conn.execute("UPDATE vps_tickets SET state = 'denied' WHERE id = ?", (tid,))
            state = "denied"
        conn.commit()
    await broadcast(app_subs, {"type": "vps_ticket_result", "id": tid, "state": state})
    return {"ok": True, "state": state, "id": tid}


@router.get("/app/vps_pending")
async def app_vps_pending(request: Request):
    check_auth(request)
    init_vps_tickets()
    with db() as conn:
        rows = conn.execute(
            "SELECT id, task, note, created FROM vps_tickets WHERE state = 'pending' ORDER BY id DESC LIMIT 5"
        ).fetchall()
    return {"pending": [dict(r) for r in rows]}


@router.post("/vps/revoke")
async def vps_revoke(request: Request):
    check_auth(request)
    body = await request.json()
    task = (body.get("task") or "").strip()
    reason = (body.get("reason") or "").strip()[:200]
    init_vps_tickets()
    with db() as conn:
        if task:
            conn.execute("UPDATE vps_tickets SET state = 'revoked' WHERE task = ? AND state = 'allowed'", (task,))
        else:
            conn.execute("UPDATE vps_tickets SET state = 'revoked' WHERE state = 'allowed'")
        conn.commit()
    await broadcast(app_subs, {"type": "vps_note", "text": "VPS 授权已停：" + (reason or "没写原因")})
    return {"ok": True}

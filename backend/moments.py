# backend/moments.py
"""moments — the timeline: posts, comments, likes, and what is due a reply.

Everything about the feed lives here. Nothing else.
"""

import json
import random
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request

from auth import check_auth
from db import db, now_iso
from sse import app_subs, broadcast

router = APIRouter()


def moment_due(minutes_lo: int, minutes_hi: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=random.randint(minutes_lo, minutes_hi))).isoformat()


def moments_recent(limit: int = 20) -> list:
    with db() as conn:
        rows = conn.execute("SELECT * FROM moments ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["images"] = json.loads(d.get("images") or "[]")
            d["liked"] = bool(d["liked"])
            d["human_liked"] = bool(d["human_liked"])
            cs = conn.execute(
                "SELECT * FROM moment_comments WHERE moment_id = ? ORDER BY id ASC", (r["id"],)
            ).fetchall()
            d["comments"] = [dict(c) for c in cs]
            out.append(d)
    return out


@router.get("/app/moments")
async def app_moments_list(request: Request, limit: int = 20):
    check_auth(request)
    return {"entries": moments_recent(min(limit, 50))}


@router.post("/app/moments")
async def app_moments_post(request: Request):
    check_auth(request)
    body = await request.json()
    content = (body.get("content") or "").strip()
    images = body.get("images") if isinstance(body.get("images"), list) else []
    if not content and not images:
        raise HTTPException(status_code=400, detail="empty")
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO moments (author, content, images, reply_due_at, reply_status, created_at)"
            " VALUES ('human',?,?,?,'pending',?)",
            (content, json.dumps(images, ensure_ascii=False), moment_due(10, 20), now_iso()),
        )
        conn.commit()
        mid = cur.lastrowid
    await broadcast(app_subs, {"type": "moment_new", "id": mid})
    return {"ok": True, "id": mid}


_due_inflight: dict[int, float] = {}


def claim_due(mid: int) -> bool:
    """同一条动态只让一个消费者拿走。"""
    now = time.time()
    for k, t in list(_due_inflight.items()):
        if now - t > 300:
            _due_inflight.pop(k, None)
    if mid in _due_inflight:
        return False
    _due_inflight[mid] = now
    return True


@router.post("/app/moment_ai")
async def app_moment_ai(request: Request):
    """AI 自己发一条动态，一天五条以内。"""
    check_auth(request)
    body = await request.json()
    content = (body.get("content") or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="empty content")
    images = body.get("images") if isinstance(body.get("images"), list) else []
    note = str(body.get("context_note") or "")
    day_start = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00+00:00")
    with db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM moments WHERE author = 'ai' AND created_at >= ?",
            (day_start,),
        ).fetchone()
        if row and row[0] >= 5:
            raise HTTPException(status_code=429, detail="今天发得够多了")
        cur = conn.execute(
            "INSERT INTO moments (author, content, context_note, images, reply_status, created_at)"
            " VALUES ('ai', ?, ?, ?, 'done', ?)",
            (content, note, json.dumps(images, ensure_ascii=False), now_iso()),
        )
        conn.commit()
        mid = cur.lastrowid
    await broadcast(app_subs, {"type": "moment_new", "id": mid})
    return {"ok": True, "id": mid}


@router.post("/app/moments/{mid}/comment")
async def app_moment_comment(mid: int, request: Request):
    check_auth(request)
    body = await request.json()
    content = (body.get("content") or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="empty")
    with db() as conn:
        conn.execute(
            "INSERT INTO moment_comments (moment_id, author, content, reply_due_at, reply_status, created_at)"
            " VALUES (?, 'human', ?, ?, 'pending', ?)",
            (mid, content, moment_due(3, 8), now_iso()),
        )
        conn.commit()
    await broadcast(app_subs, {"type": "moment_comment", "id": mid})
    return {"ok": True}


@router.get("/app/comment_due")
async def app_comment_due(request: Request, limit: int = 2):
    check_auth(request)
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM moment_comments WHERE author = 'human'"
            " AND reply_status = 'pending' AND reply_due_at <= ?"
            " ORDER BY id ASC LIMIT ?",
            (now_iso(), limit),
        ).fetchall()
    return {"entries": [dict(r) for r in rows if claim_due(1000000 + r["id"])]}


@router.post("/app/comment_reply")
async def app_comment_reply(request: Request):
    check_auth(request)
    body = await request.json()
    cid = int(body.get("id") or 0)
    content = (body.get("content") or "").strip()
    if not cid or not content:
        raise HTTPException(status_code=400, detail="bad request")
    with db() as conn:
        row = conn.execute("SELECT moment_id FROM moment_comments WHERE id = ?", (cid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="not found")
        conn.execute(
            "INSERT INTO moment_comments (moment_id, author, content, reply_due_at, reply_status, reply_to, created_at)"
            " VALUES (?, 'ai', ?, ?, 'none', ?, ?)",
            (row["moment_id"], content, now_iso(), cid, now_iso()),
        )
        conn.execute("UPDATE moment_comments SET reply_status = 'done' WHERE id = ?", (cid,))
        conn.commit()
    _due_inflight.pop(1000000 + cid, None)
    await broadcast(app_subs, {"type": "moment_comment", "id": row["moment_id"]})
    return {"ok": True}


@router.get("/app/moments/due")
async def app_moments_due(request: Request, limit: int = 3):
    check_auth(request)
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM moments WHERE reply_status = 'pending' AND reply_due_at <= ?"
            " ORDER BY id ASC LIMIT ?",
            (now_iso(), limit),
        ).fetchall()
    return {"entries": [dict(r) for r in rows if claim_due(r["id"])]}


@router.post("/app/moments/{mid}/reply")
async def app_moment_reply(mid: int, request: Request):
    check_auth(request)
    body = await request.json()
    liked = 1 if body.get("liked") else 0
    content = (body.get("content") or "").strip()
    with db() as conn:
        conn.execute(
            "UPDATE moments SET liked = ?, reply_content = ?,"
            " image_description = COALESCE(?, image_description),"
            " replied_at = ?, reply_status = 'done' WHERE id = ?",
            (liked, content, body.get("image_description") or None, now_iso(), mid),
        )
        conn.commit()
    _due_inflight.pop(mid, None)
    await broadcast(app_subs, {"type": "moment_replied", "id": mid})
    return {"ok": True}


@router.delete("/app/moments/{mid}")
async def app_moment_delete(mid: int, request: Request):
    check_auth(request)
    with db() as conn:
        conn.execute("DELETE FROM moments WHERE id = ?", (mid,))
        conn.execute("DELETE FROM moment_comments WHERE moment_id = ?", (mid,))
        conn.commit()
    await broadcast(app_subs, {"type": "moment_deleted", "id": mid})
    return {"ok": True}


@router.post("/app/moments/{mid}/like")
async def app_moment_like(mid: int, request: Request):
    check_auth(request)
    body = await request.json()
    liked = 1 if body.get("liked") else 0
    with db() as conn:
        conn.execute("UPDATE moments SET human_liked = ? WHERE id = ?", (liked, mid))
        conn.commit()
    return {"ok": True, "id": mid, "liked": bool(liked)}

# backend/auth.py
"""one shared Bearer secret on every endpoint (single user)."""

import hmac
import os

from fastapi import HTTPException, Request

from config import SECRET


def check_auth(request: Request) -> None:
    if os.environ.get("RELAY_NO_AUTH") == "1":
        return
    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else request.query_params.get("token")
    if not token or not hmac.compare_digest(token, SECRET):
        raise HTTPException(status_code=401, detail="unauthorized")

"""database — connection and table creation. Nothing else lives here."""

import sqlite3
from datetime import datetime, timezone

from config import DB_PATH, UPLOAD_DIR

CURRENT_SESSION = {"id": ""}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS sessions ("
            "id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', "
            "created TEXT NOT NULL, updated TEXT NOT NULL)"
        )
        conn.commit()
    with db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                ts        TEXT NOT NULL,
                direction TEXT NOT NULL,   -- 'in' (human -> AI) | 'out' (AI -> human)
                kind      TEXT NOT NULL,   -- 'user' | 'reply' | 'thinking' | 'voice' | 'call' | ...
                text      TEXT NOT NULL,
                meta      TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                endpoint TEXT PRIMARY KEY,
                p256dh   TEXT NOT NULL,
                auth     TEXT NOT NULL,
                ua       TEXT,
                created  TEXT NOT NULL,
                last_ok  TEXT
            )
            """
        )
        conn.commit()


def init_moments() -> None:
    """moments: posts + comment threads."""
    with db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS moments (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                author    TEXT NOT NULL DEFAULT 'human',
                content   TEXT NOT NULL DEFAULT '',
                context_note TEXT,
                image_description TEXT,
                images    TEXT NOT NULL DEFAULT '[]',
                reply_due_at TEXT,
                reply_status TEXT NOT NULL DEFAULT 'pending',
                liked     INTEGER NOT NULL DEFAULT 0,
                reply_content TEXT,
                replied_at TEXT,
                human_liked INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS moment_comments (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                moment_id INTEGER NOT NULL,
                author    TEXT NOT NULL,
                content   TEXT NOT NULL,
                reply_due_at TEXT,
                reply_status TEXT NOT NULL DEFAULT 'none',
                seen_at   TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        try:
            conn.execute("ALTER TABLE moment_comments ADD COLUMN reply_to INTEGER")
        except Exception:
            pass
        conn.commit()

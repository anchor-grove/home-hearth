"""settings — read from the environment.

No values are hard-coded here. Every name, secret, path and domain comes out of
env vars. See examples/.env.example for the full list.
"""

import os
from pathlib import Path

# --- identity -------------------------------------------------------------
AI_NAME = os.environ.get("RELAY_AI_NAME", "AI")
HUMAN_NAME = os.environ.get("RELAY_HUMAN_NAME", "human")

# --- core -----------------------------------------------------------------
SECRET = os.environ.get("RELAY_SECRET", "")
DB_PATH = os.environ.get("RELAY_DB", str(Path(__file__).parent / "relay.db"))
PORT = int(os.environ.get("RELAY_PORT", "3011"))
UPLOAD_DIR = Path(os.environ.get("RELAY_UPLOAD_DIR", str(Path(__file__).parent / "uploads")))
PUBLIC_PREFIX = os.environ.get("RELAY_PUBLIC_PREFIX", "/relay").rstrip("/")
APP_PATH = os.environ.get("RELAY_APP_PATH", "/")  # where a push-notification tap opens the PWA
ALLOW_ORIGINS = [
    o.strip() for o in os.environ.get(
        "RELAY_ALLOW_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080"
    ).split(",") if o.strip()
]
MAX_UPLOAD_BYTES = int(os.environ.get("RELAY_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
VOICE_MAX_BYTES = int(os.environ.get("RELAY_VOICE_MAX_BYTES", str(8 * 1024 * 1024)))
VOICE_TRANSCRIBE_CMD = os.environ.get("RELAY_VOICE_TRANSCRIBE_CMD", "")

# --- optional TTS (leave keys blank to disable spoken replies) -----------
TTS_API_BASE = os.environ.get("TTS_API_BASE", "")
TTS_API_KEY = os.environ.get("TTS_API_KEY", "")
TTS_GROUP_ID = os.environ.get("TTS_GROUP_ID", "")
TTS_MODEL = os.environ.get("TTS_MODEL", "")
TTS_VOICE_DEFAULT = os.environ.get("TTS_VOICE_DEFAULT", "")
TTS_TIMEOUT = float(os.environ.get("TTS_TIMEOUT", "30"))

# --- Web Push (VAPID, optional) -------------------------------------------
VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "")
VAPID_PRIVATE_PEM = os.environ.get("VAPID_PRIVATE_PEM", "")  # path OR inline PEM text
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:admin@example.com")
PUSH_PREVIEW_CHARS = int(os.environ.get("RELAY_PUSH_PREVIEW_CHARS", "120"))

# --- presence tuning (seconds) --------------------------------------------
PRESENCE_ONLINE_SEC = int(os.environ.get("RELAY_PRESENCE_ONLINE_SEC", "180"))
PRESENCE_RECENT_SEC = int(os.environ.get("RELAY_PRESENCE_RECENT_SEC", "1800"))

# --- optional server-side API loop ----------------------------------------
BRAIN_FILE = Path(os.environ.get("RELAY_BRAIN_FILE", str(Path(__file__).parent / "brain_target")))
LOOP_INGEST_URL = os.environ.get("RELAY_LOOP_INGEST_URL", "http://127.0.0.1:3020/loop/ingest")
STREAM_DRAFT_TTL = int(os.environ.get("RELAY_STREAM_DRAFT_TTL", "600"))

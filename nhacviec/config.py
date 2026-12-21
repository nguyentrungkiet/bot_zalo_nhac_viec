"""Cấu hình đọc từ biến môi trường (đặt trong Vercel > Settings > Environment Variables)."""

import os
from zoneinfo import ZoneInfo


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


ZALO_BOT_TOKEN = _env("ZALO_BOT_TOKEN")
ZALO_WEBHOOK_SECRET = _env("ZALO_WEBHOOK_SECRET")
OWNER_CHAT_ID = _env("OWNER_CHAT_ID")
CRON_SECRET = _env("CRON_SECRET")

# Nhà cung cấp AI để hiểu câu: "openai" (mặc định) hoặc "anthropic".
AI_PROVIDER = _env("AI_PROVIDER", "openai").lower()
OPENAI_MODEL = _env("OPENAI_MODEL", "gpt-6-luna")
ANTHROPIC_MODEL = _env("ANTHROPIC_MODEL", "claude-opus-5-5")

TZ = ZoneInfo(_env("TIMEZONE", "Asia/Ho_Chi_Minh"))

# Mức nhắc mặc định, tính bằng phút trước hạn: 1440 = 1 ngày, 60 = 1 giờ.
DEFAULT_REMIND_MINUTES = [
    int(x) for x in _env("DEFAULT_REMIND_MINUTES", "1440,60").split(",") if x.strip()
]

# Giờ yên tĩnh: không gửi nhắc từ QUIET_START giờ đến QUIET_END giờ.
QUIET_START = int(_env("QUIET_START", "21"))
QUIET_END = int(_env("QUIET_END", "5"))

# Upstash Redis: Vercel Marketplace đặt KV_REST_API_*, Upstash đặt UPSTASH_REDIS_REST_*.
REDIS_URL = _env("KV_REST_API_URL") or _env("UPSTASH_REDIS_REST_URL")
REDIS_TOKEN = _env("KV_REST_API_TOKEN") or _env("UPSTASH_REDIS_REST_TOKEN")

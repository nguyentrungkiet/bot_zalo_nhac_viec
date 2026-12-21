"""Lưu toàn bộ dữ liệu của một người dùng trong một khoá JSON trên Upstash Redis.

Bot chỉ phục vụ một người với vài chục việc, nên một khoá là đủ và mỗi lần chạy
chỉ tốn 1 lệnh đọc + 1 lệnh ghi.
"""

import json

from . import config

KEY = "nhacviec:state"


def empty_state() -> dict:
    return {"seq": 0, "tasks": {}, "seen": []}


class MemoryRedis:
    """Thay thế Redis khi chạy kiểm thử hoặc chạy thử trên máy."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    def get(self, key: str):
        return self.data.get(key)

    def set(self, key: str, value: str):
        self.data[key] = value
        return True


_client = None


def backend() -> str:
    """"upstash", "redis" hoặc "memory". "memory" nghĩa là dữ liệu mất khi Vercel khởi động lại."""
    if config.REST_URL and config.REST_TOKEN:
        return "upstash"
    if config.TCP_URL:
        return "redis"
    return "memory"


def client():
    global _client
    if _client is None:
        kind = backend()
        if kind == "upstash":
            from upstash_redis import Redis

            _client = Redis(url=config.REST_URL, token=config.REST_TOKEN)
        elif kind == "redis":
            import redis

            _client = redis.Redis.from_url(config.TCP_URL, decode_responses=True, socket_timeout=10)
        else:
            _client = MemoryRedis()
    return _client


def load() -> dict:
    raw = client().get(KEY)
    if not raw:
        return empty_state()
    state = json.loads(raw)
    for k, v in empty_state().items():
        state.setdefault(k, v)
    return state


def save(state: dict) -> None:
    state["seen"] = state.get("seen", [])[-50:]
    client().set(KEY, json.dumps(state, ensure_ascii=False))


def already_seen(state: dict, event_id: str) -> bool:
    """Chống xử lý trùng khi Zalo hoặc Vercel gửi lại cùng một sự kiện."""
    if not event_id:
        return False
    if event_id in state["seen"]:
        return True
    state["seen"].append(event_id)
    return False

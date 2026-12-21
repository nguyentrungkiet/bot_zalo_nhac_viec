"""Gọi Zalo Bot API (https://bot.zaloplatforms.com/docs/)."""

import httpx

from . import config

API = "https://bot-api.zaloplatforms.com/bot{token}/{method}"
MAX_LEN = 2000  # giới hạn ký tự của sendMessage


def call(method: str, payload: dict | None = None) -> dict:
    url = API.format(token=config.ZALO_BOT_TOKEN, method=method)
    resp = httpx.post(url, json=payload or {}, timeout=20)
    resp.raise_for_status()
    return resp.json()


def split_text(text: str, limit: int = MAX_LEN) -> list[str]:
    """Cắt tin dài thành nhiều tin, ưu tiên cắt ở dòng mới."""
    parts: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut <= 0:
            cut = limit
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        parts.append(text)
    return parts


def send_message(chat_id: str, text: str) -> None:
    for part in split_text(text):
        call("sendMessage", {"chat_id": chat_id, "text": part})

"""Nhắc thư Gmail mới qua Zalo.

Một Google Apps Script chạy trong tài khoản Gmail của chủ bot (scripts/gmail_apps_script.js)
lọc thư, rồi chỉ gửi mã thư, người gửi, tiêu đề và giờ nhận tới /api/gmail. Bot không giữ
khóa Gmail nào và không lưu tiêu đề thư, chỉ lưu mã thư đã nhắc để chống trùng.
"""

import re
from datetime import datetime

from . import config

MAX_EMAILS = 50
MAX_LINES = 10
SUBJECT_MAX = 150
SEEN_KEEP = 300


def _clean(value, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def sender_name(raw: str) -> str:
    """"Nguyễn Văn A <a@x.vn>" → "Nguyễn Văn A"; chỉ có địa chỉ thì giữ địa chỉ."""
    raw = _clean(raw, 200)
    m = re.match(r'^\s*"?([^"<]*?)"?\s*<([^>]+)>\s*$', raw)
    if m:
        return m.group(1).strip() or m.group(2).strip()
    return raw or "(không rõ người gửi)"


def is_skipped(subject: str) -> bool:
    low = subject.lower()
    return any(word in low for word in config.GMAIL_SKIP)


def normalize(payload) -> list[dict]:
    """Lấy danh sách thư hợp lệ từ dữ liệu Apps Script gửi lên."""
    items = payload.get("emails") if isinstance(payload, dict) else None
    out = []
    for e in (items or [])[:MAX_EMAILS]:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        out.append({
            "id": _clean(e["id"], 100),
            "from": sender_name(e.get("from", "")),
            "subject": _clean(e.get("subject"), SUBJECT_MAX) or "(không có tiêu đề)",
            "date": _clean(e.get("date"), 40),
        })
    return out


def _hhmm(iso: str, ref: datetime) -> str:
    try:
        d = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(config.TZ)
    except ValueError:
        return ""
    return d.strftime("%H:%M") if d.date() == ref.date() else d.strftime("%H:%M %d/%m")


def fmt(emails: list[dict], ref: datetime) -> str:
    lines = [f"📧 Thư mới ({len(emails)}):"]
    for e in emails[:MAX_LINES]:
        at = _hhmm(e["date"], ref)
        lines.append(f"• {e['from']}: {e['subject']}" + (f" ({at})" if at else ""))
    if len(emails) > MAX_LINES:
        lines.append(f"… và {len(emails) - MAX_LINES} thư nữa trong Gmail.")
    return "\n".join(lines)


def process(state: dict, emails: list[dict], ref: datetime) -> tuple[list[str], str]:
    """Trả về (mã thư đã nhận xử lý, nội dung tin Zalo hoặc "" nếu không cần gửi).

    Thư đã nhắc, thư mã OTP và thư khi đang tắt nhắc Gmail đều được nhận nhưng không gửi.
    """
    seen = state.setdefault("gmail_seen", [])
    fresh = [e for e in emails if e["id"] not in seen]
    accepted = [e["id"] for e in emails]
    seen.extend(e["id"] for e in fresh)
    state["gmail_seen"] = seen[-SEEN_KEEP:]
    if state.get("gmail_muted"):
        return accepted, ""
    show = [e for e in fresh if not is_skipped(e["subject"])]
    return accepted, fmt(show, ref) if show else ""


def set_muted(state: dict, muted: bool) -> str:
    state["gmail_muted"] = muted
    if muted:
        return "🔕 Đã tắt nhắc Gmail. Bật lại: \"bật gmail\"."
    return "🔔 Đã bật nhắc Gmail."

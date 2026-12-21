"""Đồng bộ việc sang Google Calendar.

Apps Script trong tài khoản Google của chủ bot (scripts/calendar_apps_script.js) đọc danh sách việc
từ GET /api/calendar và tự tạo, sửa, xoá sự kiện trong một lịch riêng "Nhắc việc Zalo".
Bot không giữ khoá Google nào.
"""

from datetime import datetime, timedelta

from . import tasks

REPORT_MAX = 6000


def feed(state: dict, ref: datetime, past_days: int = 7) -> dict:
    """Các việc đang mở (việc lặp lại: lần kế tiếp) để hiện trên Calendar."""
    since = ref - timedelta(days=past_days)
    items = []
    for t in sorted(tasks.open_tasks(state), key=tasks.due_of):
        due = tasks.due_of(t)
        if due < since:
            continue
        items.append({
            "id": t["id"],
            "title": f"#{t['id']} {t['title']}",
            "all_day": not t["has_time"],
            "date": due.date().isoformat(),
            "start": due.isoformat(),
            "repeat": tasks.repeat_label(t.get("repeat")),
        })
    return {"tasks": items, "generated": ref.isoformat()}


def report_text(payload) -> str:
    """Tin Zalo từ báo cáo của Apps Script (danh sách xem trước khi xoá, kết quả xoá)."""
    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str) or not text.strip():
        return ""
    text = text.strip()
    return text if len(text) <= REPORT_MAX else text[: REPORT_MAX - 1] + "…"

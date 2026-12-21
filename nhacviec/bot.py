"""Xử lý tin nhắn đến và các lần chạy theo lịch."""

import logging
from datetime import date, datetime, time

from . import config, gmail, lichct, notes, parser, stats, store, tasks, usage, zalo

log = logging.getLogger("nhacviec")


def _date(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


def _time(s: str | None) -> time | None:
    try:
        return time.fromisoformat(s) if s else None
    except ValueError:
        return None


def apply(parsed: dict, state: dict, ref: datetime, client=None) -> str:
    """Thực hiện ý định đã phân tích, trả về câu trả lời cho người dùng."""
    action = parsed.get("action")
    today = ref.date()

    if action == "add":
        added = []
        for item in parsed.get("tasks", []):
            day = _date(item.get("date"))
            if not day or not item.get("title"):
                continue
            t = tasks.add_task(state, item["title"], day, _time(item.get("time")),
                               item.get("remind_before_minutes") or None, ref, item.get("repeat"))
            added.append(t)
        if not added:
            return "Mình chưa rõ ngày của việc này. Bạn ghi thêm ngày giúp mình nhé, ví dụ \"họp 9h sáng mai\"."
        lines = ["Đã lưu:"]
        for t in added:
            lines.append("• " + tasks.fmt_task(t, today))
            if t["reminders"]:
                lines.append("  Nhắc: " + ", ".join(r["label"] for r in t["reminders"]))
        lines.append("Sai thì nhắn \"xoá <số>\" hoặc \"dời việc <số> sang ...\".")
        return "\n".join(lines)

    if action == "list":
        return tasks.fmt_list(state, parsed.get("list_range") or "all", ref)

    ids = parsed.get("task_ids") or []
    if action == "snooze":
        return _snooze(state, ids, parsed.get("snooze_minutes") or 30, ref)

    if action in ("done", "delete", "reschedule") and not ids:
        return "Bạn nói rõ số thứ tự của việc giúp mình nhé (xem bằng lệnh \"ds\")."

    if action == "done":
        done = tasks.mark_done(state, ids, ref)
        if not done:
            return "Không tìm thấy việc đang mở với số đó."
        left = len(tasks.select(state, "today", ref))
        msg = "👍 Đã xong: " + "; ".join(f"#{t['id']} {t['title']}" for t in done)
        for t in done:
            if t.get("repeat"):
                msg += f"\n🔁 Lần tới của #{t['id']}: {tasks.when_label(t, today)}"
        return msg + (f"\nHôm nay còn {left} việc." if left else "\nHôm nay không còn việc nào. Tuyệt!")

    if action == "delete":
        gone = tasks.delete(state, ids)
        if not gone:
            return "Không tìm thấy việc với số đó."
        return "🗑 Đã xoá: " + "; ".join(f"#{t['id']} {t['title']}" for t in gone)

    if action == "reschedule":
        new_day, new_time = _date(parsed.get("new_date")), _time(parsed.get("new_time"))
        if not new_day and not new_time:
            return "Bạn muốn dời sang ngày giờ nào?"
        lines = []
        for i in ids:
            t = state["tasks"].get(str(i))
            if t:
                tasks.reschedule(t, new_day, new_time, keep_time=new_time is None, ref=ref)
                lines.append("• " + tasks.fmt_task(t, today))
        return ("Đã dời:\n" + "\n".join(lines)) if lines else "Không tìm thấy việc với số đó."

    if action == "help":
        return parser.HELP

    if action == "cost":
        return usage.report(state, ref)

    if action == "note":
        text = (parsed.get("note_text") or "").strip()
        if not text:
            return "Bạn muốn ghi chú gì? Ví dụ: ghi chú: mua mực in"
        n = notes.add(state, text, ref)
        return f"📝 Đã ghi chú [{n['id']}]: {n['text']}\nXem tất cả: \"ghi chú\""

    if action == "notes":
        return notes.fmt_list(state)

    if action == "delete_note":
        gone = notes.delete(state, ids)
        return ("🗑 Đã xoá ghi chú: " + "; ".join(f"[{n['id']}] {n['text']}" for n in gone)) if gone \
            else "Không tìm thấy ghi chú với số đó."

    if action == "week":
        return tasks.week_text(state, ref, usage.week_line(state, ref))

    if action == "month":
        return stats.month_text(state, ref, ref.year, ref.month)

    if action == "last_month":
        return stats.month_text(state, ref, *stats.previous_month(ref))

    if action == "lichct":
        try:
            news = lichct.sync(state, ref, client)
        except Exception:
            log.exception("Lỗi đọc lịch công tác")
            news = "Mình chưa đọc được trang lịch công tác lúc này, sẽ thử lại vào lần kiểm tra sau."
        return (news + "\n\n" if news else "Không có lịch công tác mới.\n") + lichct.upcoming(state, ref)

    if action in ("gmail_off", "gmail_on"):
        return gmail.set_muted(state, action == "gmail_off")

    return parsed.get("reply") or parser.HELP


def _snooze(state: dict, ids: list[int], minutes: int, ref: datetime) -> str:
    ids = ids or ([state["last_reminded"]] if state.get("last_reminded") else [])
    if not ids:
        return "Bạn muốn hoãn việc số mấy? Ví dụ: \"hoãn 3 1 tiếng\"."
    lines = []
    for i in ids:
        t = state["tasks"].get(str(i))
        if not t:
            lines.append(f"Không tìm thấy việc #{i}.")
        elif t["done"]:
            lines.append(f"Việc #{i} đã xong rồi.")
        else:
            at = tasks.snooze(t, minutes, ref)
            when = at.strftime("%H:%M") if at.date() == ref.date() else at.strftime("%H:%M %d/%m")
            note = " (sau 5:00 vì đang giờ yên tĩnh)" if tasks.is_quiet(at) else ""
            lines.append(f"😴 Đã hoãn #{i} {t['title']}. Nhắc lại lúc {when}{note}.")
    return "\n".join(lines)


def handle_update(update: dict, client=None) -> None:
    """Xử lý một sự kiện webhook của Zalo Bot."""
    msg = update.get("message") or {}
    chat_id = str((msg.get("chat") or {}).get("id") or "")
    if not chat_id:
        return
    if config.OWNER_CHAT_ID and chat_id != config.OWNER_CHAT_ID:
        log.info("Bỏ qua tin từ người lạ %s", chat_id)
        return
    if not config.OWNER_CHAT_ID:
        zalo.send_message(chat_id, f"Mã chat của bạn là {chat_id}. Hãy đặt biến OWNER_CHAT_ID = {chat_id} trên Vercel rồi triển khai lại.")
        return

    state = store.load()
    if store.already_seen(state, "msg:" + str(msg.get("message_id", ""))):
        return
    text = (msg.get("text") or "").strip()
    if update.get("event_name") != "message.text.received" or not text:
        reply = "Hiện mình chỉ hiểu tin nhắn chữ. Bạn gõ việc cần nhớ giúp mình nhé."
    else:
        ref = tasks.now()
        try:
            reply = apply(parser.parse(text, state, ref, client), state, ref, client)
        except Exception:
            log.exception("Lỗi khi xử lý tin nhắn")
            reply = "Mình gặp lỗi khi hiểu tin này. Bạn thử lại sau ít phút, hoặc dùng lệnh ngắn như \"ds\", \"xong 3\"."
    store.save(state)
    zalo.send_message(chat_id, reply)


def run_tick(ref: datetime | None = None) -> int:
    """Gửi các lần nhắc tới hạn. Trả về số tin đã gửi."""
    ref = ref or tasks.now()
    if not config.OWNER_CHAT_ID:
        return 0
    if tasks.is_quiet(ref):
        state = store.load()
        tasks.roll_recurring(state, ref)
        store.save(state)
        return 0
    state = store.load()
    sent = 0
    for task, rem in tasks.due_reminders(state, ref):
        zalo.send_message(config.OWNER_CHAT_ID, tasks.fmt_reminder(task, rem, ref))
        rem["sent"] = True
        state["last_reminded"] = task["id"]
        sent += 1
    tasks.expire_auto(state, ref)
    late = tasks.overdue_alerts(state, ref)
    if late:
        zalo.send_message(config.OWNER_CHAT_ID, tasks.fmt_overdue(late, ref))
        state["last_reminded"] = late[-1]["id"]
        sent += 1
    tasks.roll_recurring(state, ref)
    tasks.cleanup(state, ref)
    store.save(state)
    return sent


def run_once(kind: str, execution_id: str, ref: datetime | None = None) -> bool:
    """Tóm tắt sáng ("morning"), nhắc 2 giờ/lần ("nag") hoặc tổng kết tuần ("week").
    Mỗi lần chạy chỉ gửi một tin."""
    ref = ref or tasks.now()
    if not config.OWNER_CHAT_ID:
        return False
    state = store.load()
    if store.already_seen(state, f"{kind}:{execution_id}"):
        return False
    tasks.roll_recurring(state, ref)
    tasks.expire_auto(state, ref)
    if kind == "week":
        text = tasks.week_text(state, ref, usage.week_line(state, ref))
    elif kind == "month":
        text = stats.month_text(state, ref, *stats.previous_month(ref))
    elif kind == "morning":
        text = tasks.morning_text(state, ref)
        cost = usage.yesterday_line(state, ref)
        if cost:
            text += "\n" + cost
    else:
        text = tasks.nag_text(state, ref)
    store.save(state)
    if text:
        zalo.send_message(config.OWNER_CHAT_ID, text)
    return bool(text)


def handle_gmail(payload, ref: datetime | None = None) -> dict:
    """Nhận thư mới từ Apps Script. Trong giờ yên tĩnh không nhận để Apps Script gửi lại
    sau 5 giờ sáng; ngoài giờ đó gửi một tin Zalo gộp các thư chưa nhắc."""
    ref = ref or tasks.now()
    emails = gmail.normalize(payload)
    if not config.OWNER_CHAT_ID or not emails:
        return {"accepted": [], "sent": False}
    if tasks.is_quiet(ref):
        return {"accepted": [], "sent": False, "deferred": True}
    state = store.load()
    accepted, text = gmail.process(state, emails, ref)
    store.save(state)
    if text:
        zalo.send_message(config.OWNER_CHAT_ID, text)
    return {"accepted": accepted, "sent": bool(text)}


def run_lichct(execution_id: str, ref: datetime | None = None, client=None) -> bool:
    """Đọc lịch công tác theo lịch (6:00 và 17:00). Chỉ nhắn khi có lịch mới hoặc thay đổi."""
    ref = ref or tasks.now()
    if not config.OWNER_CHAT_ID:
        return False
    state = store.load()
    if store.already_seen(state, f"lichct:{execution_id}"):
        return False
    try:
        text = lichct.sync(state, ref, client)
    except Exception:
        log.exception("Lỗi đọc lịch công tác")
        text = ""
    store.save(state)
    if text:
        zalo.send_message(config.OWNER_CHAT_ID, text)
    return bool(text)

"""Việc, lịch nhắc và cách hiển thị. Không gọi mạng, nên dễ kiểm thử."""

import calendar
from datetime import date, datetime, time, timedelta

from . import config

WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]

# Việc chỉ có ngày, không có giờ: coi hạn là cuối ngày, nhắc trước 1 ngày lúc 20:00.
DATE_ONLY_DUE = time(23, 59)
DATE_ONLY_EVE = time(20, 0)


def now() -> datetime:
    return datetime.now(config.TZ)


def day_label(d: date, today: date) -> str:
    if d == today:
        prefix = "hôm nay, "
    elif d == today + timedelta(days=1):
        prefix = "mai, "
    else:
        prefix = ""
    return f"{prefix}{WEEKDAYS[d.weekday()]} {d.day:02d}/{d.month:02d}"


def offset_label(minutes: int) -> str:
    if minutes == 0:
        return "đến giờ"
    if minutes % 1440 == 0:
        return f"trước {minutes // 1440} ngày"
    if minutes % 60 == 0:
        return f"trước {minutes // 60} giờ"
    return f"trước {minutes} phút"


def due_of(task: dict) -> datetime:
    return datetime.fromisoformat(task["due"])


def build_reminders(due: datetime, has_time: bool, minutes: list[int], ref: datetime) -> list[dict]:
    """Tạo các lần nhắc còn ở tương lai."""
    out = []
    if has_time:
        for m in sorted(set(minutes), reverse=True):
            at = due - timedelta(minutes=m)
            if at > ref:
                out.append({"at": at.isoformat(), "label": offset_label(m), "sent": False})
    else:
        eve = datetime.combine(due.date() - timedelta(days=1), DATE_ONLY_EVE, config.TZ)
        if eve > ref:
            out.append({"at": eve.isoformat(), "label": "trước 1 ngày", "sent": False})
    return out


SHORT_DAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]


def normalize_repeat(rep: dict | None) -> dict | None:
    """Lặp lại: {"freq": "weekdays", "weekdays": [0..6]} (thứ Hai = 0, rỗng = mỗi ngày)
    hoặc {"freq": "monthly", "monthday": 1..31}. Trả None nếu không lặp."""
    if not rep or rep.get("freq") in (None, "none"):
        return None
    if rep["freq"] == "monthly":
        md = rep.get("monthday")
        return {"freq": "monthly", "monthday": min(max(int(md), 1), 31)} if md else None
    days = sorted({int(d) for d in rep.get("weekdays") or [] if 0 <= int(d) <= 6})
    return {"freq": "weekdays", "weekdays": days or list(range(7))}


def matches(rep: dict, d: date) -> bool:
    if rep["freq"] == "monthly":
        last = calendar.monthrange(d.year, d.month)[1]
        return d.day == min(rep["monthday"], last)
    return d.weekday() in rep["weekdays"]


def next_occurrence(rep: dict, at: time, after: datetime) -> datetime:
    """Lần lặp đầu tiên sau thời điểm `after`."""
    d = after.date()
    for _ in range(400):
        cand = datetime.combine(d, at, config.TZ)
        if cand > after and matches(rep, d):
            return cand
        d += timedelta(days=1)
    raise ValueError("Không tìm được lần lặp tiếp theo")


def repeat_label(rep: dict | None) -> str:
    if not rep:
        return ""
    if rep["freq"] == "monthly":
        return f"ngày {rep['monthday']} hằng tháng"
    days = rep["weekdays"]
    if len(days) == 7:
        return "hằng ngày"
    if len(days) >= 5:
        return "hằng ngày trừ " + ", ".join(SHORT_DAYS[d] for d in range(7) if d not in days)
    return "mỗi " + ", ".join(SHORT_DAYS[d] for d in days)


def add_task(state: dict, title: str, day: date, at: time | None,
             remind_minutes: list[int] | None, ref: datetime, repeat: dict | None = None) -> dict:
    state["seq"] += 1
    tid = state["seq"]
    repeat = normalize_repeat(repeat)
    if repeat and at is None:
        at = time(20, 0)
    has_time = at is not None
    due = datetime.combine(day, at if has_time else DATE_ONLY_DUE, config.TZ)
    if repeat and (due <= ref or not matches(repeat, day)):
        due = next_occurrence(repeat, at, ref)
    if remind_minutes:
        minutes = remind_minutes
    else:
        minutes = config.REPEAT_REMIND_MINUTES if repeat else config.DEFAULT_REMIND_MINUTES
    task = {
        "id": tid,
        "title": title.strip(),
        "due": due.isoformat(),
        "has_time": has_time,
        "remind_minutes": minutes,
        "reminders": build_reminders(due, has_time, minutes, ref),
        "done": False,
        "created": ref.isoformat(),
        "repeat": repeat,
        "history": [],
        "overdue_sent": False,
    }
    state["tasks"][str(tid)] = task
    return task


def reschedule(task: dict, day: date | None, at: time | None, keep_time: bool, ref: datetime) -> None:
    old = due_of(task)
    new_day = day or old.date()
    if at is not None:
        new_time, has_time = at, True
    elif keep_time and task["has_time"]:
        new_time, has_time = old.time().replace(tzinfo=None), True
    else:
        new_time, has_time = DATE_ONLY_DUE, False
    due = datetime.combine(new_day, new_time, config.TZ)
    task["due"] = due.isoformat()
    task["has_time"] = has_time
    task["reminders"] = build_reminders(due, has_time, task["remind_minutes"], ref)
    task["overdue_sent"] = False


def advance(task: dict, after: datetime, ref: datetime) -> None:
    """Chuyển việc lặp lại sang lần kế tiếp sau thời điểm `after`."""
    at = due_of(task).time().replace(tzinfo=None)
    due = next_occurrence(task["repeat"], at, after)
    task["due"] = due.isoformat()
    task["reminders"] = build_reminders(due, True, task["remind_minutes"], ref)
    task["overdue_sent"] = False


def open_tasks(state: dict) -> list[dict]:
    return sorted((t for t in state["tasks"].values() if not t["done"]), key=due_of)


def when_label(task: dict, today: date) -> str:
    due = due_of(task)
    when = day_label(due.date(), today)
    if task["has_time"]:
        when = f"{due:%H:%M} {when}"
    if task.get("repeat"):
        when += f", 🔁 {repeat_label(task['repeat'])}"
    return when


def fmt_task(task: dict, today: date) -> str:
    mark = "✅ " if task["done"] else ""
    return f"#{task['id']} {mark}{task['title']} ({when_label(task, today)})"


def select(state: dict, rng: str, ref: datetime) -> list[dict]:
    today = ref.date()
    items = open_tasks(state)
    if rng == "today":
        return [t for t in items if due_of(t).date() <= today]
    if rng == "tomorrow":
        return [t for t in items if due_of(t).date() == today + timedelta(days=1)]
    if rng == "week":
        return [t for t in items if due_of(t).date() <= today + timedelta(days=7)]
    if rng == "overdue":
        return [t for t in items if due_of(t) < ref]
    return items


RANGE_TITLES = {
    "today": "Việc hôm nay (kể cả quá hạn)",
    "tomorrow": "Việc ngày mai",
    "week": "Việc trong 7 ngày tới",
    "overdue": "Việc quá hạn",
    "all": "Tất cả việc chưa xong",
}


def fmt_list(state: dict, rng: str, ref: datetime) -> str:
    items = select(state, rng, ref)
    title = RANGE_TITLES.get(rng, RANGE_TITLES["all"])
    if not items:
        return f"{title}: không có việc nào."
    lines = [f"{title}:"]
    for t in items:
        late = " ⚠️ quá hạn" if due_of(t) < ref else ""
        lines.append("• " + fmt_task(t, ref.date()) + late)
    return "\n".join(lines)


def is_quiet(ref: datetime) -> bool:
    h = ref.hour
    if config.QUIET_START == config.QUIET_END:
        return False
    if config.QUIET_START > config.QUIET_END:
        return h >= config.QUIET_START or h < config.QUIET_END
    return config.QUIET_START <= h < config.QUIET_END


def due_reminders(state: dict, ref: datetime, lookahead_min: int = 7) -> list[tuple[dict, dict]]:
    """Các lần nhắc tới hạn (cho phép sớm vài phút vì lịch chạy mỗi 15 phút).

    Lần nhắc của việc đã xong hoặc đã qua hạn thì bỏ qua, vì tóm tắt sáng và
    nhắc 2 giờ/lần đã nhắc việc quá hạn.
    """
    limit = ref + timedelta(minutes=lookahead_min)
    out = []
    for task in state["tasks"].values():
        for r in task["reminders"]:
            if r["sent"] or datetime.fromisoformat(r["at"]) > limit:
                continue
            if task["done"] or (due_of(task) < ref and not r.get("snooze")):
                r["sent"] = True
                continue
            out.append((task, r))
    out.sort(key=lambda tr: tr[1]["at"])
    return out


def fmt_reminder(task: dict, rem: dict, ref: datetime) -> str:
    return (f"🔔 Nhắc việc ({rem['label']}):\n{fmt_task(task, ref.date())}\n"
            f"Xong thì nhắn: xong {task['id']}. Hoãn 30 phút: hoãn {task['id']}")


MAX_SNOOZE = 24 * 60


def snooze(task: dict, minutes: int, ref: datetime) -> datetime:
    """Thêm một lần nhắc lại sau `minutes` phút, kể cả khi việc đã quá hạn."""
    minutes = min(max(int(minutes), 1), MAX_SNOOZE)
    at = ref + timedelta(minutes=minutes)
    task["reminders"] = [r for r in task["reminders"] if not (r.get("snooze") and not r["sent"])]
    task["reminders"].append({"at": at.isoformat(), "label": "nhắc lại sau khi hoãn",
                              "sent": False, "snooze": True})
    return at


def morning_text(state: dict, ref: datetime) -> str:
    today = ref.date()
    head = f"☀️ Chào buổi sáng! {WEEKDAYS[today.weekday()]} {today:%d/%m}."
    todays = [t for t in open_tasks(state) if due_of(t).date() == today]
    late = [t for t in open_tasks(state) if due_of(t).date() < today]
    lines = [head]
    if todays:
        lines.append(f"Hôm nay có {len(todays)} việc:")
        lines += ["• " + fmt_task(t, today) for t in todays]
    else:
        lines.append("Hôm nay chưa có việc nào.")
    if late:
        lines.append(f"Còn {len(late)} việc quá hạn:")
        lines += ["• " + fmt_task(t, today) for t in late]
    return "\n".join(lines)


def nag_text(state: dict, ref: datetime) -> str | None:
    items = select(state, "today", ref)
    if not items:
        return None
    lines = [f"⏰ Còn {len(items)} việc hôm nay chưa xong:"]
    lines += ["• " + fmt_task(t, ref.date()) for t in items]
    lines.append("Xong việc nào thì nhắn: xong <số>")
    return "\n".join(lines)


def mark_done(state: dict, ids: list[int], ref: datetime) -> list[dict]:
    """Việc thường: đánh dấu xong. Việc lặp lại: ghi lần này đã xong, chuyển sang lần kế tiếp."""
    done = []
    for i in ids:
        t = state["tasks"].get(str(i))
        if not t or t["done"]:
            continue
        if t.get("repeat"):
            t.setdefault("history", []).append(ref.isoformat())
            t["history"] = t["history"][-60:]
            advance(t, max(due_of(t), ref), ref)
        else:
            t["done"] = True
            t["done_at"] = ref.isoformat()
        done.append(t)
    return done


def expire_auto(state: dict, ref: datetime) -> None:
    """Lịch tự thêm từ lịch công tác: qua giờ thì coi như xong, không báo quá hạn."""
    for t in open_tasks(state):
        if t.get("source") == "lichct" and due_of(t) < ref:
            t["done"] = True
            t["done_at"] = ref.isoformat()


def overdue_alerts(state: dict, ref: datetime) -> list[dict]:
    """Việc vừa quá hạn mà chưa báo: trả về danh sách và đánh dấu đã báo."""
    out = []
    for t in open_tasks(state):
        if due_of(t) < ref and not t.get("overdue_sent"):
            t["overdue_sent"] = True
            out.append(t)
    return out


def fmt_overdue(items: list[dict], ref: datetime) -> str:
    lines = ["⚠️ Đã quá hạn mà chưa xong:"]
    lines += ["• " + fmt_task(t, ref.date()) for t in items]
    lines.append("Xong thì nhắn \"xong <số>\", hoãn thì \"hoãn <số> 1 tiếng\", dời thì \"dời việc <số> sang ...\".")
    return "\n".join(lines)


def roll_recurring(state: dict, ref: datetime) -> None:
    """Việc lặp lại bỏ lỡ từ hôm trước: chuyển sang lần kế tiếp."""
    for t in open_tasks(state):
        if t.get("repeat") and due_of(t).date() < ref.date():
            advance(t, ref - timedelta(minutes=1), ref)


def _done_in(state: dict, start: datetime, end: datetime) -> list[tuple[str, str]]:
    """(thời điểm, tên việc) của các lần hoàn thành trong khoảng."""
    out = []
    for t in state["tasks"].values():
        stamps = list(t.get("history", []))
        if t["done"] and t.get("done_at"):
            stamps.append(t["done_at"])
        for st in stamps:
            if start <= datetime.fromisoformat(st) < end:
                out.append((st, t["title"]))
    return sorted(out)


def week_text(state: dict, ref: datetime, extra: str | None = None) -> str:
    today = ref.date()
    start_day = today - timedelta(days=6)
    start = datetime.combine(start_day, time(0, 0), config.TZ)
    done = _done_in(state, start, ref)
    late = [t for t in open_tasks(state) if due_of(t) < ref]
    end_next = datetime.combine(today + timedelta(days=8), time(0, 0), config.TZ)
    upcoming = [t for t in open_tasks(state) if ref <= due_of(t) < end_next]
    lines = [f"📅 Tổng kết tuần ({start_day:%d/%m} đến {today:%d/%m}):"]
    lines.append(f"✅ Đã xong {len(done)} lần:")
    counts: dict[str, int] = {}
    for _, title in done:
        counts[title] = counts.get(title, 0) + 1
    lines += [f"• {title}" + (f" (x{n})" if n > 1 else "") for title, n in list(counts.items())[:15]]
    if late:
        lines.append(f"⚠️ Còn {len(late)} việc quá hạn:")
        lines += ["• " + fmt_task(t, today) for t in late]
    else:
        lines.append("Không có việc quá hạn. Tốt lắm!")
    lines.append(f"🗓 7 ngày tới có {len(upcoming)} việc:")
    lines += ["• " + fmt_task(t, today) for t in upcoming[:20]]
    notes = state.get("notes", [])
    if notes:
        lines.append(f"📝 Đang có {len(notes)} ghi chú (nhắn \"ghi chú\" để xem).")
    if extra:
        lines.append(extra)
    return "\n".join(lines)


def delete(state: dict, ids: list[int]) -> list[dict]:
    return [t for i in ids if (t := state["tasks"].pop(str(i), None))]


def cleanup(state: dict, ref: datetime, keep_days: int = 40) -> None:
    """Xoá việc đã xong quá 40 ngày cho dữ liệu gọn (vẫn đủ cho thống kê tháng trước)."""
    cutoff = ref - timedelta(days=keep_days)
    for k in [k for k, t in state["tasks"].items()
              if t["done"] and not t.get("repeat")
              and datetime.fromisoformat(t.get("done_at", t["due"])) < cutoff]:
        del state["tasks"][k]

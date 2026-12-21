"""Việc, lịch nhắc và cách hiển thị. Không gọi mạng, nên dễ kiểm thử."""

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


def add_task(state: dict, title: str, day: date, at: time | None,
             remind_minutes: list[int] | None, ref: datetime) -> dict:
    state["seq"] += 1
    tid = state["seq"]
    has_time = at is not None
    due = datetime.combine(day, at if has_time else DATE_ONLY_DUE, config.TZ)
    minutes = remind_minutes if remind_minutes else config.DEFAULT_REMIND_MINUTES
    task = {
        "id": tid,
        "title": title.strip(),
        "due": due.isoformat(),
        "has_time": has_time,
        "remind_minutes": minutes,
        "reminders": build_reminders(due, has_time, minutes, ref),
        "done": False,
        "created": ref.isoformat(),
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


def open_tasks(state: dict) -> list[dict]:
    return sorted((t for t in state["tasks"].values() if not t["done"]), key=due_of)


def fmt_task(task: dict, today: date) -> str:
    due = due_of(task)
    when = day_label(due.date(), today)
    if task["has_time"]:
        when = f"{due:%H:%M} {when}"
    mark = "✅ " if task["done"] else ""
    return f"#{task['id']} {mark}{task['title']} ({when})"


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
            if task["done"] or due_of(task) < ref:
                r["sent"] = True
                continue
            out.append((task, r))
    out.sort(key=lambda tr: tr[1]["at"])
    return out


def fmt_reminder(task: dict, rem: dict, ref: datetime) -> str:
    return f"🔔 Nhắc việc ({rem['label']}):\n{fmt_task(task, ref.date())}\nXong thì nhắn: xong {task['id']}"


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
    done = []
    for i in ids:
        t = state["tasks"].get(str(i))
        if t and not t["done"]:
            t["done"] = True
            t["done_at"] = ref.isoformat()
            done.append(t)
    return done


def delete(state: dict, ids: list[int]) -> list[dict]:
    return [t for i in ids if (t := state["tasks"].pop(str(i), None))]


def cleanup(state: dict, ref: datetime, keep_days: int = 30) -> None:
    """Xoá việc đã xong quá 30 ngày cho dữ liệu gọn."""
    cutoff = ref - timedelta(days=keep_days)
    for k in [k for k, t in state["tasks"].items()
              if t["done"] and datetime.fromisoformat(t.get("done_at", t["due"])) < cutoff]:
        del state["tasks"][k]

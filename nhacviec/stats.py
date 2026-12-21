"""Thống kê hằng tháng."""

from datetime import date, datetime, time, timedelta

from . import config, tasks, usage


def month_range(year: int, month: int) -> tuple[datetime, datetime]:
    start = datetime(year, month, 1, tzinfo=config.TZ)
    nxt = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=config.TZ)
    return start, nxt


def previous_month(ref: datetime) -> tuple[int, int]:
    d = ref.date().replace(day=1) - timedelta(days=1)
    return d.year, d.month


def _in(iso: str | None, start: datetime, end: datetime) -> bool:
    return bool(iso) and start <= datetime.fromisoformat(iso) < end


def recurring_rate(task: dict, start: datetime, end: datetime) -> tuple[int, int]:
    """(số lần đã xong, số lần phải làm) của việc lặp lại trong khoảng."""
    at = tasks.due_of(task).timetz().replace(tzinfo=None)
    first = max(start.date(), datetime.fromisoformat(task["created"]).date())
    expected, d = 0, first
    while d < end.date() or (d == end.date() and datetime.combine(d, at, config.TZ) < end):
        if tasks.matches(task["repeat"], d) and start <= datetime.combine(d, at, config.TZ) < end:
            expected += 1
        d += timedelta(days=1)
    done = sum(1 for h in task.get("history", []) if _in(h, start, end))
    return done, max(expected, done)


def month_text(state: dict, ref: datetime, year: int, month: int) -> str:
    start, end = month_range(year, month)
    until = min(end, ref)
    title = f"📊 Thống kê tháng {month:02d}/{year}"
    if until < end:
        title += f" (đến {until:%d/%m})"
    lines = [title + ":"]

    completions = tasks._done_in(state, start, until)
    lines.append(f"✅ Hoàn thành {len(completions)} lần.")

    one_off = [t for t in state["tasks"].values()
               if not t.get("repeat") and t.get("source") != "lichct" and _in(t["due"], start, until)]
    if one_off:
        on_time = [t for t in one_off if t["done"] and t.get("done_at", t["due"]) <= t["due"]]
        late_done = [t for t in one_off if t["done"] and t not in on_time]
        still_open = [t for t in one_off if not t["done"]]
        rate = round(100 * len(on_time) / len(one_off))
        lines.append(f"🎯 {len(one_off)} việc đến hạn trong tháng: đúng hạn {len(on_time)}, "
                     f"xong trễ {len(late_done)}, chưa xong {len(still_open)}. Tỷ lệ đúng hạn {rate}%.")
        if still_open:
            lines.append("⚠️ Chưa xong:")
            lines += ["• " + tasks.fmt_task(t, ref.date()) for t in sorted(still_open, key=tasks.due_of)[:10]]

    rec = []
    for t in state["tasks"].values():
        if t.get("repeat"):
            done, expected = recurring_rate(t, start, until)
            if expected:
                rec.append(f"• {t['title']}: {done}/{expected} lần ({round(100 * done / expected)}%)")
    if rec:
        lines.append("🔁 Việc lặp lại:")
        lines += rec

    meetings = [t for t in state["tasks"].values() if t.get("source") == "lichct" and _in(t["due"], start, until)]
    if meetings:
        lines.append(f"📅 Lịch công tác có tên anh: {len(meetings)} lịch.")

    created = sum(1 for t in state["tasks"].values() if _in(t.get("created"), start, until))
    notes = sum(1 for n in state.get("notes", []) if _in(n.get("created"), start, until))
    lines.append(f"➕ Thêm mới {created} việc, {notes} ghi chú.")

    b = usage.month_stats(state, date(year, month, 1))
    if b["calls"]:
        lines.append(f"💰 Chi phí AI: {b['calls']} lần gọi, {usage.num(b['in'] + b['out'])} token, "
                     f"{usage.money(usage.cost_usd(b))}")
    return "\n".join(lines)

"""Thống kê token AI đã dùng và chi phí ước tính."""

import calendar
from datetime import date, datetime, timedelta

from . import config

KEEP_DAYS = 400


def _blank() -> dict:
    return {"in": 0, "out": 0, "calls": 0}


def _bucket(state: dict) -> dict:
    u = state.setdefault("usage", {})
    u.setdefault("days", {})
    u.setdefault("total", _blank())
    return u


def record(state: dict, ref: datetime, tokens_in: int, tokens_out: int) -> None:
    u = _bucket(state)
    day = u["days"].setdefault(ref.date().isoformat(), _blank())
    for b in (day, u["total"]):
        b["in"] += int(tokens_in or 0)
        b["out"] += int(tokens_out or 0)
        b["calls"] += 1
    cutoff = (ref.date() - timedelta(days=KEEP_DAYS)).isoformat()
    for k in [k for k in u["days"] if k < cutoff]:
        del u["days"][k]


def cost_usd(b: dict) -> float:
    return (b["in"] * config.PRICE_INPUT_PER_M + b["out"] * config.PRICE_OUTPUT_PER_M) / 1_000_000


def _sum(items) -> dict:
    out = _blank()
    for b in items:
        for k in out:
            out[k] += b[k]
    return out


def day_stats(state: dict, d: date) -> dict:
    return _bucket(state)["days"].get(d.isoformat(), _blank())


def month_stats(state: dict, d: date) -> dict:
    prefix = d.strftime("%Y-%m")
    return _sum(b for k, b in _bucket(state)["days"].items() if k.startswith(prefix))


def num(n: float) -> str:
    """Số kiểu Việt Nam: 12.345"""
    return f"{n:,.0f}".replace(",", ".")


def money(usd: float) -> str:
    return f"${usd:.4f} (~{num(usd * config.USD_VND)} đ)"


def line(label: str, b: dict) -> str:
    return (f"• {label}: {b['calls']} lần gọi, {num(b['in'])} token vào, "
            f"{num(b['out'])} token ra, {money(cost_usd(b))}")


def report(state: dict, ref: datetime) -> str:
    today = ref.date()
    month = month_stats(state, today)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    projected = cost_usd(month) / today.day * days_in_month
    model = config.ANTHROPIC_MODEL if config.AI_PROVIDER == "anthropic" else config.OPENAI_MODEL
    lines = [
        f"📊 Chi phí AI ({model}):",
        line("Hôm nay", day_stats(state, today)),
        line(f"Tháng {today.month}", month),
        line("Tổng từ đầu", _bucket(state)["total"]),
        f"Dự kiến cả tháng {today.month}: {money(projected)}",
        f"Giá tính: ${config.PRICE_INPUT_PER_M}/1 triệu token vào, ${config.PRICE_OUTPUT_PER_M}/1 triệu token ra, "
        f"1 USD = {num(config.USD_VND)} đ.",
        "Lệnh ngắn như \"ds\", \"xong 3\" không tốn token.",
    ]
    return "\n".join(lines)


def yesterday_line(state: dict, ref: datetime) -> str | None:
    b = day_stats(state, ref.date() - timedelta(days=1))
    if not b["calls"]:
        return None
    return f"Chi phí AI hôm qua: {num(b['in'] + b['out'])} token, {money(cost_usd(b))}"


def week_line(state: dict, ref: datetime) -> str | None:
    days = _bucket(state)["days"]
    keys = {(ref.date() - timedelta(days=i)).isoformat() for i in range(7)}
    b = _sum(v for k, v in days.items() if k in keys)
    if not b["calls"]:
        return None
    return f"💰 Chi phí AI tuần này: {num(b['in'] + b['out'])} token, {money(cost_usd(b))}"

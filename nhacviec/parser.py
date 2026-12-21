"""Hiểu tin nhắn tiếng Việt: lệnh ngắn xử lý ngay, câu tự nhiên nhờ AI (OpenAI hoặc Claude) tách thành JSON."""

import json
import re
from datetime import datetime

from . import config, tasks, usage

ACTIONS = ["add", "list", "done", "delete", "reschedule", "help", "cost", "chat"]
RANGES = ["today", "tomorrow", "week", "overdue", "all"]

NULLABLE_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}

SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ACTIONS},
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "date": {"type": "string", "description": "YYYY-MM-DD"},
                    "time": {**NULLABLE_STR, "description": "HH:MM 24 giờ, null nếu không nói giờ"},
                    "remind_before_minutes": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["title", "date", "time", "remind_before_minutes"],
                "additionalProperties": False,
            },
        },
        "task_ids": {"type": "array", "items": {"type": "integer"}},
        "new_date": {**NULLABLE_STR, "description": "YYYY-MM-DD"},
        "new_time": {**NULLABLE_STR, "description": "HH:MM"},
        "list_range": {"type": "string", "enum": RANGES},
        "reply": {"type": "string"},
    },
    "required": ["action", "tasks", "task_ids", "new_date", "new_time", "list_range", "reply"],
    "additionalProperties": False,
}

SYSTEM = """Bạn là bộ phân tích tin nhắn cho một bot nhắc việc trên Zalo. Người dùng là người Việt, \
gõ tiếng Việt tự nhiên, có thể viết tắt hoặc không dấu. Hãy chuyển tin nhắn thành JSON theo schema.

Chọn action:
- add: người dùng báo một hoặc nhiều việc, lịch họp, hạn chót cần nhớ. Mỗi việc một phần tử trong tasks.
- list: muốn xem danh sách việc. list_range: today, tomorrow, week, overdue hoặc all.
- done: báo đã xong việc. Ghi số thứ tự vào task_ids, đối chiếu với danh sách việc đang mở.
- delete: muốn xoá hoặc huỷ việc. Ghi task_ids.
- reschedule: muốn dời hoặc đổi giờ một việc. Ghi task_ids, new_date và/hoặc new_time.
- help: hỏi cách dùng bot.
- cost: hỏi về chi phí, số token, tiền AI đã tốn.
- chat: các tin khác. Khi đó viết reply ngắn, thân thiện bằng tiếng Việt.

Quy tắc ngày giờ:
- Tính theo thời điểm hiện tại được cho trong tin nhắn. "mai" là ngày mai, "mốt" là ngày kia, \
"thứ 6" là thứ Sáu gần nhất chưa qua, "thứ 6 tuần sau" là thứ Sáu của tuần kế tiếp, "cuối tuần" là thứ Bảy.
- "9h sáng" là 09:00, "2h chiều" là 14:00, "8h tối" là 20:00, "12h trưa" là 12:00. "9h" không nói buổi \
thì chọn giờ hợp lý nhất trong tương lai gần (họp, làm việc thường là ban ngày).
- Không nói ngày nhưng nói giờ: dùng hôm nay nếu giờ đó chưa qua, nếu đã qua thì ngày mai.
- Không nói giờ: time = null.
- remind_before_minutes: chỉ điền khi người dùng tự nói mức nhắc, ví dụ "nhắc trước 30 phút" là [30], \
"nhắc trước 2 tiếng và 15 phút" là [120, 15]. Nếu không nói thì để mảng rỗng.
- title: ngắn gọn, giữ địa điểm và người liên quan, bỏ phần ngày giờ. Ví dụ "Họp giao ban ở P.302".
Các trường không dùng: mảng rỗng, null, list_range = "all", reply = "".
"""

HELP = """Cách dùng bot nhắc việc:
• Thêm việc: gõ tự nhiên, ví dụ "họp phòng 9h sáng mai ở P.302", "nộp báo cáo thứ 6, nhắc trước 2 tiếng"
• Xem việc: "hôm nay", "mai", "tuần này", "quá hạn", "ds" (tất cả)
• Xong việc: "xong 3" hoặc "xong 3, 5"
• Xoá việc: "xoá 3"
• Dời việc: "dời việc 3 sang 10h thứ 5"
• Xem token và tiền AI đã tốn: "chi phí"
Bot nhắc trước 1 ngày và 1 giờ, gửi tóm tắt lúc 5:00 sáng và nhắc việc chưa xong mỗi 2 giờ từ 7:00 đến 21:00."""

_IDS = r"([#\d][\d\s,#và]*)"
QUICK = [
    (re.compile(rf"^(xong|done|hoàn thành|hoan thanh|ok)\s+{_IDS}$"), "done"),
    (re.compile(rf"^(xoá|xóa|xoa|huỷ|hủy|huy|del)\s+{_IDS}$"), "delete"),
]
QUICK_LIST = {
    "ds": "all", "danh sách": "all", "danh sach": "all", "list": "all", "/list": "all", "tất cả": "all",
    "hôm nay": "today", "hom nay": "today", "/today": "today",
    "mai": "tomorrow", "ngày mai": "tomorrow", "ngay mai": "tomorrow",
    "tuần này": "week", "tuan nay": "week", "tuần": "week",
    "quá hạn": "overdue", "qua han": "overdue", "trễ hạn": "overdue",
}
QUICK_COST = {"chi phí", "chi phi", "chiphi", "token", "/cost", "cost", "tiền ai", "phí"}
QUICK_HELP = {"help", "/help", "/start", "hướng dẫn", "huong dan", "?", "giúp", "trợ giúp"}


def empty(action: str, **kw) -> dict:
    d = {"action": action, "tasks": [], "task_ids": [], "new_date": None, "new_time": None,
         "list_range": "all", "reply": ""}
    d.update(kw)
    return d


def quick_parse(text: str) -> dict | None:
    """Lệnh ngắn không cần AI: nhanh, miễn phí, vẫn chạy khi API AI lỗi."""
    t = " ".join(text.lower().strip().rstrip(".!").split())
    if t in QUICK_HELP:
        return empty("help")
    if t in QUICK_COST:
        return empty("cost")
    if t in QUICK_LIST:
        return empty("list", list_range=QUICK_LIST[t])
    for pattern, action in QUICK:
        m = pattern.match(t)
        if m:
            ids = [int(x) for x in re.findall(r"\d+", m.group(2))]
            if ids:
                return empty(action, task_ids=ids)
    return None


def _context(state: dict, ref: datetime) -> str:
    wd = tasks.WEEKDAYS[ref.weekday()]
    lines = [f"Thời điểm hiện tại: {wd}, {ref:%Y-%m-%d %H:%M} (giờ Việt Nam)."]
    items = tasks.open_tasks(state)
    if items:
        lines.append("Các việc đang mở:")
        lines += [tasks.fmt_task(t, ref.date()) for t in items[:40]]
    else:
        lines.append("Chưa có việc nào đang mở.")
    return "\n".join(lines)


# Model có tham số fallbacks phía server khi bị từ chối vì an toàn.
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}


REFUSED = "Xin lỗi, mình không xử lý được tin này. Bạn thử viết lại nhé."


def _user_message(text: str, state: dict, ref: datetime) -> str:
    return f"{_context(state, ref)}\n\nTin nhắn của người dùng:\n{text}"


def _openai_schema(node):
    """OpenAI strict mode: viết kiểu có thể null bằng mảng type thay cho anyOf."""
    if isinstance(node, dict):
        if node.get("anyOf") == NULLABLE_STR["anyOf"]:
            rest = {k: v for k, v in node.items() if k != "anyOf"}
            return {"type": ["string", "null"], **rest}
        return {k: _openai_schema(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_openai_schema(v) for v in node]
    return node


OPENAI_SCHEMA = _openai_schema(SCHEMA)


def openai_parse(text: str, state: dict, ref: datetime, client=None) -> dict:
    from openai import OpenAI

    client = client or OpenAI()
    resp = client.responses.create(
        model=config.OPENAI_MODEL,
        instructions=SYSTEM,
        input=_user_message(text, state, ref),
        reasoning={"effort": "low"},
        max_output_tokens=4000,
        text={"format": {"type": "json_schema", "name": "lenh_nhac_viec",
                         "schema": OPENAI_SCHEMA, "strict": True}},
    )
    u = getattr(resp, "usage", None)
    if u is not None:
        usage.record(state, ref, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))
    if resp.status != "completed" or not resp.output_text:
        return empty("chat", reply=REFUSED)
    return json.loads(resp.output_text)


def anthropic_parse(text: str, state: dict, ref: datetime, client=None) -> dict:
    import anthropic

    client = client or anthropic.Anthropic()
    kwargs = {}
    if config.ANTHROPIC_MODEL in FALLBACK_MODELS:
        kwargs = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    resp = client.beta.messages.create(
        model=config.ANTHROPIC_MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": _user_message(text, state, ref)}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        **kwargs,
    )
    u = getattr(resp, "usage", None)
    if u is not None:
        usage.record(state, ref, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))
    if resp.stop_reason == "refusal":
        return empty("chat", reply=REFUSED)
    raw = next(b.text for b in resp.content if b.type == "text")
    return json.loads(raw)


def ai_parse(text: str, state: dict, ref: datetime, client=None) -> dict:
    if config.AI_PROVIDER == "anthropic":
        return anthropic_parse(text, state, ref, client)
    return openai_parse(text, state, ref, client)


def parse(text: str, state: dict, ref: datetime, client=None) -> dict:
    return quick_parse(text) or ai_parse(text, state, ref, client)

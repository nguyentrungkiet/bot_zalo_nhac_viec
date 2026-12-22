"""Hiểu tin nhắn tiếng Việt: lệnh ngắn xử lý ngay, câu tự nhiên nhờ AI (OpenAI hoặc Claude) tách thành JSON."""

import json
import re
from datetime import datetime

from . import config, tasks, usage

ACTIONS = ["add", "list", "done", "delete", "reschedule", "snooze", "help", "cost",
           "note", "notes", "delete_note", "week", "month", "last_month", "chat"]
RANGES = ["today", "tomorrow", "week", "overdue", "all"]

NULLABLE_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}
NULLABLE_INT = {"anyOf": [{"type": "integer"}, {"type": "null"}]}

REPEAT = {
    "type": "object",
    "properties": {
        "freq": {"type": "string", "enum": ["none", "weekdays", "monthly"]},
        "weekdays": {"type": "array", "items": {"type": "integer"},
                     "description": "0 = thứ Hai ... 6 = Chủ nhật; rỗng = mỗi ngày"},
        "monthday": {**NULLABLE_INT, "description": "ngày trong tháng khi freq = monthly"},
    },
    "required": ["freq", "weekdays", "monthday"],
    "additionalProperties": False,
}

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
                    "repeat": REPEAT,
                },
                "required": ["title", "date", "time", "remind_before_minutes", "repeat"],
                "additionalProperties": False,
            },
        },
        "task_ids": {"type": "array", "items": {"type": "integer"}},
        "new_date": {**NULLABLE_STR, "description": "YYYY-MM-DD"},
        "new_time": {**NULLABLE_STR, "description": "HH:MM"},
        "list_range": {"type": "string", "enum": RANGES},
        "note_text": {"type": "string"},
        "snooze_minutes": {**NULLABLE_INT, "description": "số phút hoãn khi action = snooze"},
        "reply": {"type": "string"},
    },
    "required": ["action", "tasks", "task_ids", "new_date", "new_time", "list_range", "note_text",
                 "snooze_minutes", "reply"],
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
- snooze: muốn hoãn nhắc, nhắc lại sau một lúc (ví dụ "nhắc lại sau 1 tiếng", "để 20 phút nữa nhắc"). \
Ghi task_ids (rỗng nếu không nói số, khi đó hiểu là việc vừa được nhắc) và snooze_minutes (mặc định 30).
- help: hỏi cách dùng bot.
- cost: hỏi về chi phí, số token, tiền AI đã tốn.
- note: muốn ghi chú nhanh một điều (không có hạn, không cần nhắc). Ghi nội dung vào note_text.
- notes: muốn xem các ghi chú.
- delete_note: muốn xoá ghi chú. Ghi số ghi chú vào task_ids.
- week: muốn xem tổng kết, tóm tắt tuần.
- month: muốn xem thống kê tháng này. last_month: thống kê tháng trước.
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
- Buổi không kèm giờ: "sáng" là 08:00, "trưa" là 12:00, "chiều" là 15:00, "tối" là 20:00.
- repeat: việc lặp lại. Không lặp thì freq = "none". Theo ngày trong tuần thì freq = "weekdays" và \
weekdays là các thứ (0 = thứ Hai, 1 = thứ Ba, 2 = thứ Tư, 3 = thứ Năm, 4 = thứ Sáu, 5 = thứ Bảy, 6 = Chủ nhật). \
"hằng ngày" là mảng rỗng. "hằng ngày trừ thứ 6" là [0, 1, 2, 3, 5, 6]. "thứ 2 hằng tuần" là [0]. \
"các ngày trong tuần" là [0, 1, 2, 3, 4]. Hằng tháng thì freq = "monthly" và monthday là ngày trong tháng. \
Với việc lặp lại, date là lần đầu tiên.
- title: ngắn gọn, giữ địa điểm và người liên quan, bỏ phần ngày giờ và phần lặp lại. Ví dụ "Họp giao ban ở P.302".
Các trường không dùng: mảng rỗng, null, list_range = "all", note_text = "", snooze_minutes = null, reply = "".
"""

HELP = """Cách dùng bot nhắc việc:
• Thêm việc: gõ tự nhiên, ví dụ "họp phòng 9h sáng mai ở P.302", "nộp báo cáo thứ 6, nhắc trước 2 tiếng"
• Xem việc: "hôm nay", "mai", "tuần này", "quá hạn", "ds" (tất cả)
• Xong việc: "xong 3" hoặc "xong 3, 5"
• Xoá việc: "xoá 3"
• Việc lặp lại: "điểm danh học sinh 20h mỗi tối trừ thứ 6", "đóng tiền điện ngày 5 hằng tháng"
• Dời việc: "dời việc 3 sang 10h thứ 5"
• Hoãn nhắc: "hoãn 3" (30 phút), "hoãn 3 2 tiếng", "hoãn 15p" (việc vừa nhắc)
• Ghi chú nhanh: "ghi chú: mua mực in"; xem: "ghi chú"; xoá: "xoá ghi chú 2"
• Tổng kết tuần: "tổng kết tuần" (bot cũng tự gửi lúc 20:00 Chủ nhật)
• Thống kê tháng: "thống kê tháng", "thống kê tháng trước" (tự gửi 8:00 ngày 1 hằng tháng)
• Xem token và tiền AI đã tốn: "chi phí"
• Kiểm tra bot (lưu dữ liệu, lần chạy gần nhất): "trạng thái"
• Lịch công tác trường: bot tự đọc 6:00 và 17:00, thêm lịch có tên bạn, nhắc trước 3 giờ; xem ngay: "lịch công tác"
• Nhắc thư Gmail mới (cần cài Apps Script): "tắt gmail" / "bật gmail"
Việc không ghi giờ được đặt hạn 17:00. Bot nhắc trước 1 ngày và 1 giờ (việc lặp lại: trước 30 phút và đúng giờ), báo ngay khi việc quá hạn,
gửi tóm tắt lúc 5:00 sáng và nhắc việc chưa xong mỗi 2 giờ từ 7:00 đến 21:00."""

_IDS = r"([#\d][\d\s,#và]*)"
QUICK = [
    (re.compile(rf"^(xoá|xóa|xoa)\s+(?:ghi chú|ghi chu|gc|note)\s+{_IDS}$"), "delete_note"),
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
QUICK_NOTES = {"ghi chú", "ghi chu", "gc", "notes", "ds ghi chú", "xem ghi chú"}
QUICK_WEEK = {"tổng kết tuần", "tong ket tuan", "tóm tắt tuần", "tom tat tuan", "/week"}
NOTE_RE = re.compile(r"^(?:ghi chú|ghi chu|gc|note)\s*[:\-]\s*(.+)$|^(?:ghi chú|ghi chu|gc|note)\s+(.+)$", re.S)
QUICK_COST = {"chi phí", "chi phi", "chiphi", "token", "/cost", "cost", "tiền ai", "phí"}
QUICK_GMAIL = {"tắt gmail": "gmail_off", "tat gmail": "gmail_off", "tắt mail": "gmail_off",
               "bật gmail": "gmail_on", "bat gmail": "gmail_on", "bật mail": "gmail_on"}
QUICK_LICHCT = {"lịch công tác", "lich cong tac", "lct", "lịch trường", "lich truong"}
QUICK_MONTH = {"thống kê tháng": "month", "thong ke thang": "month", "thống kê": "month",
               "thong ke": "month", "thống kê tháng này": "month", "/month": "month",
               "thống kê tháng trước": "last_month", "thong ke thang truoc": "last_month"}
SNOOZE_RE = re.compile(r"^(?:hoãn|hoan|snooze|nhắc lại sau|nhac lai sau)(?:\s+(?:việc\s+)?#?(\d+))?"
                       r"(?:\s+(\d+)\s*(phút|phut|ph|p|m|tiếng|tieng|giờ|gio|h|g))?$")
QUICK_STATUS = {"trạng thái", "trang thai", "status", "/status", "kiểm tra bot", "kiem tra bot"}
QUICK_HELP = {"help", "/help", "/start", "hướng dẫn", "huong dan", "?", "giúp", "trợ giúp"}


def empty(action: str, **kw) -> dict:
    d = {"action": action, "tasks": [], "task_ids": [], "new_date": None, "new_time": None,
         "list_range": "all", "note_text": "", "snooze_minutes": None, "reply": ""}
    d.update(kw)
    return d


def quick_parse(text: str) -> dict | None:
    """Lệnh ngắn không cần AI: nhanh, miễn phí, vẫn chạy khi API AI lỗi."""
    t = " ".join(text.lower().strip().rstrip(".!").split())
    if t in QUICK_NOTES:
        return empty("notes")
    if t in QUICK_WEEK:
        return empty("week")
    m = NOTE_RE.match(text.strip())
    if m and not re.match(r"^(ghi chú|ghi chu)\s+\d", t):
        return empty("note", note_text=(m.group(1) or m.group(2)).strip())
    if t in QUICK_STATUS:
        return empty("status")
    if t in QUICK_MONTH:
        return empty(QUICK_MONTH[t])
    m = SNOOZE_RE.match(t)
    if m:
        minutes = 30
        if m.group(2):
            minutes = int(m.group(2)) * (60 if m.group(3)[0] in "tgh" else 1)
        return empty("snooze", task_ids=[int(m.group(1))] if m.group(1) else [], snooze_minutes=minutes)
    if t in QUICK_LICHCT:
        return empty("lichct")
    if t in QUICK_GMAIL:
        return empty(QUICK_GMAIL[t])
    if t in QUICK_HELP:
        return empty("help")
    if t in QUICK_COST:
        return empty("cost")
    if t in QUICK_LIST:
        return empty("list", list_range=QUICK_LIST[t])
    for pattern, action in QUICK:
        m = pattern.match(t)
        if m:
            ids = [int(x) for x in re.findall(r"\d+", m.group(m.lastindex))]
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
        for nullable in (NULLABLE_STR, NULLABLE_INT):
            if node.get("anyOf") == nullable["anyOf"]:
                rest = {k: v for k, v in node.items() if k != "anyOf"}
                return {"type": [nullable["anyOf"][0]["type"], "null"], **rest}
        return {k: _openai_schema(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_openai_schema(v) for v in node]
    return node


def openai_json(system: str, user: str, schema: dict, name: str, state: dict, ref: datetime,
                client=None) -> dict | None:
    """Gọi OpenAI Responses với structured output. Trả None khi bị từ chối hoặc không xong."""
    from openai import OpenAI

    client = client or OpenAI()
    resp = client.responses.create(
        model=config.OPENAI_MODEL,
        instructions=system,
        input=user,
        reasoning={"effort": "low"},
        max_output_tokens=8000,
        text={"format": {"type": "json_schema", "name": name,
                         "schema": _openai_schema(schema), "strict": True}},
    )
    u = getattr(resp, "usage", None)
    if u is not None:
        usage.record(state, ref, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))
    if resp.status != "completed" or not resp.output_text:
        return None
    return json.loads(resp.output_text)


def anthropic_json(system: str, user: str, schema: dict, state: dict, ref: datetime,
                   client=None) -> dict | None:
    """Gọi Claude với structured output. Trả None khi bị từ chối."""
    import anthropic

    client = client or anthropic.Anthropic()
    kwargs = {}
    if config.ANTHROPIC_MODEL in FALLBACK_MODELS:
        kwargs = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    resp = client.beta.messages.create(
        model=config.ANTHROPIC_MODEL,
        max_tokens=8000,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        **kwargs,
    )
    u = getattr(resp, "usage", None)
    if u is not None:
        usage.record(state, ref, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))
    if resp.stop_reason == "refusal":
        return None
    return json.loads(next(b.text for b in resp.content if b.type == "text"))


def ai_json(system: str, user: str, schema: dict, name: str, state: dict, ref: datetime,
            client=None) -> dict | None:
    if config.AI_PROVIDER == "anthropic":
        return anthropic_json(system, user, schema, state, ref, client)
    return openai_json(system, user, schema, name, state, ref, client)


def ai_parse(text: str, state: dict, ref: datetime, client=None) -> dict:
    out = ai_json(SYSTEM, _user_message(text, state, ref), SCHEMA, "lenh_nhac_viec", state, ref, client)
    return out if out is not None else empty("chat", reply=REFUSED)


def parse(text: str, state: dict, ref: datetime, client=None) -> dict:
    return quick_parse(text) or ai_parse(text, state, ref, client)

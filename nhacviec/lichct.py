"""Đọc lịch công tác trên trang của trường và tự thêm các lịch có tên mình.

Trang danh mục liệt kê mỗi tuần một bài "LỊCH CÔNG TÁC TUẦN xx"; lịch nằm trong tệp PDF
đính kèm bài. Bot tải PDF của các tuần mới nhất, nhờ AI tách thành từng dòng lịch,
rồi so tên (không phân biệt dấu, hoa thường) với danh sách cụm từ cần theo dõi.
"""

import hashlib
import html as htmllib
import io
import logging
import re
import unicodedata
from datetime import date, datetime, time
from urllib.parse import urljoin

from . import config, parser, tasks

log = logging.getLogger("nhacviec")

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 30000
TITLE_MAX = 160

SCHEMA = {
    "type": "object",
    "properties": {
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "YYYY-MM-DD"},
                    "start": {"anyOf": [{"type": "string"}, {"type": "null"}],
                              "description": "HH:MM giờ bắt đầu, null nếu cả ngày hoặc không ghi giờ"},
                    "content": {"type": "string"},
                    "participants": {"type": "string"},
                    "location": {"type": "string"},
                },
                "required": ["date", "start", "content", "participants", "location"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["events"],
    "additionalProperties": False,
}

SYSTEM = """Bạn nhận văn bản trích từ tệp PDF "Lịch công tác tuần" của một trường đại học Việt Nam. \
Bảng có các cột Thời gian, Nội dung, Thành phần, Địa điểm; mỗi ngày (ví dụ "Thứ hai (21/12/2026)") \
có một hoặc nhiều dòng lịch. Chữ có thể bị ngắt dòng lộn xộn, hãy ghép lại cho đúng.

Trả về mỗi dòng lịch là một phần tử trong events:
- date: ngày của dòng đó, dạng YYYY-MM-DD.
- start: giờ bắt đầu HH:MM. Nếu dòng có nhiều ca (ví dụ "Ca thi: 07:15, 09:00") thì lấy ca sớm nhất. \
"Cả ngày", "Sáng", "Chiều" hoặc không ghi giờ thì để null.
- content: nội dung, giữ nguyên văn, kể cả các ghi chú như "Cán bộ giám sát: ...".
- participants: cột Thành phần, giữ nguyên văn tên và chức danh, nối bằng "; ".
- location: cột Địa điểm, giữ nguyên văn (có thể là đường link họp online); không có thì "".
Không bỏ sót dòng nào, không bịa thêm dòng."""


def norm(s: str) -> str:
    """Bỏ dấu, chữ thường, gộp khoảng trắng: "Lãnh đạo các CTĐT" → "lanh dao cac ctdt"."""
    s = unicodedata.normalize("NFD", s or "").replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def list_posts(page: str, base: str, limit: int) -> list[tuple[str, str]]:
    """(tiêu đề, đường dẫn) các bài lịch tuần mới nhất trên trang danh mục."""
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]+href="([^"]*/bai-viet/lich-cong-tac[^"]*)"[^>]*>(.*?)</a>', page, re.S):
        url = urljoin(base, m.group(1))
        if url in seen:
            continue
        seen.add(url)
        h = re.search(r"<h6[^>]*>(.*?)</h6>", m.group(2), re.S)
        title = htmllib.unescape(re.sub(r"<[^>]+>", "", h.group(1) if h else m.group(2))).strip()
        out.append((" ".join(title.split()) or "Lịch công tác", url))
        if len(out) >= limit:
            break
    return out


def find_pdf(page: str, base: str) -> str | None:
    m = re.search(r'viewer\.html\?file=([^"&\s]+)', page)
    if m:
        return urljoin(base, htmllib.unescape(m.group(1)))
    m = re.search(r'<a[^>]+href="([^"]*/resources/[0-9a-fA-F-]{20,})"[^>]*>(?:(?!</a>).)*PDF', page, re.S)
    return urljoin(base, m.group(1)) if m else None


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    text = " ".join((p.extract_text() or "") for p in reader.pages)
    return " ".join(text.split())[:MAX_TEXT_CHARS]


def matches(ev: dict) -> bool:
    hay = norm(ev.get("content", "") + " " + ev.get("participants", ""))
    return any(k and k in hay for k in (norm(x) for x in config.LICH_CT_KEYWORDS))


def event_key(ev: dict) -> str:
    raw = f"{ev.get('date')}|{ev.get('start') or ''}|{norm(ev.get('content', ''))[:120]}"
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def _parse_date(s: str) -> date | None:
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def _parse_time(s: str | None) -> time | None:
    try:
        return time.fromisoformat(s) if s else None
    except ValueError:
        return None


def title_of(ev: dict) -> str:
    title = " ".join(ev.get("content", "").split())
    if len(title) > TITLE_MAX:
        title = title[: TITLE_MAX - 1] + "…"
    loc = " ".join(ev.get("location", "").split())
    return f"{title} [{loc}]" if loc else title


def fetch(url: str) -> bytes:
    import httpx

    r = httpx.get(url, timeout=25, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (bot nhac viec)"})
    r.raise_for_status()
    if len(r.content) > MAX_PDF_BYTES:
        raise ValueError("tệp quá lớn")
    return r.content


def sync(state: dict, ref: datetime, client=None, get=None) -> str:
    """Kiểm tra các tuần mới nhất. Trả về tin báo cho người dùng, hoặc "" nếu không có gì mới."""
    get = get or fetch
    lc = state.setdefault("lichct", {"pdf": {}, "keys": {}, "tasks": {}})
    base = config.LICH_CT_URL
    posts = list_posts(get(base).decode("utf-8", "replace"), base, config.LICH_CT_WEEKS)
    added, changed = [], []
    for title, url in posts:
        pdf = find_pdf(get(url).decode("utf-8", "replace"), url)
        if not pdf:
            log.warning("Không thấy PDF trong %s", url)
            continue
        data = get(pdf)
        digest = hashlib.sha256(data).hexdigest()
        if lc["pdf"].get(url) == digest:
            continue
        out = parser.ai_json(SYSTEM, f"Tiêu đề: {title}\n\n{pdf_text(data)}", SCHEMA,
                             "lich_cong_tac", state, ref, client)
        if out is None:
            raise RuntimeError("AI không tách được lịch từ PDF")
        keys = []
        for ev in out.get("events", []):
            if not matches(ev):
                continue
            key = event_key(ev)
            keys.append(key)
            day = _parse_date(ev.get("date"))
            if key in lc["tasks"] or not day or day < ref.date():
                continue
            t = tasks.add_task(state, title_of(ev), day, _parse_time(ev.get("start")),
                               config.LICH_CT_REMIND_MINUTES, ref)
            t["source"] = "lichct"
            lc["tasks"][key] = t["id"]
            added.append(t)
        for key in lc["keys"].get(url, []):
            t = state["tasks"].get(str(lc["tasks"].get(key)))
            if key not in keys and t and not t["done"] and tasks.due_of(t) > ref:
                changed.append(t)
        lc["keys"][url] = keys
        lc["pdf"][url] = digest
    return fmt(added, changed, ref)


def fmt(added: list[dict], changed: list[dict], ref: datetime) -> str:
    if not added and not changed:
        return ""
    today = ref.date()
    lines = []
    if added:
        lines.append(f"📅 Lịch công tác: đã thêm {len(added)} lịch có tên anh:")
        lines += ["• " + tasks.fmt_task(t, today) for t in sorted(added, key=tasks.due_of)]
    if changed:
        lines.append("⚠️ Lịch sau không còn trong bản mới, có thể đã đổi hoặc huỷ:")
        lines += ["• " + tasks.fmt_task(t, today) for t in changed]
        lines.append("Nếu đúng là huỷ thì nhắn \"xoá <số>\".")
    return "\n".join(lines)


def upcoming(state: dict, ref: datetime) -> str:
    items = sorted((t for t in tasks.open_tasks(state) if t.get("source") == "lichct"), key=tasks.due_of)
    if not items:
        return "Chưa có lịch công tác nào sắp tới có tên anh."
    return "📅 Lịch công tác sắp tới:\n" + "\n".join("• " + tasks.fmt_task(t, ref.date()) for t in items)

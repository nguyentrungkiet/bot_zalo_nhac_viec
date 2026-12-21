"""Ghi chú nhanh."""

from datetime import datetime


def add(state: dict, text: str, ref: datetime) -> dict:
    state["note_seq"] = state.get("note_seq", 0) + 1
    note = {"id": state["note_seq"], "text": text.strip(), "created": ref.isoformat()}
    state.setdefault("notes", []).append(note)
    return note


def delete(state: dict, ids: list[int]) -> list[dict]:
    notes = state.setdefault("notes", [])
    gone = [n for n in notes if n["id"] in ids]
    state["notes"] = [n for n in notes if n["id"] not in ids]
    return gone


def fmt_list(state: dict) -> str:
    notes = state.get("notes", [])
    if not notes:
        return "Chưa có ghi chú nào. Thêm bằng: ghi chú: <nội dung>"
    lines = [f"📝 Ghi chú ({len(notes)}):"]
    for n in notes[-30:]:
        d = datetime.fromisoformat(n["created"])
        lines.append(f"• [{n['id']}] {n['text']} ({d:%d/%m})")
    lines.append("Xoá bằng: xoá ghi chú <số>")
    return "\n".join(lines)

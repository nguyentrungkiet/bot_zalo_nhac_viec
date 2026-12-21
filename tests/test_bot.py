import json
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient

import app as app_module
from nhacviec import bot, config, parser, store, tasks

TZ = config.TZ
REF = datetime(2026, 12, 21, 19, 30, tzinfo=TZ)  # Chủ nhật 21/12/2026, 19:30


class FakeClaude:
    """Giả lập API Anthropic: trả JSON định sẵn và ghi lại yêu cầu."""

    def __init__(self, payload: dict):
        self.payload = payload
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        block = SimpleNamespace(type="text", text=json.dumps(self.payload))
        return SimpleNamespace(stop_reason="end_turn", content=[block])


class FakeOpenAI:
    """Giả lập API OpenAI Responses."""

    def __init__(self, payload: dict | None, status: str = "completed"):
        self.payload, self.status = payload, status
        self.calls = []
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        text = json.dumps(self.payload) if self.payload is not None else ""
        return SimpleNamespace(status=self.status, output_text=text)


def add_payload(*items):
    d = parser.empty("add")
    d["tasks"] = [dict(title=t, date=dd, time=tt, remind_before_minutes=r) for t, dd, tt, r in items]
    return d


def test_quick_commands():
    assert parser.quick_parse("xong 3")["task_ids"] == [3]
    assert parser.quick_parse("Xong #3, 5 và 7")["task_ids"] == [3, 5, 7]
    assert parser.quick_parse("xoá 2")["action"] == "delete"
    assert parser.quick_parse("hôm nay")["list_range"] == "today"
    assert parser.quick_parse("ds")["list_range"] == "all"
    assert parser.quick_parse("help")["action"] == "help"
    assert parser.quick_parse("họp 9h sáng mai") is None


def test_add_with_time_builds_default_reminders():
    state = store.empty_state()
    t = tasks.add_task(state, "Họp phòng", date(2026, 12, 22), time(9, 0), None, REF)
    labels = [r["label"] for r in t["reminders"]]
    # Trước 1 ngày (21/12 09:00) đã qua lúc 19:30 nên bị bỏ, còn trước 1 giờ.
    assert labels == ["trước 1 giờ"]
    assert t["reminders"][0]["at"].startswith("2026-12-22T08:00")


def test_custom_reminders_and_date_only():
    state = store.empty_state()
    t = tasks.add_task(state, "Nộp báo cáo", date(2026, 12, 25), time(17, 0), [120, 30], REF)
    assert [r["label"] for r in t["reminders"]] == ["trước 2 giờ", "trước 30 phút"]
    d = tasks.add_task(state, "Đóng tiền nhà", date(2026, 12, 24), None, None, REF)
    assert not d["has_time"]
    assert d["reminders"][0]["at"].startswith("2026-12-23T20:00")


def test_tick_sends_due_reminder_once_and_skips_quiet_hours(fresh):
    state = store.empty_state()
    tasks.add_task(state, "Họp phòng", date(2026, 12, 22), time(9, 0), None, REF)
    store.save(state)
    # 23:00 nằm trong giờ yên tĩnh: không gửi.
    assert bot.run_tick(datetime(2026, 12, 21, 23, 0, tzinfo=TZ)) == 0
    # 07:55: nhắc trước 1 giờ (08:00) nằm trong khoảng nhìn trước 7 phút.
    assert bot.run_tick(datetime(2026, 12, 22, 7, 55, tzinfo=TZ)) == 1
    assert "trước 1 giờ" in fresh[-1][1] and fresh[-1][0] == "owner123"
    assert bot.run_tick(datetime(2026, 12, 22, 8, 10, tzinfo=TZ)) == 0


def test_tick_skips_reminders_of_done_or_past_tasks(fresh):
    state = store.empty_state()
    t = tasks.add_task(state, "Họp", date(2026, 12, 22), time(9, 0), None, REF)
    tasks.mark_done(state, [t["id"]], REF)
    store.save(state)
    assert bot.run_tick(datetime(2026, 12, 22, 8, 0, tzinfo=TZ)) == 0
    assert fresh == []


def test_morning_and_nag(fresh):
    state = store.empty_state()
    tasks.add_task(state, "Họp sáng", date(2026, 12, 22), time(9, 0), None, REF)
    tasks.add_task(state, "Việc cũ", date(2026, 12, 20), None, None, REF - timedelta(days=3))
    store.save(state)
    morning = datetime(2026, 12, 22, 5, 3, tzinfo=TZ)
    assert bot.run_once("morning", "exec-1", morning)
    text = fresh[-1][1]
    assert "Thứ Ba 22/12" in text and "Họp sáng" in text and "quá hạn" in text
    # Vercel gửi trùng cùng execution id: không gửi lại.
    assert not bot.run_once("morning", "exec-1", morning)
    assert bot.run_once("nag", "exec-2", datetime(2026, 12, 22, 11, 0, tzinfo=TZ))
    assert "Còn 2 việc hôm nay" in fresh[-1][1]


def test_nag_silent_when_nothing_left(fresh):
    assert not bot.run_once("nag", "x", REF)
    assert fresh == []


def _update(text, mid="m1", chat="owner123"):
    return {"event_name": "message.text.received",
            "message": {"chat": {"id": chat}, "text": text, "message_id": mid}}


def test_message_flow_add_list_done(fresh, monkeypatch):
    monkeypatch.setattr(config, "AI_PROVIDER", "anthropic")
    claude = FakeClaude(add_payload(("Họp phòng ở P.302", "2026-12-22", "09:00", [])))
    bot.handle_update(_update("họp phòng 9h sáng mai ở P.302"), client=claude)
    assert "Đã lưu" in fresh[-1][1] and "#1 Họp phòng ở P.302" in fresh[-1][1]
    sent_prompt = claude.calls[0]["messages"][0]["content"]
    assert "Thời điểm hiện tại" in sent_prompt
    assert claude.calls[0]["output_config"]["format"]["type"] == "json_schema"

    bot.handle_update(_update("ds", "m2"))
    assert "#1 Họp phòng ở P.302" in fresh[-1][1]
    bot.handle_update(_update("xong 1", "m3"))
    assert "Đã xong" in fresh[-1][1]
    assert store.load()["tasks"]["1"]["done"]


def test_duplicate_and_stranger_messages_ignored(fresh):
    bot.handle_update(_update("ds", "same"))
    bot.handle_update(_update("ds", "same"))
    assert len(fresh) == 1
    bot.handle_update(_update("ds", "other", chat="stranger"))
    assert len(fresh) == 1


def test_reschedule_keeps_time_when_only_date_changes():
    state = store.empty_state()
    t = tasks.add_task(state, "Họp", date(2026, 12, 22), time(9, 0), None, REF)
    p = parser.empty("reschedule", task_ids=[t["id"]], new_date="2026-12-24")
    reply = bot.apply(p, state, REF)
    assert "09:00" in reply and "24/12" in reply


def test_webhook_and_cron_auth(fresh):
    c = TestClient(app_module.app)
    body = {"ok": True, "result": _update("help", "w1")}
    assert c.post("/api/zalo", json=body).status_code == 401
    r = c.post("/api/zalo", json=body, headers={"X-Bot-Api-Secret-Token": "webhook-secret"})
    assert r.status_code == 200 and "Cách dùng" in fresh[-1][1]
    assert c.post("/api/tick").status_code == 401
    assert c.post("/api/tick", headers={"Authorization": "Bearer cron-secret-for-tests"}).status_code == 200


def test_openai_is_default_provider_and_uses_strict_schema(fresh):
    assert config.AI_PROVIDER == "openai" and config.OPENAI_MODEL == "gpt-6-luna"
    ai = FakeOpenAI(add_payload(("Nộp báo cáo", "2026-12-25", "17:00", [120])))
    bot.handle_update(_update("nộp báo cáo 5h chiều thứ 6, nhắc trước 2 tiếng"), client=ai)
    assert "Nộp báo cáo" in fresh[-1][1] and "trước 2 giờ" in fresh[-1][1]
    fmt = ai.calls[0]["text"]["format"]
    assert fmt["strict"] is True and fmt["type"] == "json_schema"
    assert "anyOf" not in json.dumps(fmt["schema"])
    assert fmt["schema"]["properties"]["new_time"]["type"] == ["string", "null"]
    assert "Thời điểm hiện tại" in ai.calls[0]["input"]


def test_openai_refusal_or_incomplete_gives_friendly_reply(fresh):
    bot.handle_update(_update("???abc", "r1"), client=FakeOpenAI(None, status="incomplete"))
    assert "không xử lý được" in fresh[-1][1]

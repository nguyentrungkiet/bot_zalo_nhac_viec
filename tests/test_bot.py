import json
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient

import app as app_module
from nhacviec import bot, config, parser, store, tasks, usage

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
        return SimpleNamespace(status=self.status, output_text=text,
                               usage=SimpleNamespace(input_tokens=1500, output_tokens=300))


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


def test_usage_recorded_and_cost_report(fresh):
    ai = FakeOpenAI(add_payload(("Họp", "2026-12-22", "09:00", [])))
    bot.handle_update(_update("họp 9h sáng mai", "u1"), client=ai)
    bot.handle_update(_update("họp tiếp 9h sáng mai", "u2"), client=ai)
    state = store.load()
    today = tasks.now().date()
    day = usage.day_stats(state, today)
    assert day == {"in": 3000, "out": 600, "calls": 2}
    # 3000 x $0.10/1M + 600 x $0.50/1M = $0.0006
    assert abs(usage.cost_usd(day) - 0.0006) < 1e-12
    bot.handle_update(_update("chi phí", "u3"))
    text = fresh[-1][1]
    assert "Chi phí AI (gpt-6-luna)" in text
    assert "2 lần gọi, 3.000 token vào, 600 token ra, $0.0006 (~16 đ)" in text
    assert "Dự kiến cả tháng" in text
    # Lệnh ngắn không gọi AI nên không tăng số lần gọi.
    assert usage.day_stats(store.load(), today)["calls"] == 2


def test_projection_and_morning_cost_line(fresh):
    state = store.empty_state()
    ref = datetime(2026, 12, 10, 12, 0, tzinfo=TZ)
    for d in range(1, 11):
        usage.record(state, datetime(2026, 12, d, 9, 0, tzinfo=TZ), 10_000, 2_000)
    # Mỗi ngày $0.002, 10 ngày $0.02, dự kiến 31 ngày $0.062.
    assert "Dự kiến cả tháng 12: $0.0620" in usage.report(state, ref)
    store.save(state)
    assert bot.run_once("morning", "m-cost", datetime(2026, 12, 11, 5, 0, tzinfo=TZ))
    assert "Chi phí AI hôm qua: 12.000 token, $0.0020 (~53 đ)" in fresh[-1][1]


def test_old_days_trimmed_but_total_kept():
    state = store.empty_state()
    usage.record(state, datetime(2025, 1, 1, tzinfo=TZ), 100, 10)
    usage.record(state, datetime(2026, 12, 21, tzinfo=TZ), 100, 10)
    assert "2025-01-01" not in state["usage"]["days"]
    assert state["usage"]["total"]["calls"] == 2


def test_quick_cost_command():
    assert parser.quick_parse("Chi phí")["action"] == "cost"


# ---------- Việc lặp lại, trễ hạn, tổng kết tuần, ghi chú ----------

EXCEPT_FRI = {"freq": "weekdays", "weekdays": [0, 1, 2, 3, 5, 6], "monthday": None}


def test_recurring_every_evening_except_friday():
    state = store.empty_state()
    # Thứ Năm 24/12/2026, 21:00: lần 20:00 hôm nay đã qua, thứ Sáu bị loại, nên lần đầu là thứ Bảy 26/12.
    ref = datetime(2026, 12, 24, 21, 0, tzinfo=TZ)
    t = tasks.add_task(state, "Điểm danh học sinh", date(2026, 12, 24), time(20, 0), None, ref, EXCEPT_FRI)
    assert tasks.due_of(t) == datetime(2026, 12, 26, 20, 0, tzinfo=TZ)
    assert [r["label"] for r in t["reminders"]] == ["trước 30 phút", "đến giờ"]
    assert "🔁 hằng ngày trừ T6" in tasks.fmt_task(t, ref.date())
    # Xong lần thứ Bảy thì chuyển sang Chủ nhật.
    tasks.mark_done(state, [t["id"]], datetime(2026, 12, 26, 20, 30, tzinfo=TZ))
    assert tasks.due_of(t) == datetime(2026, 12, 27, 20, 0, tzinfo=TZ) and not t["done"]
    assert len(t["history"]) == 1


def test_recurring_without_time_defaults_to_evening_and_monthly():
    state = store.empty_state()
    t = tasks.add_task(state, "Chấm công trợ giảng", date(2026, 12, 22), None, None, REF,
                       {"freq": "weekdays", "weekdays": [], "monthday": None})
    assert tasks.due_of(t) == datetime(2026, 12, 22, 20, 0, tzinfo=TZ)
    assert tasks.repeat_label(t["repeat"]) == "hằng ngày"
    m = tasks.add_task(state, "Đóng tiền điện", date(2026, 12, 21), time(9, 0), None, REF,
                       {"freq": "monthly", "weekdays": [], "monthday": 31})
    # Đã qua 21/12, lần tới là 31/12; tháng 2 sẽ là ngày cuối tháng.
    assert tasks.due_of(m) == datetime(2026, 12, 31, 9, 0, tzinfo=TZ)
    assert tasks.matches(m["repeat"], date(2027, 2, 28))


def test_missed_recurring_rolls_forward_and_overdue_alert_once(fresh):
    state = store.empty_state()
    t = tasks.add_task(state, "Điểm danh", date(2026, 12, 22), time(20, 0), None, REF, EXCEPT_FRI)
    once = tasks.add_task(state, "Nộp báo cáo", date(2026, 12, 22), time(17, 0), None, REF)
    store.save(state)
    bot.run_tick(datetime(2026, 12, 22, 20, 15, tzinfo=TZ))
    alert = [m for _, m in fresh if "quá hạn" in m]
    assert len(alert) == 1 and "Nộp báo cáo" in alert[0] and "Điểm danh" in alert[0]
    bot.run_tick(datetime(2026, 12, 22, 20, 30, tzinfo=TZ))
    assert len([m for _, m in fresh if "quá hạn" in m]) == 1
    # Qua ngày (giờ yên tĩnh) thì việc lặp lại sang lần kế tiếp, việc thường vẫn quá hạn.
    bot.run_tick(datetime(2026, 12, 23, 0, 15, tzinfo=TZ))
    s2 = store.load()
    assert tasks.due_of(s2["tasks"][str(t["id"])]) == datetime(2026, 12, 23, 20, 0, tzinfo=TZ)
    assert tasks.due_of(s2["tasks"][str(once["id"])]) < datetime(2026, 12, 23, tzinfo=TZ)


def test_add_recurring_via_ai(fresh):
    p = parser.empty("add")
    p["tasks"] = [dict(title="Điểm danh học sinh và chấm công trợ giảng", date="2026-12-21",
                       time="20:00", remind_before_minutes=[], repeat=EXCEPT_FRI)]
    ai = FakeOpenAI(p)
    bot.handle_update(_update("điểm danh học sinh và chấm công trợ giảng mỗi tối trừ thứ 6", "rp"), client=ai)
    assert "🔁 hằng ngày trừ T6" in fresh[-1][1]
    schema = ai.calls[0]["text"]["format"]["schema"]
    rep = schema["properties"]["tasks"]["items"]["properties"]["repeat"]
    assert rep["properties"]["monthday"]["type"] == ["integer", "null"]


def test_notes_quick_commands(fresh):
    assert parser.quick_parse("ghi chú: mua mực in")["note_text"] == "mua mực in"
    assert parser.quick_parse("gc gọi lại cho phụ huynh bé An")["note_text"] == "gọi lại cho phụ huynh bé An"
    assert parser.quick_parse("ghi chú")["action"] == "notes"
    assert parser.quick_parse("xoá ghi chú 1")["action"] == "delete_note"
    assert parser.quick_parse("xoá 1")["action"] == "delete"
    bot.handle_update(_update("ghi chú: mua mực in", "n1"))
    assert "Đã ghi chú [1]: mua mực in" in fresh[-1][1]
    bot.handle_update(_update("ghi chú", "n2"))
    assert "[1] mua mực in" in fresh[-1][1]
    bot.handle_update(_update("xoá ghi chú 1", "n3"))
    assert "Đã xoá ghi chú" in fresh[-1][1]
    assert store.load()["notes"] == []


def test_week_summary(fresh):
    state = store.empty_state()
    ref = datetime(2026, 12, 27, 20, 0, tzinfo=TZ)  # Chủ nhật
    t = tasks.add_task(state, "Điểm danh", date(2026, 12, 21), time(20, 0), None,
                       datetime(2026, 12, 21, 8, 0, tzinfo=TZ), {"freq": "weekdays", "weekdays": [], "monthday": None})
    for d in (21, 22, 23):
        tasks.mark_done(state, [t["id"]], datetime(2026, 12, d, 20, 5, tzinfo=TZ))
    r = tasks.add_task(state, "Nộp báo cáo", date(2026, 12, 24), time(17, 0), None, REF)
    tasks.mark_done(state, [r["id"]], datetime(2026, 12, 24, 16, 0, tzinfo=TZ))
    tasks.add_task(state, "Việc trễ", date(2026, 12, 25), time(9, 0), None, REF)
    tasks.add_task(state, "Họp đầu năm", date(2027, 1, 2), time(9, 0), None, REF)
    notes_mod = __import__("nhacviec.notes", fromlist=["add"])
    notes_mod.add(state, "mua mực in", ref)
    store.save(state)
    assert bot.run_once("week", "w-1", ref)
    text = fresh[-1][1]
    assert "Tổng kết tuần (21/12 đến 27/12)" in text
    assert "Đã xong 4 lần" in text and "Điểm danh (x3)" in text
    assert "1 việc quá hạn" in text and "Việc trễ" in text
    assert "Họp đầu năm" in text and "1 ghi chú" in text
    assert parser.quick_parse("tổng kết tuần")["action"] == "week"


# ---------- Nhắc Gmail ----------

def _mail(i, subject="Họp giao ban", sender='"Trưởng phòng" <tp@congty.vn>'):
    return {"id": f"m{i}", "from": sender, "subject": subject, "date": "2026-12-21T02:30:00Z"}


def test_gmail_hook_requires_secret(monkeypatch):
    from fastapi.testclient import TestClient
    import app as app_module
    from nhacviec import config
    monkeypatch.setattr(config, "GMAIL_SECRET", "gmail-secret")
    c = TestClient(app_module.app)
    assert c.post("/api/gmail", json={"emails": []}).status_code == 401
    assert c.post("/api/gmail", json={"emails": []}, headers={"x-gmail-secret": "sai"}).status_code == 401
    monkeypatch.setattr(config, "GMAIL_SECRET", "")
    assert c.post("/api/gmail", json={"emails": []}, headers={"x-gmail-secret": ""}).status_code == 401


def test_gmail_sends_sender_and_subject_once(fresh):
    from nhacviec import bot
    ref = datetime(2026, 12, 21, 9, 45, tzinfo=TZ)
    out = bot.handle_gmail({"emails": [_mail(1), _mail(2, "Nộp điểm gấp", "gv@truong.edu.vn")]}, ref)
    assert out == {"accepted": ["m1", "m2"], "sent": True}
    assert len(fresh) == 1
    text = fresh[0][1]
    assert "📧 Thư mới (2)" in text
    assert "• Trưởng phòng: Họp giao ban (09:30)" in text
    assert "• gv@truong.edu.vn: Nộp điểm gấp" in text
    assert "congty.vn" not in text  # chỉ hiện tên khi có tên
    # Gửi lại cùng thư: nhận nhưng không nhắc lần hai
    out = bot.handle_gmail({"emails": [_mail(1)]}, ref)
    assert out == {"accepted": ["m1"], "sent": False}
    assert len(fresh) == 1


def test_gmail_quiet_hours_defers_without_storing(fresh):
    from nhacviec import bot, store
    night = datetime(2026, 12, 21, 23, 0, tzinfo=TZ)
    out = bot.handle_gmail({"emails": [_mail(1)]}, night)
    assert out["accepted"] == [] and out["deferred"]
    assert fresh == []
    assert "gmail_seen" not in store.load()
    morning = datetime(2026, 12, 22, 5, 5, tzinfo=TZ)
    assert bot.handle_gmail({"emails": [_mail(1)]}, morning)["sent"]
    assert "(09:30 21/12)" in fresh[0][1]


def test_gmail_skips_otp_and_respects_mute(fresh):
    from nhacviec import bot
    ref = datetime(2026, 12, 21, 10, 0, tzinfo=TZ)
    out = bot.handle_gmail({"emails": [_mail(1, "Mã OTP của bạn là 123456")]}, ref)
    assert out == {"accepted": ["m1"], "sent": False}
    assert fresh == []

    bot.handle_update(_update("tắt gmail", "g1"))
    assert "Đã tắt nhắc Gmail" in fresh[-1][1]
    n = len(fresh)
    assert bot.handle_gmail({"emails": [_mail(2)]}, ref) == {"accepted": ["m2"], "sent": False}
    assert len(fresh) == n
    bot.handle_update(_update("bật gmail", "g2"))
    assert bot.handle_gmail({"emails": [_mail(3)]}, ref)["sent"]


def test_gmail_ignores_bad_payload_and_caps_lines(fresh):
    from nhacviec import bot
    ref = datetime(2026, 12, 21, 10, 0, tzinfo=TZ)
    assert bot.handle_gmail("rác", ref) == {"accepted": [], "sent": False}
    assert bot.handle_gmail({"emails": [{"from": "x"}]}, ref) == {"accepted": [], "sent": False}
    bot.handle_gmail({"emails": [_mail(i, "x" * 300) for i in range(12)]}, ref)
    text = fresh[-1][1]
    assert "… và 2 thư nữa" in text
    assert max(len(line) for line in text.splitlines()) < 200


# ---------- Lịch công tác ----------

LIST_HTML = """<div class="list-group">
<a href="/bai-viet/lich-cong-tac-tuan-522026/abc" class="list-group-item"><div><h6 class="mb-1">L&#x1ECA;CH C&#xD4;NG T&#xC1;C TU&#x1EA6;N 52_2026</h6></div><small>20/12/2026</small></a>
<a href="/bai-viet/lich-cong-tac-tuan-512026/def" class="list-group-item"><h6>LỊCH CÔNG TÁC TUẦN 51_2026</h6></a>
</div>"""
POST_HTML = """<h6><b><a href="https://vcns.tdmu.edu.vn/resources/2885ed02-1582-4ef8-91e1-4288b267768a"><i></i> TẢI VỀ FILE PDF</a></b></h6>
<iframe src="/web/viewer.html?file=https://vcns.tdmu.edu.vn/resources/2885ed02-1582-4ef8-91e1-4288b267768a"></iframe>"""

W52 = [
    {"date": "2026-12-21", "start": "07:15", "location": "",
     "content": "Coi thi kết thúc học phần HKI. Ca thi: 07:15, 09:00. Cán bộ giám sát: ThS. Nguyễn Trung Kiệt.",
     "participants": ""},
    {"date": "2026-12-21", "start": "08:00", "location": "Phòng B301",
     "content": "Họp chuẩn bị tham gia triển lãm",
     "participants": "Lãnh đạo Viện; ThS. Nguyen Trung Kiet; ThS. Lê Thị Thùy Trang"},
    {"date": "2026-12-21", "start": "09:15", "location": "Phòng B301",
     "content": "Lãnh đạo Viện họp Tổ thư ký.", "participants": "Lãnh đạo Viện; Tổ thư ký Viện"},
    {"date": "2026-12-22", "start": "10:45", "location": "Online https://tdmu.dev/u7tev",
     "content": "Họp chuẩn bị chấm Báo cáo tốt nghiệp",
     "participants": "Lãnh đạo Viện; Lãnh đạo các CTĐT; Toàn thể Giảng viên Viện Công nghệ số"},
    {"date": "2026-12-19", "start": "08:00", "location": "",
     "content": "Họp cũ đã qua", "participants": "ThS. Nguyễn Trung Kiệt"},
]


class FakeSite:
    def __init__(self):
        self.pdf = b"pdf-v1"
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        if "/danh-muc/" in url:
            return LIST_HTML.encode()
        if "/bai-viet/" in url:
            return POST_HTML.encode()
        return self.pdf


def test_lichct_parsing_helpers():
    from nhacviec import lichct
    base = "https://vcns.tdmu.edu.vn/danh-muc/lich-cong-tac/x"
    posts = lichct.list_posts(LIST_HTML, base, 2)
    assert posts[0] == ("LỊCH CÔNG TÁC TUẦN 52_2026", "https://vcns.tdmu.edu.vn/bai-viet/lich-cong-tac-tuan-522026/abc")
    assert len(posts) == 2
    assert lichct.find_pdf(POST_HTML, posts[0][1]).endswith("/resources/2885ed02-1582-4ef8-91e1-4288b267768a")
    assert lichct.norm("Lãnh đạo các CTĐT") == "lanh dao cac ctdt"
    assert [lichct.matches(e) for e in W52] == [True, True, False, True, True]


def test_lichct_sync_adds_matching_events_once(monkeypatch):
    from nhacviec import lichct
    monkeypatch.setattr(config, "LICH_CT_WEEKS", 1)
    monkeypatch.setattr(lichct, "pdf_text", lambda data: data.decode())
    site, ai = FakeSite(), FakeOpenAI({"events": W52})
    ref = datetime(2026, 12, 20, 18, 0, tzinfo=TZ)
    state = store.empty_state()

    msg = lichct.sync(state, ref, ai, site)
    assert "đã thêm 3 lịch" in msg
    titles = [t["title"] for t in state["tasks"].values()]
    assert any(t.startswith("Coi thi") for t in titles)
    assert "Họp chuẩn bị tham gia triển lãm [Phòng B301]" in titles
    assert not any("Tổ thư ký" in t or "Họp cũ" in t for t in titles)
    meeting = next(t for t in state["tasks"].values() if "triển lãm" in t["title"])
    assert [r["at"] for r in meeting["reminders"]] == ["2026-12-21T05:00:00+07:00"]
    assert meeting["source"] == "lichct"
    assert "lich_cong_tac" == ai.calls[0]["text"]["format"]["name"]

    # PDF không đổi: không gọi AI, không thêm trùng
    assert lichct.sync(state, ref, ai, site) == ""
    assert len(ai.calls) == 1 and len(state["tasks"]) == 3

    # Bản mới bỏ một lịch, thêm lại các lịch cũ: chỉ báo thay đổi, không thêm trùng
    site.pdf = b"pdf-v2"
    ai.payload = {"events": [W52[0], W52[2], W52[3]]}
    msg = lichct.sync(state, ref, ai, site)
    assert "có thể đã đổi hoặc huỷ" in msg and "triển lãm" in msg
    assert len(state["tasks"]) == 3


def test_lichct_tasks_finish_silently_after_meeting(fresh, monkeypatch):
    from nhacviec import lichct
    monkeypatch.setattr(config, "LICH_CT_WEEKS", 1)
    monkeypatch.setattr(lichct, "pdf_text", lambda data: data.decode())
    state = store.empty_state()
    lichct.sync(state, datetime(2026, 12, 20, 18, 0, tzinfo=TZ), FakeOpenAI({"events": W52}), FakeSite())
    store.save(state)
    bot.run_tick(datetime(2026, 12, 21, 9, 0, tzinfo=TZ))
    state = store.load()
    meeting = next(t for t in state["tasks"].values() if "triển lãm" in t["title"])
    assert meeting["done"]
    assert not any("quá hạn" in text for _, text in fresh)


def test_lichct_command_and_endpoint(fresh, monkeypatch):
    from nhacviec import lichct
    monkeypatch.setattr(lichct, "sync", lambda state, ref, client=None: "📅 Lịch công tác: đã thêm 1 lịch có tên anh:")
    assert parser.quick_parse("Lịch công tác")["action"] == "lichct"
    bot.handle_update(_update("lịch công tác", "l1"))
    assert "đã thêm 1 lịch" in fresh[-1][1]

    c = TestClient(app_module.app)
    assert c.get("/api/lichct").status_code == 401
    r = c.get("/api/lichct", headers={"authorization": "Bearer cron-secret-for-tests", "ce-id": "e1"})
    assert r.json() == {"sent": True}


# ---------- Hoãn nhắc ----------

def test_snooze_last_reminded_even_after_due(fresh):
    state = store.empty_state()
    t = tasks.add_task(state, "Gọi anh Nam", date(2026, 12, 22), time(10, 0), [0], REF)
    store.save(state)
    at_due = datetime(2026, 12, 22, 10, 0, tzinfo=TZ)
    assert bot.run_tick(at_due) == 1
    assert "hoãn 1" in fresh[-1][1]

    # Không ghi số: hoãn việc vừa nhắc
    state = store.load()
    assert "Nhắc lại lúc 10:20" in bot.apply(parser.quick_parse("hoãn 20p"), state, at_due)
    store.save(state)
    # Đã quá hạn nhưng lần nhắc hoãn vẫn được gửi
    n = len(fresh)
    bot.run_tick(datetime(2026, 12, 22, 10, 15, tzinfo=TZ))
    assert any("nhắc lại sau khi hoãn" in text for _, text in fresh[n:])

    # Hoãn lại lần nữa thì thay lần hoãn cũ, không cộng dồn
    state = store.load()
    ref = datetime(2026, 12, 22, 10, 30, tzinfo=TZ)
    bot.apply(parser.quick_parse(f"hoãn {t['id']} 2 tiếng"), state, ref)
    bot.apply(parser.quick_parse(f"hoãn {t['id']} 1 tiếng"), state, ref)
    pending = [r for r in state["tasks"][str(t["id"])]["reminders"] if r.get("snooze") and not r["sent"]]
    assert [r["at"] for r in pending] == ["2026-12-22T11:30:00+07:00"]


def test_snooze_messages():
    state = store.empty_state()
    assert "hoãn việc số mấy" in bot.apply(parser.quick_parse("hoãn"), state, REF)
    t = tasks.add_task(state, "Nộp báo cáo", date(2026, 12, 22), time(9, 0), None, REF)
    msg = bot.apply(parser.quick_parse(f"hoãn {t['id']} 3h"), state, REF)  # 19:30 + 3h = 22:30
    assert "22:30" in msg and "giờ yên tĩnh" in msg
    tasks.mark_done(state, [t["id"]], REF)
    assert "đã xong rồi" in bot.apply(parser.quick_parse(f"hoãn {t['id']}"), state, REF)
    assert "Không tìm thấy" in bot.apply(parser.quick_parse("hoãn 99"), state, REF)


def test_snooze_via_ai():
    payload = parser.empty("snooze", snooze_minutes=60)
    fake = FakeOpenAI(payload)
    state = store.empty_state()
    t = tasks.add_task(state, "Gọi điện", date(2026, 12, 22), time(9, 0), None, REF)
    state["last_reminded"] = t["id"]
    out = parser.parse("một tiếng nữa nhắc lại nhé", state, REF, fake)
    assert "Nhắc lại lúc 20:30" in bot.apply(out, state, REF)
    assert "snooze_minutes" in fake.calls[0]["text"]["format"]["schema"]["required"]


# ---------- Thống kê tháng ----------

def test_month_stats():
    from nhacviec import stats
    state = store.empty_state()
    start = datetime(2026, 12, 1, 8, 0, tzinfo=TZ)
    on_time = tasks.add_task(state, "Nộp kế hoạch", date(2026, 12, 5), time(17, 0), None, start)
    late = tasks.add_task(state, "Chấm bài", date(2026, 12, 6), time(17, 0), None, start)
    tasks.add_task(state, "Gửi điểm", date(2026, 12, 8), None, None, start)  # chưa xong
    tasks.add_task(state, "Việc tháng sau", date(2027, 1, 5), None, None, start)
    tasks.mark_done(state, [on_time["id"]], datetime(2026, 12, 5, 9, 0, tzinfo=TZ))
    tasks.mark_done(state, [late["id"]], datetime(2026, 12, 7, 9, 0, tzinfo=TZ))
    rep = tasks.add_task(state, "Điểm danh", date(2026, 12, 1), time(20, 0), None, start,
                         {"freq": "weekdays", "weekdays": [0, 1, 2, 3, 5, 6]})
    # Làm 3 lần trong tuần đầu (1/12 là thứ Ba)
    for d in (1, 2, 3):
        tasks.mark_done(state, [rep["id"]], datetime(2026, 12, d, 20, 30, tzinfo=TZ))
    state["usage"] = {"days": {"2026-12-03": {"in": 1500, "out": 300, "calls": 1}}, "total": {}}

    ref = datetime(2026, 12, 9, 21, 0, tzinfo=TZ)
    text = stats.month_text(state, ref, 2026, 12)
    assert "Thống kê tháng 12/2026 (đến 09/12)" in text
    assert "Hoàn thành 5 lần" in text
    assert "3 việc đến hạn trong tháng: đúng hạn 1, xong trễ 1, chưa xong 1. Tỷ lệ đúng hạn 33%" in text
    assert "Gửi điểm" in text and "Việc tháng sau" not in text
    # 1/12 đến 9/12 trừ thứ Sáu 4/12 = 8 lần phải làm
    assert "• Điểm danh: 3/8 lần (38%)" in text
    assert "Chi phí AI: 1 lần gọi" in text
    assert parser.quick_parse("thống kê tháng")["action"] == "month"


def test_month_report_sent_on_first_day(fresh):
    state = store.empty_state()
    tasks.add_task(state, "Họp", date(2026, 12, 10), time(9, 0), None, datetime(2026, 12, 1, tzinfo=TZ))
    store.save(state)
    c = TestClient(app_module.app)
    r = c.get("/api/month", headers={"authorization": "Bearer cron-secret-for-tests", "ce-id": "m-1"})
    assert r.status_code == 200
    assert bot.run_once("month", "m-2", datetime(2027, 1, 1, 8, 0, tzinfo=TZ))
    assert "Thống kê tháng 12/2026:" in fresh[-1][1]


# ---------- Google Calendar ----------

def test_calendar_feed_and_report(fresh, monkeypatch):
    monkeypatch.setattr(config, "CALENDAR_SECRET", "cal-secret")
    monkeypatch.setattr(tasks, "now", lambda: REF)
    state = store.empty_state()
    a = tasks.add_task(state, "Họp phòng", date(2026, 12, 22), time(9, 0), None, REF)
    b = tasks.add_task(state, "Nộp báo cáo", date(2026, 12, 23), None, None, REF)
    c_ = tasks.add_task(state, "Điểm danh", date(2026, 12, 21), time(20, 0), None, REF,
                        {"freq": "weekdays", "weekdays": [0, 1, 2, 3, 5, 6]})
    done = tasks.add_task(state, "Đã xong", date(2026, 12, 22), time(8, 0), None, REF)
    tasks.mark_done(state, [done["id"]], REF)
    store.save(state)

    c = TestClient(app_module.app)
    assert c.get("/api/calendar").status_code == 401
    assert c.get("/api/calendar", headers={"x-calendar-secret": "sai"}).status_code == 401
    data = c.get("/api/calendar", headers={"x-calendar-secret": "cal-secret"}).json()
    by_id = {t["id"]: t for t in data["tasks"]}
    assert set(by_id) == {a["id"], b["id"], c_["id"]}
    assert by_id[a["id"]] == {"id": a["id"], "title": f"#{a['id']} Họp phòng", "all_day": False,
                              "date": "2026-12-22", "start": "2026-12-22T09:00:00+07:00", "repeat": ""}
    assert by_id[b["id"]]["all_day"] and by_id[b["id"]]["date"] == "2026-12-23"
    assert by_id[c_["id"]]["start"] == "2026-12-21T20:00:00+07:00"
    assert by_id[c_["id"]]["repeat"] == "hằng ngày trừ T6"

    assert c.post("/api/calendar/report", json={"text": "x"}).status_code == 401
    r = c.post("/api/calendar/report", json={"text": "🗑 XEM TRƯỚC: 3 sự kiện"},
               headers={"x-calendar-secret": "cal-secret"})
    assert r.json() == {"sent": True} and fresh[-1] == ("owner123", "🗑 XEM TRƯỚC: 3 sự kiện")
    r = c.post("/api/calendar/report", json={"text": "  "}, headers={"x-calendar-secret": "cal-secret"})
    assert r.json() == {"sent": False}


def test_calendar_secret_falls_back_to_gmail_secret(monkeypatch):
    import importlib
    monkeypatch.setenv("GMAIL_SECRET", "g-secret")
    monkeypatch.delenv("CALENDAR_SECRET", raising=False)
    cfg = importlib.reload(config)
    try:
        assert cfg.CALENDAR_SECRET == "g-secret"
    finally:
        monkeypatch.delenv("GMAIL_SECRET")
        importlib.reload(config)


# ---------- Nơi lưu dữ liệu và trạng thái ----------

def test_storage_backend_detection(monkeypatch):
    monkeypatch.setattr(config, "REST_URL", "")
    monkeypatch.setattr(config, "REST_TOKEN", "")
    monkeypatch.setattr(config, "TCP_URL", "")
    assert store.backend() == "memory"
    monkeypatch.setattr(config, "TCP_URL", "rediss://default:x@host:6379")
    assert store.backend() == "redis"
    monkeypatch.setattr(config, "REST_URL", "https://x.upstash.io")
    monkeypatch.setattr(config, "REST_TOKEN", "t")
    assert store.backend() == "upstash"


def test_tcp_redis_url_read_from_env(monkeypatch):
    import importlib
    monkeypatch.setenv("REDIS_URL", "redis://default:pw@redis.example:6379")
    cfg = importlib.reload(config)
    try:
        assert cfg.TCP_URL == "redis://default:pw@redis.example:6379"
        monkeypatch.setenv("REDIS_URL", "https://not-a-redis-url")
        assert importlib.reload(config).TCP_URL == ""
    finally:
        monkeypatch.delenv("REDIS_URL")
        importlib.reload(config)


def test_status_and_health_show_runs(fresh, monkeypatch):
    from nhacviec import lichct
    bot.run_tick(datetime(2026, 12, 22, 9, 0, tzinfo=TZ))
    data = TestClient(app_module.app).get("/").json()
    assert data["storage"] == "memory"
    assert data["runs"]["tick"] == "2026-12-22T09:00:00+07:00"

    def boom(state, ref, client=None):
        raise ConnectionError("không kết nối được")
    monkeypatch.setattr(lichct, "sync", boom)
    assert not bot.run_lichct("x1", datetime(2026, 12, 22, 6, 0, tzinfo=TZ))
    bot.handle_update(_update("trạng thái", "s1"))
    text = fresh[-1][1]
    assert "bộ nhớ tạm" in text
    assert "Nhắc 15 phút/lần: 09:00 22/12" in text
    assert "Đọc lịch công tác: 06:00 22/12" in text
    assert "Tóm tắt 5:00: chưa chạy" in text
    assert "ConnectionError" in text


def test_lichct_ai_failure_is_reported(monkeypatch):
    from nhacviec import lichct
    monkeypatch.setattr(config, "LICH_CT_WEEKS", 1)
    monkeypatch.setattr(lichct, "pdf_text", lambda data: data.decode())
    state = store.empty_state()
    monkeypatch.setattr(lichct, "fetch", FakeSite())
    text, err = bot._sync_lichct(state, REF, FakeOpenAI(None, status="incomplete"))
    assert err == "RuntimeError" and "AI không tách được" in state["runs"]["lichct_error"]
    # PDF chưa được ghi nhận nên lần sau sẽ thử lại
    assert state["lichct"]["pdf"] == {}


def test_status_shows_gmail_and_calendar_activity(fresh, monkeypatch):
    monkeypatch.setattr(config, "CALENDAR_SECRET", "cal-secret")
    monkeypatch.setattr(tasks, "now", lambda: datetime(2026, 12, 22, 7, 0, tzinfo=TZ))
    bot.handle_gmail({"emails": [{"id": "m1", "from": "a@b.vn", "subject": "Họp", "date": ""}]},
                     datetime(2026, 12, 22, 6, 30, tzinfo=TZ))
    TestClient(app_module.app).get("/api/calendar", headers={"x-calendar-secret": "cal-secret"})
    text = bot.status_text(store.load(), datetime(2026, 12, 22, 7, 5, tzinfo=TZ))
    assert "Nhận thư từ Apps Script Gmail: 06:30 22/12" in text
    assert "Apps Script Calendar đọc việc: 07:00 22/12" in text


# ---------- Giờ mặc định cho việc chỉ ghi ngày ----------

def test_date_only_task_gets_default_17h(monkeypatch):
    state = store.empty_state()
    morning = datetime(2026, 12, 22, 9, 0, tzinfo=TZ)
    bot.apply(add_payload(("Sửa paper", "2026-12-23", None, [])), state, morning)
    t = state["tasks"]["1"]
    assert t["has_time"] and t["due"] == "2026-12-23T17:00:00+07:00"
    assert [r["label"] for r in t["reminders"]] == ["trước 1 ngày", "trước 1 giờ"]

    # Hôm nay, khi 17:00 đã qua hoặc còn dưới 30 phút: giữ hạn cuối ngày
    late = datetime(2026, 12, 22, 16, 45, tzinfo=TZ)
    bot.apply(add_payload(("Gọi điện", "2026-12-22", None, [])), state, late)
    assert not state["tasks"]["2"]["has_time"]

    # Có giờ thì giữ giờ; tắt mặc định bằng biến rỗng
    bot.apply(add_payload(("Họp", "2026-12-23", "09:00", [])), state, morning)
    assert state["tasks"]["3"]["due"] == "2026-12-23T09:00:00+07:00"
    monkeypatch.setattr(config, "DEFAULT_TASK_TIME", "")
    bot.apply(add_payload(("Nộp hồ sơ", "2026-12-24", None, [])), state, morning)
    assert not state["tasks"]["4"]["has_time"]

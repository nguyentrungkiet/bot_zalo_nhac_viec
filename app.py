"""Điểm vào FastAPI cho Vercel."""

import hmac
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from nhacviec import bot, config, gcal, tasks, store, zalo

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Bot nhắc việc Zalo")


def _same(a: str, b: str) -> bool:
    return bool(a) and hmac.compare_digest(a.encode(), b.encode())


def _cron_ok(request: Request) -> bool:
    return _same(config.CRON_SECRET, request.headers.get("authorization", "").removeprefix("Bearer "))


@app.get("/")
def health():
    # Chỉ trả loại nơi lưu và giờ chạy gần nhất của các lịch, không lộ dữ liệu việc.
    try:
        runs = {k: v for k, v in store.load().get("runs", {}).items() if k != "lichct_error"}
    except Exception:
        runs = None
    return {"ok": True, "bot": "nhac-viec-zalo", "storage": store.backend(), "runs": runs}


@app.post("/api/zalo")
async def zalo_webhook(request: Request):
    if not _same(config.ZALO_WEBHOOK_SECRET, request.headers.get("x-bot-api-secret-token", "")):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    body = await request.json()
    update = body.get("result", body) if isinstance(body, dict) else {}
    bot.handle_update(update)
    return {"ok": True}


@app.post("/api/gmail")
async def gmail_hook(request: Request):
    if not _same(config.GMAIL_SECRET, request.headers.get("x-gmail-secret", "")):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        payload = await request.json()
    except ValueError:
        return JSONResponse({"error": "bad json"}, status_code=400)
    return bot.handle_gmail(payload)


def _calendar_ok(request: Request) -> bool:
    return _same(config.CALENDAR_SECRET, request.headers.get("x-calendar-secret", ""))


@app.get("/api/calendar")
def calendar_feed(request: Request):
    if not _calendar_ok(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    state, ref = store.load(), tasks.now()
    # Ghi giờ Apps Script đọc gần nhất để lệnh "trạng thái" biết đồng bộ Calendar còn chạy.
    state.setdefault("runs", {})["calendar"] = ref.isoformat()
    store.save(state)
    return gcal.feed(state, ref)


@app.post("/api/calendar/report")
async def calendar_report(request: Request):
    if not _calendar_ok(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        text = gcal.report_text(await request.json())
    except ValueError:
        return JSONResponse({"error": "bad json"}, status_code=400)
    if text and config.OWNER_CHAT_ID:
        zalo.send_message(config.OWNER_CHAT_ID, text)
    return {"sent": bool(text)}


@app.api_route("/api/tick", methods=["GET", "POST"])
def tick(request: Request):
    if not _cron_ok(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return {"sent": bot.run_tick()}


@app.api_route("/api/morning", methods=["GET", "POST"])
def morning(request: Request):
    if not _cron_ok(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return {"sent": bot.run_once("morning", request.headers.get("ce-id", ""))}


@app.api_route("/api/nag", methods=["GET", "POST"])
def nag(request: Request):
    if not _cron_ok(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return {"sent": bot.run_once("nag", request.headers.get("ce-id", ""))}


@app.api_route("/api/week", methods=["GET", "POST"])
def week(request: Request):
    if not _cron_ok(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return {"sent": bot.run_once("week", request.headers.get("ce-id", ""))}


@app.api_route("/api/lichct", methods=["GET", "POST"])
def lich_cong_tac(request: Request):
    if not _cron_ok(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return {"sent": bot.run_lichct(request.headers.get("ce-id", ""))}


@app.api_route("/api/month", methods=["GET", "POST"])
def month(request: Request):
    if not _cron_ok(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return {"sent": bot.run_once("month", request.headers.get("ce-id", ""))}

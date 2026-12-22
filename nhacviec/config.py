"""Cấu hình đọc từ biến môi trường (đặt trong Vercel > Settings > Environment Variables)."""

import os
from zoneinfo import ZoneInfo


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


ZALO_BOT_TOKEN = _env("ZALO_BOT_TOKEN")
ZALO_WEBHOOK_SECRET = _env("ZALO_WEBHOOK_SECRET")
OWNER_CHAT_ID = _env("OWNER_CHAT_ID")
CRON_SECRET = _env("CRON_SECRET")
# Khóa chung giữa Apps Script trong Gmail và bot. Để trống thì tắt tính năng nhắc Gmail.
GMAIL_SECRET = _env("GMAIL_SECRET")
# Khóa cho Apps Script đồng bộ Google Calendar; để trống thì dùng chung GMAIL_SECRET.
CALENDAR_SECRET = _env("CALENDAR_SECRET") or GMAIL_SECRET

# Nhà cung cấp AI để hiểu câu: "openai" (mặc định) hoặc "anthropic".
AI_PROVIDER = _env("AI_PROVIDER", "openai").lower()
OPENAI_MODEL = _env("OPENAI_MODEL", "gpt-6-luna")
ANTHROPIC_MODEL = _env("ANTHROPIC_MODEL", "claude-opus-5-5")

TZ = ZoneInfo(_env("TIMEZONE", "Asia/Ho_Chi_Minh"))

# Mức nhắc mặc định, tính bằng phút trước hạn: 1440 = 1 ngày, 60 = 1 giờ.
DEFAULT_REMIND_MINUTES = [
    int(x) for x in _env("DEFAULT_REMIND_MINUTES", "1440,60").split(",") if x.strip()
]

# Việc lặp lại mặc định nhắc trước 30 phút và đúng giờ.
REPEAT_REMIND_MINUTES = [
    int(x) for x in _env("REPEAT_REMIND_MINUTES", "30,0").split(",") if x.strip()
]

# Việc chỉ ghi ngày (không lặp lại) được đặt hạn lúc giờ này để có nhắc trước 1 giờ. Để trống thì hạn là cuối ngày.
DEFAULT_TASK_TIME = _env("DEFAULT_TASK_TIME", "17:00")

# Giờ yên tĩnh: không gửi nhắc từ QUIET_START giờ đến QUIET_END giờ.
QUIET_START = int(_env("QUIET_START", "21"))
QUIET_END = int(_env("QUIET_END", "5"))

# Nơi lưu dữ liệu. Upstash (REST): Vercel Marketplace đặt KV_REST_API_*, Upstash đặt UPSTASH_REDIS_REST_*.
# Redis thường (giao thức redis:// hoặc rediss://, ví dụ "Redis" trên Vercel Marketplace): REDIS_URL hoặc KV_URL.
REST_URL = _env("KV_REST_API_URL") or _env("UPSTASH_REDIS_REST_URL")
REST_TOKEN = _env("KV_REST_API_TOKEN") or _env("UPSTASH_REDIS_REST_TOKEN")
TCP_URL = next((u for u in (_env("REDIS_URL"), _env("KV_URL")) if u.startswith(("redis://", "rediss://"))), "")

# Giá AI để ước tính chi phí, USD cho mỗi 1 triệu token. Mặc định là giá gpt-6-luna
# (https://developers.openai.com/api/docs/pricing). Đổi mô hình thì sửa hai biến này.
PRICE_INPUT_PER_M = float(_env("PRICE_INPUT_PER_M", "0.10"))
PRICE_OUTPUT_PER_M = float(_env("PRICE_OUTPUT_PER_M", "0.50"))
# Tỷ giá quy đổi sang VND (Vietcombank bán ra 17/12/2026 khoảng 26.260).
USD_VND = float(_env("USD_VND", "26300"))

# Thư có tiêu đề chứa các cụm này không được gửi sang Zalo (mã OTP, mã xác thực...).
GMAIL_SKIP = [
    x.strip().lower()
    for x in _env("GMAIL_SKIP", "otp,mã xác thực,mã xác minh,mã xác nhận,mật khẩu một lần,"
                  "verification code,security code,one-time").split(",")
    if x.strip()
]

# Lịch công tác của trường: trang danh mục, số tuần mới nhất cần đọc, cụm từ cần theo dõi, mức nhắc.
LICH_CT_URL = _env("LICH_CT_URL",
                   "https://vcns.tdmu.edu.vn/danh-muc/lich-cong-tac/03f783d0-cfbb-4ddb-a055-5d1e344fa712")
LICH_CT_WEEKS = int(_env("LICH_CT_WEEKS", "2"))
LICH_CT_KEYWORDS = [
    x.strip() for x in _env("LICH_CT_KEYWORDS", "Nguyễn Trung Kiệt,Lãnh đạo các CTĐT,Lãnh đạo chương trình,"
                            "Toàn thể Giảng viên Viện Công nghệ số").split(",") if x.strip()
]
LICH_CT_REMIND_MINUTES = [int(x) for x in _env("LICH_CT_REMIND_MINUTES", "180").split(",") if x.strip()]

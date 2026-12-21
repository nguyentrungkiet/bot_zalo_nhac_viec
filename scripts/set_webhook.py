"""Đăng ký webhook cho Zalo Bot sau khi triển khai lên Vercel.

Cách dùng (token và secret lấy từ biến môi trường, không ghi vào mã):
    ZALO_BOT_TOKEN=... ZALO_WEBHOOK_SECRET=... python scripts/set_webhook.py https://<tên-dự-án>.vercel.app
"""

import os
import sys

import httpx

API = "https://bot-api.zaloplatforms.com/bot{token}/{method}"


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    token = os.environ["ZALO_BOT_TOKEN"]
    secret = os.environ["ZALO_WEBHOOK_SECRET"]
    url = sys.argv[1].rstrip("/") + "/api/zalo"
    r = httpx.post(API.format(token=token, method="setWebhook"),
                   json={"url": url, "secret_token": secret}, timeout=20)
    print(r.json())
    print(httpx.post(API.format(token=token, method="getWebhookInfo"), timeout=20).json())


if __name__ == "__main__":
    main()

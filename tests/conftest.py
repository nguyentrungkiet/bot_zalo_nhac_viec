import os

os.environ.setdefault("OWNER_CHAT_ID", "owner123")
os.environ.setdefault("CRON_SECRET", "cron-secret-for-tests")
os.environ.setdefault("ZALO_WEBHOOK_SECRET", "webhook-secret")
for k in ("KV_REST_API_URL", "UPSTASH_REDIS_REST_URL", "REDIS_URL", "KV_URL"):
    os.environ.pop(k, None)

import pytest  # noqa: E402

from nhacviec import store, zalo  # noqa: E402


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    store._client = store.MemoryRedis()
    sent = []
    monkeypatch.setattr(zalo, "send_message", lambda chat_id, text: sent.append((chat_id, text)))
    return sent

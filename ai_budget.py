"""Reserve a call immediately before provider dispatch, never on a cache hit."""
import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

KST = timezone(timedelta(hours=9))


def reserve(store, member, kind):
    writing = kind == "writing"
    setting = ("MEMBER" if member else "FREE") + ("_WRITING" if writing else "_AI")
    limit = int(os.getenv("TOPIK_" + setting + "_DAILY", (3 if member else 0) if writing else (50 if member else 3)))
    day = datetime.now(KST).date().isoformat()
    category = "writing" if writing else "lesson"
    with store.locked():
        usage = store.read("daily_usage", {})
        if usage.get("date") != day:
            usage = {"date": day}
        if usage.get(category, 0) >= limit:
            raise HTTPException(429, "今日 AI 可用次数已用完，仍可查看已有解析。")
        usage[category] = usage.get(category, 0) + 1
        store.write("daily_usage", usage)

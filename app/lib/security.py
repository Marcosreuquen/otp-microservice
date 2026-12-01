"""Fail-closed rate limits and one-use TOTP verification."""

import time
from uuid import UUID

import pyotp
from fastapi import HTTPException
from redis.asyncio import Redis

_RATE_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return count
"""


async def rate_limit(redis: Redis, key: str, limit: int, seconds: int = 60) -> None:
    try:
        count = await redis.eval(_RATE_SCRIPT, 1, key, seconds)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Security service unavailable") from exc
    if count > limit:
        raise HTTPException(status_code=429, detail="Too many requests")


async def consume_totp(
    redis: Redis, user_id: str, app_id: UUID | str, secret: str, code: str
) -> bool:
    now = int(time.time())
    if not pyotp.TOTP(secret).verify(code, for_time=now):
        return False
    try:
        return bool(
            await redis.set(f"used-otp:{user_id}:{app_id}:{now // 30}", "1", ex=90, nx=True)
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Security service unavailable") from exc

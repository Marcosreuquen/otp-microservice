"""Run real Redis integration tests when TEST_REDIS_URL is configured."""

import asyncio
import os
from uuid import uuid4

import pyotp
import pytest
import pytest_asyncio
from fastapi import HTTPException
from redis.asyncio import Redis

from app.lib.security import consume_totp, rate_limit
from app.services.challenges import _VERIFY_SCRIPT


@pytest_asyncio.fixture
async def real_redis():
    url = os.environ.get("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL to run the real Redis integration tests")
    client = Redis.from_url(url, decode_responses=True)
    await client.ping()
    try:
        yield client
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_rate_limit_expires(real_redis):
    key = f"test:rate:{uuid4()}"
    try:
        await rate_limit(real_redis, key, 1, seconds=1)
        assert await real_redis.pttl(key) > 0
        with pytest.raises(HTTPException) as exc:
            await rate_limit(real_redis, key, 1, seconds=1)
        assert exc.value.status_code == 429
        await asyncio.sleep(1.1)
        await rate_limit(real_redis, key, 1, seconds=1)
    finally:
        await real_redis.delete(key)


@pytest.mark.asyncio
async def test_challenge_and_totp_are_consumed_once_concurrently(real_redis):
    app_id, user_id = str(uuid4()), str(uuid4())
    challenge_key = f"test:challenge:{uuid4()}"
    secret = pyotp.random_base32()
    code = pyotp.TOTP(secret).now()
    try:
        await real_redis.set(challenge_key, "digest", ex=60)
        results = await asyncio.gather(
            *[real_redis.eval(_VERIFY_SCRIPT, 1, challenge_key, "digest") for _ in range(2)]
        )
        assert sorted(results) == [0, 1]
        results = await asyncio.gather(
            *[consume_totp(real_redis, user_id, app_id, secret, code) for _ in range(2)]
        )
        assert sorted(results) == [False, True]
    finally:
        await real_redis.delete(challenge_key)
        async for key in real_redis.scan_iter(f"used-otp:{user_id}:{app_id}:*"):
            await real_redis.delete(key)

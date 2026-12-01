"""Delivery and single-use verification of challenges."""

import hashlib
import hmac
import secrets
from uuid import UUID, uuid4

from fastapi import HTTPException
from redis.asyncio import Redis
from starlette.concurrency import run_in_threadpool

from app.lib.resend import get_template, send_email
from app.lib.security import rate_limit
from app.lib.twilio import send_sms, send_whatsapp
from app.models.tables import ClientApplication
from app.schemas.integration import ChallengeRequest, ChallengeVerify
from app.utils.errors import Unauthorized, require
from config import settings

_VERIFY_SCRIPT = """
local value = redis.call('GET', KEYS[1])
if not value then return 0 end
if value ~= ARGV[1] then return 0 end
redis.call('DEL', KEYS[1])
return 1
"""


def user_key(user_id: str) -> str:
    return hashlib.sha256(user_id.encode()).hexdigest()


def challenge_key(app_id: UUID, challenge_id: UUID) -> str:
    return f"otp:challenge:{app_id}:{challenge_id}"


def digest_challenge(challenge_id: UUID, subject: str, code: str) -> str:
    message = f"{challenge_id}:{user_key(subject)}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


async def create(
    body: ChallengeRequest, app: ClientApplication, redis: Redis
) -> dict[str, UUID | int]:
    await rate_limit(redis, f"otp:send-app:{app.id}", 60)
    await rate_limit(redis, f"otp:send-user:{app.id}:{user_key(body.external_user_id)}", 3)
    challenge_id = uuid4()
    code = f"{secrets.randbelow(1_000_000):06d}"
    key = challenge_key(app.id, challenge_id)
    try:
        await redis.set(key, digest_challenge(challenge_id, body.external_user_id, code), ex=300)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Security service unavailable") from exc
    if body.channel == "email":
        result = await run_in_threadpool(
            send_email,
            to=body.destination,
            subject=f"Your verification code for {app.name}",
            body=get_template(app.name, code),
        )
    elif body.channel == "sms":
        result = await run_in_threadpool(
            send_sms, to=body.destination, body=f"Your verification code for {app.name} is: {code}"
        )
    else:
        result = await run_in_threadpool(send_whatsapp, to=body.destination, code=code)
    if not result:
        try:
            await redis.delete(key)
        except Exception:
            # The key remains time-limited even if Redis becomes unavailable.
            pass
        raise HTTPException(status_code=502, detail="OTP delivery failed")
    return {"challenge_id": challenge_id, "expires_in": 300}


async def verify(body: ChallengeVerify, app: ClientApplication, redis: Redis) -> None:
    await rate_limit(redis, f"otp:challenge-verify:{app.id}:{body.challenge_id}", 10)
    try:
        result = await redis.eval(
            _VERIFY_SCRIPT,
            1,
            challenge_key(app.id, body.challenge_id),
            digest_challenge(body.challenge_id, body.external_user_id, body.code),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Security service unavailable") from exc
    require(result == 1, Unauthorized("Invalid, expired or already used OTP"))

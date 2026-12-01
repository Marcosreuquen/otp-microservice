"""Backend-to-backend OTP API. Credentials never reach end users."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from redis.asyncio import Redis
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool

from app.lib.cache import get_redis
from app.lib.client_auth import authenticate_client
from app.lib.security import consume_totp, rate_limit
from app.models.db import get_session
from app.models.tables import ClientApplication
from app.schemas.integration import ChallengeRequest, ChallengeVerify, EndUser, TotpCode
from app.services import challenges, totp
from app.utils.errors import Unauthorized, require

router = APIRouter(prefix="/integration", tags=["application integration"])


@router.post("/totp/enroll", status_code=status.HTTP_201_CREATED)
def enroll(
    body: EndUser,
    response: Response,
    app: ClientApplication = Depends(authenticate_client),
    session: Session = Depends(get_session),
) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "provisioning_uri": totp.enroll(session, app, body.external_user_id),
        "status": "pending",
    }


@router.post("/totp/activate")
async def activate(
    body: TotpCode,
    app: ClientApplication = Depends(authenticate_client),
    session: Session = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> dict[str, bool]:
    subject = challenges.user_key(body.external_user_id)
    await rate_limit(redis, f"otp:activate:{app.id}:{subject}", 10)
    secret = await run_in_threadpool(
        totp.secret_for, session, app.id, body.external_user_id, active=False
    )
    require(
        await consume_totp(redis, subject, app.id, secret, body.code),
        Unauthorized("Invalid or already used OTP"),
    )
    await run_in_threadpool(totp.activate, session, app.id, body.external_user_id)
    return {"success": True}


@router.post("/totp/verify")
async def verify_totp(
    body: TotpCode,
    app: ClientApplication = Depends(authenticate_client),
    session: Session = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> dict[str, bool]:
    subject = challenges.user_key(body.external_user_id)
    await rate_limit(redis, f"otp:verify:{app.id}:{subject}", 10)
    secret = await run_in_threadpool(
        totp.secret_for, session, app.id, body.external_user_id, active=True
    )
    require(
        await consume_totp(redis, subject, app.id, secret, body.code),
        Unauthorized("Invalid or already used OTP"),
    )
    return {"success": True}


@router.delete("/totp/enrollment")
def delete_enrollment(
    body: EndUser,
    app: ClientApplication = Depends(authenticate_client),
    session: Session = Depends(get_session),
) -> dict[str, bool]:
    totp.delete(session, app.id, body.external_user_id)
    return {"deleted": True}


@router.post("/challenges", status_code=status.HTTP_201_CREATED)
async def create_challenge(
    body: ChallengeRequest,
    app: ClientApplication = Depends(authenticate_client),
    redis: Redis = Depends(get_redis),
) -> dict[str, UUID | int]:
    return await challenges.create(body, app, redis)


@router.post("/challenges/verify")
async def verify_challenge(
    body: ChallengeVerify,
    app: ClientApplication = Depends(authenticate_client),
    redis: Redis = Depends(get_redis),
) -> dict[str, bool]:
    await challenges.verify(body, app, redis)
    return {"success": True}

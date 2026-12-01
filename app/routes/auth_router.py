import hashlib
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool

from app.controllers import auth_controller, user_controller
from app.lib import jwt, oauth
from app.lib.cache import get_redis
from app.lib.security import rate_limit
from app.models.db import get_session
from app.models.tables import Auth, User
from app.schemas import schemas
from app.utils.errors import Conflict, Unauthorized, require

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/", status_code=status.HTTP_201_CREATED, response_model=schemas.UserResponse)
def create_user(user: schemas.CreateUser, session: Session = Depends(get_session)) -> User:
    password_hash = jwt.hash(user.password)
    new_user = User.model_validate(user)
    session.add(new_user)
    try:
        session.flush()
        session.add(
            Auth(
                user_id=new_user.id,
                password_hash=password_hash,
                token_type="bearer",
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("User already exists") from exc
    session.refresh(new_user)
    return new_user


def authenticate_user(credentials: schemas.UserCredentials, session: Session) -> UUID | None:
    """Perform synchronous database and password work outside the event loop."""
    user = user_controller.get_user(credentials.username, session)
    if user is None:
        return None
    auth_record = auth_controller.get_auth_record(user.id, session)
    if not auth_record or not auth_record.password_hash:
        return None
    return user.id if jwt.verify(credentials.password, auth_record.password_hash) else None


@router.post("/login", response_model=schemas.Token)
async def login(
    user_credentials: schemas.UserCredentials,
    request: Request,
    db: Session = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> dict[str, str]:
    username_key = hashlib.sha256(user_credentials.username.casefold().encode()).hexdigest()
    await rate_limit(redis, f"login:{username_key}", 10)
    user_id = await run_in_threadpool(authenticate_user, user_credentials, db)
    require(user_id, Unauthorized("Invalid credentials"))
    return {
        "access_token": oauth.create_access_token(data={"user_id": str(user_id)}),
        "token_type": "bearer",
    }


@router.post("/recovery", status_code=status.HTTP_501_NOT_IMPLEMENTED)
async def recovery_auth() -> dict[str, str]:
    return {"detail": "Account recovery is not implemented"}

from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt

from app.schemas.schemas import TokenData
from app.utils.errors import BadRequest, Unauthorized
from config import settings


def create_access_token(data: dict[str, str]) -> str:
    subject = data.get("user_id") or data.get("sub")
    if not subject:
        raise ValueError("A user ID is required")
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(subject),
            "iat": now,
            "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


def verify_access_token(token: str) -> TokenData:
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
        return TokenData(
            id=UUID(payload["sub"]),
            expiration_date=datetime.fromtimestamp(payload["exp"], timezone.utc),
        )
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError, OverflowError):
        raise Unauthorized("Invalid or expired token")


def get_token(header: str) -> str:
    parts = header.split()
    if len(parts) != 2:
        raise BadRequest("Invalid Authorization header format")
    if parts[0].lower() != "bearer" or not parts[1]:
        raise Unauthorized("Invalid token")
    return parts[1]

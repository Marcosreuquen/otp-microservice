import hashlib
import hmac
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header
from sqlmodel import Session

from app.models.db import get_session
from app.models.tables import ClientApplication
from app.utils.errors import Unauthorized


def authenticate_client(
    x_app_id: Annotated[UUID, Header()],
    x_api_key: Annotated[str, Header()],
    session: Session = Depends(get_session),
) -> ClientApplication:
    app = session.get(ClientApplication, x_app_id)
    supplied = hashlib.sha256(x_api_key.encode()).hexdigest()
    expected = app.api_key_hash if app else "0" * 64
    if not hmac.compare_digest(supplied, expected) or not app:
        raise Unauthorized("Invalid application credentials")
    return app

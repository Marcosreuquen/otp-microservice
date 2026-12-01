import hashlib
import secrets
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models.db import get_session
from app.models.tables import ClientApplication, TotpEnrollment
from app.schemas.schemas import CreateApp, UpdateApp
from app.utils.decorators import require_authentication
from app.utils.errors import Conflict, NotFound, require

router = APIRouter(prefix="/app", tags=["owner applications"])


def new_key() -> str:
    return "otp_" + secrets.token_urlsafe(32)


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def owned(app_id: UUID, owner_id: UUID, session: Session) -> ClientApplication:
    app = session.exec(
        select(ClientApplication).where(
            ClientApplication.id == app_id, ClientApplication.owner_id == owner_id
        )
    ).first()
    if app is None:
        raise NotFound("Application not found")
    return app


def public(app: ClientApplication) -> dict[str, Any]:
    return {"id": app.id, "name": app.name, "owner_id": app.owner_id, "created_at": app.created_at}


@router.post("/", status_code=status.HTTP_201_CREATED)
@require_authentication
def create_app(
    body: CreateApp, request: Request, response: Response, session: Session = Depends(get_session)
) -> dict[str, Any]:
    require(
        not session.exec(
            select(ClientApplication).where(
                ClientApplication.owner_id == request.state.user_id,
                ClientApplication.name == body.name,
            )
        ).first(),
        Conflict("Application already exists"),
    )
    response.headers["Cache-Control"] = "no-store"
    key = new_key()
    app = ClientApplication(
        owner_id=request.state.user_id, name=body.name, api_key_hash=key_hash(key)
    )
    session.add(app)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("Application already exists") from exc
    session.refresh(app)
    return {**public(app), "api_key": key}


@router.get("/")
@require_authentication
def list_apps(request: Request, session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return [
        public(a)
        for a in session.exec(
            select(ClientApplication).where(ClientApplication.owner_id == request.state.user_id)
        ).all()
    ]


@router.get("/{app_id}")
@require_authentication
def get_app(
    app_id: UUID, request: Request, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return public(owned(app_id, request.state.user_id, session))


@router.put("/{app_id}")
@require_authentication
def update_app(
    app_id: UUID, body: UpdateApp, request: Request, session: Session = Depends(get_session)
) -> dict[str, Any]:
    app = owned(app_id, request.state.user_id, session)
    require(
        not session.exec(
            select(ClientApplication).where(
                ClientApplication.owner_id == request.state.user_id,
                ClientApplication.name == body.name,
                ClientApplication.id != app_id,
            )
        ).first(),
        Conflict("Application already exists"),
    )
    app.name = body.name
    session.add(app)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("Application already exists") from exc
    session.refresh(app)
    return public(app)


@router.delete("/{app_id}")
@require_authentication
def delete_app(
    app_id: UUID, request: Request, session: Session = Depends(get_session)
) -> dict[str, bool]:
    app = owned(app_id, request.state.user_id, session)
    for enrollment in session.exec(
        select(TotpEnrollment).where(TotpEnrollment.app_id == app_id)
    ).all():
        session.delete(enrollment)
    session.delete(app)
    session.commit()
    return {"deleted": True}


@router.put("/{app_id}/api-key")
@require_authentication
def rotate_key(
    app_id: UUID, request: Request, response: Response, session: Session = Depends(get_session)
) -> dict[str, UUID | str]:
    app = owned(app_id, request.state.user_id, session)
    response.headers["Cache-Control"] = "no-store"
    key = new_key()
    app.api_key_hash = key_hash(key)
    session.add(app)
    session.commit()
    return {"app_id": app.id, "api_key": key}

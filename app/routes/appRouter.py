import hashlib
import secrets
from uuid import UUID
from fastapi import APIRouter, Depends, Request, Response, status
from sqlmodel import Session, select
from sqlalchemy.exc import IntegrityError
from app.models.db import get_session
from app.models.tables import ClientApplication, TotpEnrollment
from app.schemas.schemas import CreateApp, UpdateApp
from app.utils.decorators import RequiresAuthentication
from app.utils.errors import require, NotFound, Conflict

router = APIRouter(prefix='/app', tags=['owner applications'])

def new_key():
    return 'otp_' + secrets.token_urlsafe(32)

def key_hash(key: str):
    return hashlib.sha256(key.encode()).hexdigest()

def owned(app_id, owner_id, session):
    app = session.exec(select(ClientApplication).where(ClientApplication.id == app_id, ClientApplication.owner_id == owner_id)).first()
    require(app, NotFound('Application not found'))
    return app

def public(app):
    return {'id': app.id, 'name': app.name, 'owner_id': app.owner_id, 'created_at': app.created_at}

@router.post('/', status_code=status.HTTP_201_CREATED)
@RequiresAuthentication
def create_app(body: CreateApp, request: Request, response: Response, session: Session = Depends(get_session)):
    require(not session.exec(select(ClientApplication).where(ClientApplication.owner_id == request.state.user_id, ClientApplication.name == body.name)).first(), Conflict('Application already exists'))
    response.headers['Cache-Control'] = 'no-store'
    key = new_key()
    app = ClientApplication(owner_id=request.state.user_id, name=body.name, api_key_hash=key_hash(key))
    session.add(app)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict('Application already exists') from exc
    session.refresh(app)
    return {**public(app), 'api_key': key}

@router.get('/')
@RequiresAuthentication
def list_apps(request: Request, session: Session = Depends(get_session)):
    return [public(a) for a in session.exec(select(ClientApplication).where(ClientApplication.owner_id == request.state.user_id)).all()]

@router.get('/{app_id}')
@RequiresAuthentication
def get_app(app_id: UUID, request: Request, session: Session = Depends(get_session)):
    return public(owned(app_id, request.state.user_id, session))

@router.put('/{app_id}')
@RequiresAuthentication
def update_app(app_id: UUID, body: UpdateApp, request: Request, session: Session = Depends(get_session)):
    app = owned(app_id, request.state.user_id, session)
    require(not session.exec(select(ClientApplication).where(ClientApplication.owner_id == request.state.user_id, ClientApplication.name == body.name, ClientApplication.id != app_id)).first(), Conflict('Application already exists'))
    app.name = body.name; session.add(app)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict('Application already exists') from exc
    session.refresh(app)
    return public(app)

@router.delete('/{app_id}')
@RequiresAuthentication
def delete_app(app_id: UUID, request: Request, session: Session = Depends(get_session)):
    app = owned(app_id, request.state.user_id, session)
    for enrollment in session.exec(select(TotpEnrollment).where(TotpEnrollment.app_id == app_id)).all():
        session.delete(enrollment)
    session.delete(app); session.commit()
    return {'deleted': True}

@router.put('/{app_id}/api-key')
@RequiresAuthentication
def rotate_key(app_id: UUID, request: Request, response: Response, session: Session = Depends(get_session)):
    app = owned(app_id, request.state.user_id, session)
    response.headers['Cache-Control'] = 'no-store'
    key = new_key(); app.api_key_hash = key_hash(key); session.add(app); session.commit()
    return {'app_id': app.id, 'api_key': key}

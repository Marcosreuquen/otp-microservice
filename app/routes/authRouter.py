import hashlib
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, status, Depends, Request
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool
from app.controllers import authController, userController
from app.lib import jwt, oauth
from app.lib.cache import get_redis
from app.lib.security import rate_limit
from app.models.db import get_session
from app.models.tables import User, Auth
from app.schemas import schemas
from app.utils.errors import require, Conflict, Unauthorized

router = APIRouter(prefix='/auth', tags=['auth'])

@router.post('/', status_code=status.HTTP_201_CREATED, response_model=schemas.UserResponse)
def create_user(user: schemas.CreateUser, session: Session = Depends(get_session)):
    password_hash = jwt.hash(user.password)
    new_user = User.model_validate(user)
    session.add(new_user)
    try:
        session.flush()
        session.add(Auth(user_id=new_user.id, password_hash=password_hash, token_type='bearer', expires_at=datetime.now(timezone.utc) + timedelta(days=30)))
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict('User already exists') from exc
    session.refresh(new_user)
    return new_user

@router.post('/login', response_model=schemas.Token)
async def login(user_credentials: schemas.UserCredentials, request: Request, db: Session = Depends(get_session), redis=Depends(get_redis)):
    username_key = hashlib.sha256(user_credentials.username.casefold().encode()).hexdigest()
    await rate_limit(redis, f'login:{username_key}', 10)
    user = userController.get_user(user_credentials.username, db)
    auth_record = authController.get_auth_record(user.id, db) if user else None
    verified = await run_in_threadpool(jwt.verify, user_credentials.password, auth_record.password_hash) if auth_record and auth_record.password_hash else False
    require(verified, Unauthorized('Invalid credentials'))
    return {'access_token': oauth.create_access_token(data={'user_id': str(user.id)}), 'token_type': 'bearer'}

@router.post('/recovery', status_code=status.HTTP_501_NOT_IMPLEMENTED)
async def recovery_auth():
    return {'detail': 'Account recovery is not implemented'}

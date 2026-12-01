"""Backend-to-backend OTP API. Application credentials never reach end users."""
import hashlib
import hmac
import secrets
from typing import Literal
from uuid import UUID, uuid4

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select
from starlette.concurrency import run_in_threadpool

from app.lib.cache import get_redis
from app.lib.client_auth import authenticate_client
from app.lib.resend import get_template, send_email
from app.lib.security import consume_totp, rate_limit
from app.lib.twilio import send_sms, send_whatsapp
from app.models.db import get_session
from app.models.tables import ClientApplication, TotpEnrollment
from app.utils.errors import Conflict, NotFound, Unauthorized, require
from config import settings

router = APIRouter(prefix='/integration', tags=['application integration'])

class EndUser(BaseModel):
    external_user_id: str = Field(min_length=1, max_length=128, pattern=r'^\S(?:.*\S)?$')

class TotpCode(EndUser):
    code: str = Field(pattern=r'^\d{6}$')

class ChallengeRequest(EndUser):
    channel: Literal['email', 'sms', 'whatsapp']
    destination: str = Field(min_length=3, max_length=254)

    @model_validator(mode='after')
    def valid_destination(self):
        from pydantic import TypeAdapter
        if self.channel == 'email':
            self.destination = str(TypeAdapter(EmailStr).validate_python(self.destination))
        elif not (self.destination.startswith('+') and self.destination[1:].isdigit() and 8 <= len(self.destination) <= 16):
            raise ValueError('Phone numbers must use E.164 format')
        return self

class ChallengeVerify(EndUser):
    challenge_id: UUID
    code: str = Field(pattern=r'^\d{6}$')


def encryptor():
    try:
        return Fernet(settings.OTP_ENCRYPTION_KEY.encode())
    except (ValueError, TypeError):
        raise HTTPException(status_code=503, detail='OTP encryption is not configured')


def user_key(user_id):
    return hashlib.sha256(user_id.encode()).hexdigest()


def get_enrollment(session, app, external_user_id):
    result = session.exec(select(TotpEnrollment).where(TotpEnrollment.app_id == app.id, TotpEnrollment.external_user_id == external_user_id)).first()
    require(result, NotFound('OTP enrollment not found'))
    return result


def secret_for(enrollment):
    try:
        return encryptor().decrypt(enrollment.encrypted_secret.encode()).decode()
    except (InvalidToken, ValueError):
        raise HTTPException(status_code=503, detail='OTP secret cannot be decrypted')

@router.post('/totp/enroll', status_code=status.HTTP_201_CREATED)
def enroll(body: EndUser, response: Response, app: ClientApplication = Depends(authenticate_client), session: Session = Depends(get_session)):
    exists = session.exec(select(TotpEnrollment).where(TotpEnrollment.app_id == app.id, TotpEnrollment.external_user_id == body.external_user_id)).first()
    require(not exists, Conflict('OTP enrollment already exists'))
    response.headers['Cache-Control'] = 'no-store'
    secret = pyotp.random_base32()
    enrollment = TotpEnrollment(app_id=app.id, external_user_id=body.external_user_id, encrypted_secret=encryptor().encrypt(secret.encode()).decode())
    session.add(enrollment)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict('OTP enrollment already exists') from exc
    return {'provisioning_uri': pyotp.TOTP(secret).provisioning_uri(name=body.external_user_id, issuer_name=app.name), 'status': 'pending'}

@router.post('/totp/activate')
async def activate(body: TotpCode, app: ClientApplication = Depends(authenticate_client), session: Session = Depends(get_session), redis=Depends(get_redis)):
    await rate_limit(redis, f'otp:activate:{app.id}:{user_key(body.external_user_id)}', 10)
    entry = get_enrollment(session, app, body.external_user_id)
    require(not entry.enabled, Conflict('OTP already active'))
    require(await consume_totp(redis, user_key(body.external_user_id), app.id, secret_for(entry), body.code), Unauthorized('Invalid or already used OTP'))
    entry.enabled = True; session.add(entry); session.commit()
    return {'success': True}

@router.post('/totp/verify')
async def verify_totp(body: TotpCode, app: ClientApplication = Depends(authenticate_client), session: Session = Depends(get_session), redis=Depends(get_redis)):
    await rate_limit(redis, f'otp:verify:{app.id}:{user_key(body.external_user_id)}', 10)
    entry = get_enrollment(session, app, body.external_user_id)
    require(entry.enabled, NotFound('Enabled OTP enrollment not found'))
    require(await consume_totp(redis, user_key(body.external_user_id), app.id, secret_for(entry), body.code), Unauthorized('Invalid or already used OTP'))
    return {'success': True}

@router.delete('/totp/enrollment')
def delete_enrollment(body: EndUser, app: ClientApplication = Depends(authenticate_client), session: Session = Depends(get_session)):
    entry = get_enrollment(session, app, body.external_user_id)
    session.delete(entry); session.commit()
    return {'deleted': True}

_VERIFY_SCRIPT = """
local value = redis.call('GET', KEYS[1])
if not value then return 0 end
if value ~= ARGV[1] then return 0 end
redis.call('DEL', KEYS[1])
return 1
"""

def challenge_key(app_id, challenge_id):
    return f'otp:challenge:{app_id}:{challenge_id}'

def digest_challenge(challenge_id, subject, code):
    message = f'{challenge_id}:{user_key(subject)}:{code}'.encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()

@router.post('/challenges', status_code=status.HTTP_201_CREATED)
async def create_challenge(body: ChallengeRequest, app: ClientApplication = Depends(authenticate_client), redis=Depends(get_redis)):
    await rate_limit(redis, f'otp:send-app:{app.id}', 60)
    await rate_limit(redis, f'otp:send-user:{app.id}:{user_key(body.external_user_id)}', 3)
    challenge_id = uuid4()
    code = f'{secrets.randbelow(1_000_000):06d}'
    key = challenge_key(app.id, challenge_id)
    try:
        await redis.set(key, digest_challenge(challenge_id, body.external_user_id, code), ex=300)
    except Exception as exc:
        raise HTTPException(status_code=503, detail='Security service unavailable') from exc
    if body.channel == 'email':
        result = await run_in_threadpool(send_email, to=body.destination, subject=f'Your verification code for {app.name}', body=get_template(app.name, code))
    elif body.channel == 'sms':
        result = await run_in_threadpool(send_sms, to=body.destination, body=f'Your verification code for {app.name} is: {code}')
    else:
        result = await run_in_threadpool(send_whatsapp, to=body.destination, code=code)
    if not result:
        try:
            await redis.delete(key)
        finally:
            raise HTTPException(status_code=502, detail='OTP delivery failed')
    return {'challenge_id': challenge_id, 'expires_in': 300}

@router.post('/challenges/verify')
async def verify_challenge(body: ChallengeVerify, app: ClientApplication = Depends(authenticate_client), redis=Depends(get_redis)):
    await rate_limit(redis, f'otp:challenge-verify:{app.id}:{body.challenge_id}', 10)
    try:
        result = await redis.eval(_VERIFY_SCRIPT, 1, challenge_key(app.id, body.challenge_id), digest_challenge(body.challenge_id, body.external_user_id, body.code))
    except Exception as exc:
        raise HTTPException(status_code=503, detail='Security service unavailable') from exc
    require(result == 1, Unauthorized('Invalid, expired or already used OTP'))
    return {'success': True}

from fastapi import APIRouter, Depends, Request
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool
from uuid import UUID
from app.controllers.authServiceController import get_service_with_user_and_app
from app.lib.cache import get_redis
from app.lib.otp import generate_otp as generate_otp_code
from app.lib.resend import send_email, get_template
from app.lib.security import consume_totp, rate_limit
from app.lib.twilio import send_sms, send_whatsapp
from app.models.db import get_session
from app.schemas import schemas
from app.utils.decorators import RequiresAuthentication
from app.utils.errors import require, NotFound, Unauthorized, InternalError

router = APIRouter(prefix='/code', tags=['code'])

def active_service(user_id, app_id, session):
    service = get_service_with_user_and_app(user_id, app_id, session)
    require(service and service.AuthService.enabled, NotFound('Enabled OTP service not found'))
    return service

@router.get('/generate/{app_id}')
@RequiresAuthentication
async def generate_code(app_id: UUID, request: Request, session: Session = Depends(get_session), redis=Depends(get_redis)):
    user_id = request.state.user_id
    await rate_limit(redis, f'rate:{user_id}:{app_id}', 5)
    service = active_service(user_id, app_id, session)
    return {'code': generate_otp_code(service.AuthService.otp_secret)}

@router.post('/sms')
@RequiresAuthentication
async def send_sms_otp(body: schemas.BodyWithAppId, request: Request, session: Session = Depends(get_session), redis=Depends(get_redis)):
    user_id = request.state.user_id
    await rate_limit(redis, f'sms_rate:{user_id}:{body.app_id}', 3)
    service = active_service(user_id, body.app_id, session)
    require(service.User.phone_number, NotFound('Phone number not found'))
    otp = generate_otp_code(service.AuthService.otp_secret)
    message = await run_in_threadpool(send_sms, to=service.User.phone_number, body=f'Your verification code for {service.App.name} is: {otp}')
    require(message, InternalError('Error sending SMS'))
    return {'success': True}

@router.post('/whatsapp')
@RequiresAuthentication
async def send_whatsapp_otp(body: schemas.BodyWithAppId, request: Request, session: Session = Depends(get_session), redis=Depends(get_redis)):
    user_id = request.state.user_id
    await rate_limit(redis, f'whatsapp_rate:{user_id}:{body.app_id}', 3)
    service = active_service(user_id, body.app_id, session)
    require(service.User.phone_number, NotFound('Phone number not found'))
    message = await run_in_threadpool(send_whatsapp, to=service.User.phone_number, code=generate_otp_code(service.AuthService.otp_secret))
    require(message, InternalError('Error sending WhatsApp message'))
    return {'success': True}

@router.post('/email')
@RequiresAuthentication
async def send_email_otp(body: schemas.BodyWithAppId, request: Request, session: Session = Depends(get_session), redis=Depends(get_redis)):
    user_id = request.state.user_id
    await rate_limit(redis, f'email_rate:{user_id}:{body.app_id}', 5)
    service = active_service(user_id, body.app_id, session)
    otp = generate_otp_code(service.AuthService.otp_secret)
    response = await run_in_threadpool(send_email, to=service.User.email, subject=f'Your verification code for {service.App.name}', body=get_template(service.App.name, otp))
    require(response, InternalError('Error sending email'))
    return {'success': True}

@router.post('/verify')
@RequiresAuthentication
async def verify_code(body: schemas.VerifyOTP, request: Request, session: Session = Depends(get_session), redis=Depends(get_redis)):
    user_id = request.state.user_id
    await rate_limit(redis, f'verify_rate:{user_id}:{body.app_id}', 10)
    service = active_service(user_id, body.app_id, session)
    valid = await consume_totp(redis, user_id, body.app_id, service.AuthService.otp_secret, body.otp)
    require(valid, Unauthorized('Invalid or already used OTP'))
    return {'success': True}

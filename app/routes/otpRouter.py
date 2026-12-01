from fastapi import APIRouter, Depends, Request, status
from sqlmodel import Session, select
from uuid import UUID

from app.models.db import get_session
from app.models.tables import AuthService, App
from app.utils.decorators import RequiresAuthentication
from app.controllers import authServiceController, userController, appController
from app.schemas import schemas
from app.lib.qr import generate_qr
from app.lib.otp import generate_uri, parse_uri
from app.lib.cache import get_redis
from app.lib.security import consume_totp, rate_limit
from fastapi.responses import StreamingResponse

from app.utils.errors import require, NotFound, Conflict, Unauthorized, BadRequest

router = APIRouter(prefix="/otp", tags=["otp"])

@router.post("/register", status_code=status.HTTP_201_CREATED)
@RequiresAuthentication
def create_user(body: schemas.OTPRegister, request: Request, session: Session = Depends(get_session)):
    user = userController.get_user(body.username, session)
    require(user, NotFound("User not found"))
    require(user.id == request.state.user_id, Unauthorized("Unauthorized"))

    app = appController.get_app_by_id(body.app_id, session)
    require(app and app.owner_id == request.state.user_id, NotFound("App not found"))
    service_record: AuthService = authServiceController.register_otp(body, session, user.id)
    require(service_record, Conflict("User already registered"))

    uri = generate_uri(service_record.otp_secret, app.name, user.username)
    qr = generate_qr(uri)
    return StreamingResponse(qr, media_type="image/png", status_code=status.HTTP_201_CREATED)

@router.put("/disable")
@RequiresAuthentication
async def disable_otp(body: schemas.BodyWithAppId, request: Request, session: Session = Depends(get_session)):
    user_id = request.state.user_id
    app_id = body.app_id
    require(user_id and app_id, Unauthorized("Unauthorized"))

    succeed = authServiceController.disable_otp(user_id, app_id, session)
    return {"success": succeed}

@router.put("/enable")
@RequiresAuthentication
async def enable_otp(body: schemas.BodyWithUri, request: Request, session: Session = Depends(get_session), redis=Depends(get_redis)):
    try:
        parsed_uri = parse_uri(body.uri)
    except (ValueError, TypeError):
        raise BadRequest("Invalid URI")

    user = userController.get_user(parsed_uri.name, session)
    require(user and user.id == request.state.user_id, NotFound("User not found"))

    app = session.exec(select(App).where(App.name == parsed_uri.issuer, App.owner_id == user.id)).first()
    require(app, NotFound("App not found"))

    secret = authServiceController.get_secret(user.id, app.id, session)
    require(parsed_uri.secret == secret, Unauthorized("Invalid URI"))
    await rate_limit(redis, f"enable_rate:{user.id}:{app.id}", 10)
    require(await consume_totp(redis, user.id, app.id, secret, body.code), Unauthorized("Invalid or already used OTP"))
    succeed = authServiceController.enable_otp(user.id, app.id, session)

    return { "success": succeed }

@router.get("/status")
@RequiresAuthentication
async def status_otp(app_id: UUID, request: Request, session: Session = Depends(get_session)):
    user_id = request.state.user_id
    require(app_id and user_id, Unauthorized("Unauthorized"))
    otp_enabled = authServiceController.status_otp(user_id, app_id, session)
    return {"enabled": otp_enabled}

@router.put("/recovery", status_code=status.HTTP_501_NOT_IMPLEMENTED)
@RequiresAuthentication
async def recovery_otp(body: schemas.RecoveryOTPData, request: Request):
    return {"detail": "OTP recovery is not implemented"}

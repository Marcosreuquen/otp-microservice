from pydantic import BaseModel, EmailStr
from typing import Optional
from uuid import UUID
from datetime import datetime

from app.schemas.enums import OtpMethod, RecoveryMethod


class CreateUser(BaseModel):
    email: EmailStr
    password: str
    username: str
    phone_number: Optional[str] = None

class UserResponse(BaseModel):
    id: UUID
    email: EmailStr
    username: str

class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    id: Optional[UUID]
    expiration_date: Optional[datetime]

class UserCredentials(BaseModel):
    username: str
    password: str

class OTPRegister(BaseModel):
    app_id: UUID
    username: str
    otp_method: OtpMethod
    recovery_method: RecoveryMethod

class BodyWithAppId(BaseModel):
    app_id: UUID

class RecoveryOTPData(BaseModel):
    app_id: UUID
    recovery_method: RecoveryMethod
    otp_method: OtpMethod

class CreateApp(BaseModel):
    name: str

class UpdateApp(BaseModel):
    name: str

class VerifyOTP(BaseModel):
    otp: str
    app_id: UUID

class BodyWithUri(BaseModel):
    uri: str
    code: str

class ServiceStatus(BaseModel):
    ok: bool
    latency_ms: float


class Services(BaseModel):
    redis: ServiceStatus
    db: ServiceStatus


class HealthResponse(BaseModel):
    ok: bool
    services: Services

class AppResponse(BaseModel):
    id: UUID
    name: str
    owner_id: UUID

    model_config = {"from_attributes": True}

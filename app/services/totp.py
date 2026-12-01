"""TOTP enrollment and synchronous database operations."""

from uuid import UUID

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models.tables import ClientApplication, TotpEnrollment
from app.utils.errors import Conflict, NotFound, require
from config import settings


def encryptor() -> Fernet:
    try:
        return Fernet(settings.OTP_ENCRYPTION_KEY.encode())
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=503, detail="OTP encryption is not configured") from exc


def get_enrollment(session: Session, app_id: UUID, external_user_id: str) -> TotpEnrollment:
    entry = session.exec(
        select(TotpEnrollment).where(
            TotpEnrollment.app_id == app_id, TotpEnrollment.external_user_id == external_user_id
        )
    ).first()
    if entry is None:
        raise NotFound("OTP enrollment not found")
    return entry


def enroll(session: Session, app: ClientApplication, external_user_id: str) -> str:
    existing = session.exec(
        select(TotpEnrollment).where(
            TotpEnrollment.app_id == app.id, TotpEnrollment.external_user_id == external_user_id
        )
    ).first()
    require(not existing, Conflict("OTP enrollment already exists"))
    secret = pyotp.random_base32()
    session.add(
        TotpEnrollment(
            app_id=app.id,
            external_user_id=external_user_id,
            encrypted_secret=encryptor().encrypt(secret.encode()).decode(),
        )
    )
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("OTP enrollment already exists") from exc
    return pyotp.TOTP(secret).provisioning_uri(name=external_user_id, issuer_name=app.name)


def secret_for(session: Session, app_id: UUID, external_user_id: str, *, active: bool) -> str:
    entry = get_enrollment(session, app_id, external_user_id)
    if active:
        require(entry.enabled, NotFound("Enabled OTP enrollment not found"))
    else:
        require(not entry.enabled, Conflict("OTP already active"))
    try:
        return encryptor().decrypt(entry.encrypted_secret.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise HTTPException(status_code=503, detail="OTP secret cannot be decrypted") from exc


def activate(session: Session, app_id: UUID, external_user_id: str) -> None:
    entry = get_enrollment(session, app_id, external_user_id)
    require(not entry.enabled, Conflict("OTP already active"))
    entry.enabled = True
    session.add(entry)
    session.commit()


def delete(session: Session, app_id: UUID, external_user_id: str) -> None:
    session.delete(get_enrollment(session, app_id, external_user_id))
    session.commit()

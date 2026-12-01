import uuid
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel

from app.schemas.enums import OtpMethod, RecoveryMethod


class User(SQLModel, table=True):
    id: UUID = Field(default_factory=lambda: uuid.uuid4(), primary_key=True)
    username: str = Field(index=True, max_length=50, default=None, unique=True)
    email: str = Field(index=True, unique=True, max_length=100)
    phone_number: str | None = Field(max_length=20, default=None)
    auth_services: list["AuthService"] = Relationship(back_populates="user")
    created_at: datetime | None = Field(default_factory=lambda: datetime.now(timezone.utc))


class App(SQLModel, table=True):
    id: UUID = Field(default_factory=lambda: uuid.uuid4(), primary_key=True)
    name: str = Field(index=True, max_length=100)
    api_key_secret: str = Field(index=True, max_length=256)
    owner_id: UUID = Field(foreign_key="user.id", unique=True)
    auth_services: list["AuthService"] = Relationship(back_populates="app")
    created_at: datetime | None = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuthService(SQLModel, table=True):
    id: UUID = Field(default_factory=lambda: uuid.uuid4(), primary_key=True)
    user_id: UUID = Field(foreign_key="user.id", index=True)
    app_id: UUID = Field(foreign_key="app.id", index=True)
    recovery_method: RecoveryMethod = Field(max_length=50)
    otp_method: OtpMethod = Field(max_length=50)
    otp_secret: str = Field(max_length=100)
    enabled: bool = Field(default=False, index=True)
    user: User | None = Relationship(back_populates="auth_services")
    app: App | None = Relationship(back_populates="auth_services")
    expiration_date: datetime | None = Field(
        default_factory=lambda: datetime.now(timezone.utc) + timedelta(days=365)
    )
    created_at: datetime | None = Field(default_factory=lambda: datetime.now(timezone.utc))


class Auth(SQLModel, table=True):
    id: UUID = Field(default_factory=lambda: uuid.uuid4(), primary_key=True)
    user_id: UUID = Field(foreign_key="user.id", unique=True, index=True)
    password_hash: str | None = Field(max_length=256)
    token_type: str | None = Field(default="bearer", nullable=False)
    expires_at: datetime | None = Field(
        default_factory=lambda: datetime.now(timezone.utc) + timedelta(days=90)
    )
    created_at: datetime | None = Field(default_factory=lambda: datetime.now(timezone.utc))


class ClientApplication(SQLModel, table=True):
    """An integration belongs to one owner, independently of end users."""

    __tablename__ = "client_application"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_client_app_owner_name"),)
    id: UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: UUID = Field(foreign_key="user.id", index=True)
    name: str = Field(index=True, max_length=100)
    api_key_hash: str = Field(max_length=64)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TotpEnrollment(SQLModel, table=True):
    __tablename__ = "totp_enrollment"
    __table_args__ = (UniqueConstraint("app_id", "external_user_id", name="uq_totp_app_user"),)
    id: UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    app_id: UUID = Field(foreign_key="client_application.id", index=True)
    external_user_id: str = Field(max_length=128, index=True)
    encrypted_secret: str
    enabled: bool = Field(default=False)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

from uuid import UUID

from sqlmodel import Session, select

from app.models.tables import Auth


def get_auth_record(user_id: UUID, session: Session) -> Auth | None:
    return session.exec(select(Auth).where(Auth.user_id == user_id)).first()

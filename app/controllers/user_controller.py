from sqlmodel import Session, select

from app.models.tables import User


def get_user(username: str, session: Session) -> User | None:
    return session.exec(select(User).where(User.username == username)).first()

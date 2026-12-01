"""Exercise the active owner registration transaction with a real database."""

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.models.tables import Auth, User
from app.routes.auth_router import create_user
from app.schemas.schemas import CreateUser
from app.utils.errors import Conflict


def test_owner_registration_creates_user_and_auth_atomically():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    data = CreateUser(email="test@example.com", password="a-test-password", username="tester")
    with Session(engine) as session:
        user = create_user(data, session)
        assert user.username == "tester"
        assert session.exec(select(Auth).where(Auth.user_id == user.id)).one().password_hash
        with pytest.raises(Conflict):
            create_user(data, session)
        assert len(session.exec(select(User)).all()) == 1
        assert len(session.exec(select(Auth)).all()) == 1
    engine.dispose()

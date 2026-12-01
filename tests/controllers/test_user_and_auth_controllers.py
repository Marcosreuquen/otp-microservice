from unittest.mock import MagicMock
from uuid import UUID

from app.controllers import auth_controller, user_controller


def test_get_user_not_found():
    session = MagicMock()
    session.exec.return_value.first.return_value = None
    assert user_controller.get_user("missing", session) is None


def test_get_auth_record_not_found():
    session = MagicMock()
    session.exec.return_value.first.return_value = None
    assert auth_controller.get_auth_record(UUID(int=1), session) is None

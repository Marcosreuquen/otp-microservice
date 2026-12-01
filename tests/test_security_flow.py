from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import jwt
import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.lib.cache import get_redis
from app.lib.oauth import create_access_token, verify_access_token
from app.main import app
from app.models.db import get_session
from app.models.tables import TotpEnrollment
from app.utils.errors import Unauthorized
from config import settings


class FakeRedis:
    def __init__(self):
        self.counts = {}
        self.values = {}
        self.down = False

    async def eval(self, script, numkeys, key, arg):
        if self.down:
            raise ConnectionError("down")
        if "INCR" in script:
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key]
        if self.values.get(key) != arg:
            return 0
        del self.values[key]
        return 1

    async def set(self, key, value, ex, nx=False):
        if self.down:
            raise ConnectionError("down")
        if nx and key in self.values:
            return None
        self.values[key] = value
        return True

    async def delete(self, key):
        self.values.pop(key, None)


@pytest.fixture(autouse=True)
def strong_test_signing_key(monkeypatch):
    monkeypatch.setattr(settings, "SECRET_KEY", "test-signing-key-with-at-least-32-bytes")


@pytest.fixture
def flow(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    redis = FakeRedis()
    monkeypatch.setattr(settings, "OTP_ENCRYPTION_KEY", Fernet.generate_key().decode())

    def session_override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_redis] = lambda: redis
    yield TestClient(app), engine, redis
    app.dependency_overrides.clear()
    engine.dispose()


def owner(client, username):
    password = "correct horse battery"
    r = client.post(
        "/api/auth/",
        json={"username": username, "email": f"{username}@example.com", "password": password},
    )
    assert r.status_code == 201, r.text
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def new_app(client, owner_headers, name):
    r = client.post("/api/app/", json={"name": name}, headers=owner_headers)
    assert r.status_code == 201, r.text
    return r.json()


def client_headers(data):
    return {"X-App-ID": str(data["id"]), "X-API-Key": data["api_key"]}


def test_owner_client_and_totp_are_isolated(flow):
    client, engine, redis = flow
    alice = owner(client, "alice")
    bob = owner(client, "bob")
    app1 = new_app(client, alice, "App 1")
    app2 = new_app(client, alice, "App 2")
    new_app(client, bob, "App 3")
    assert len(client.get("/api/app/", headers=alice).json()) == 2
    assert client.get("/api/app/" + app1["id"], headers=bob).status_code == 404
    assert "api_key" not in client.get("/api/app/" + app1["id"], headers=alice).json()
    h1 = client_headers(app1)
    h2 = client_headers(app2)
    subject = {"external_user_id": "customer-123"}
    r = client.post("/api/integration/totp/enroll", headers=h1, json=subject)
    assert r.status_code == 201, r.text
    secret = pyotp.parse_uri(r.json()["provisioning_uri"]).secret
    with Session(engine) as session:
        row = session.exec(select(TotpEnrollment)).first()
        assert secret not in row.encrypted_secret
    assert (
        client.post(
            "/api/integration/totp/verify", headers=h2, json={**subject, "code": "123456"}
        ).status_code
        == 404
    )
    with patch("app.lib.security.time.time", return_value=1_800_000_000):
        r = client.post(
            "/api/integration/totp/activate",
            headers=h1,
            json={**subject, "code": pyotp.TOTP(secret).at(1_800_000_000)},
        )
        assert r.status_code == 200, r.text
    with patch("app.lib.security.time.time", return_value=1_800_000_030):
        code = pyotp.TOTP(secret).at(1_800_000_030)
        assert (
            client.post(
                "/api/integration/totp/verify", headers=h1, json={**subject, "code": code}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/integration/totp/verify", headers=h1, json={**subject, "code": code}
            ).status_code
            == 401
        )
        for _ in range(8):
            client.post(
                "/api/integration/totp/verify", headers=h1, json={**subject, "code": "000000"}
            )
        assert (
            client.post(
                "/api/integration/totp/verify", headers=h1, json={**subject, "code": "000000"}
            ).status_code
            == 429
        )
    rotated = client.put("/api/app/" + app1["id"] + "/api-key", headers=alice).json()
    assert client.post("/api/integration/totp/enroll", headers=h1, json=subject).status_code == 401
    h1["X-API-Key"] = rotated["api_key"]
    assert client.post("/api/integration/totp/enroll", headers=h1, json=subject).status_code == 409
    redis.down = True
    assert (
        client.post(
            "/api/integration/totp/verify", headers=h1, json={**subject, "code": "000000"}
        ).status_code
        == 503
    )


def test_delivered_challenge_single_use_and_tenant_isolation(flow):
    client, _, _ = flow
    alice = owner(client, "alice")
    h1 = client_headers(new_app(client, alice, "App 1"))
    h2 = client_headers(new_app(client, alice, "App 2"))
    with (
        patch("app.services.challenges.send_email", return_value={"id": "message"}) as send,
        patch("app.services.challenges.secrets.randbelow", return_value=123456),
    ):
        r = client.post(
            "/api/integration/challenges",
            headers=h1,
            json={
                "external_user_id": "user-1",
                "channel": "email",
                "destination": "person@example.com",
            },
        )
    assert r.status_code == 201, r.text
    assert "code" not in r.json()
    assert send.call_count == 1
    verify = {
        "external_user_id": "user-1",
        "challenge_id": r.json()["challenge_id"],
        "code": "123456",
    }
    assert (
        client.post("/api/integration/challenges/verify", headers=h2, json=verify).status_code
        == 401
    )
    assert (
        client.post(
            "/api/integration/challenges/verify",
            headers=h1,
            json={**verify, "external_user_id": "different"},
        ).status_code
        == 401
    )
    assert (
        client.post("/api/integration/challenges/verify", headers=h1, json=verify).status_code
        == 200
    )
    assert (
        client.post("/api/integration/challenges/verify", headers=h1, json=verify).status_code
        == 401
    )


def test_tokens_require_valid_expiration():
    user_id = uuid4()
    assert verify_access_token(create_access_token({"user_id": str(user_id)})).id == user_id
    token = jwt.encode(
        {"sub": str(user_id), "exp": datetime.now(timezone.utc) - timedelta(seconds=1)},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    with pytest.raises(Unauthorized):
        verify_access_token(token)


def test_missing_encryption_key_and_delivery_failure_are_safe(flow, monkeypatch):
    client, _, redis = flow
    auth = owner(client, "owner")
    info = new_app(client, auth, "Example")
    headers = client_headers(info)
    assert (
        client.post("/api/integration/totp/enroll", json={"external_user_id": "u"}).status_code
        == 422
    )
    monkeypatch.setattr(settings, "OTP_ENCRYPTION_KEY", "")
    assert (
        client.post(
            "/api/integration/totp/enroll", headers=headers, json={"external_user_id": "u"}
        ).status_code
        == 503
    )
    with patch("app.services.challenges.send_email", return_value=None):
        response = client.post(
            "/api/integration/challenges",
            headers=headers,
            json={"external_user_id": "u", "channel": "email", "destination": "u@example.com"},
        )
    assert response.status_code == 502
    assert not any(key.startswith("otp:challenge:") for key in redis.values)

"""The old owner-as-end-user endpoints must not remain exposed."""

from fastapi.testclient import TestClient

from app.main import app


def test_legacy_otp_routes_removed():
    client = TestClient(app)
    assert client.get("/api/code/generate/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.post("/api/otp/register").status_code == 404

"""CORS tests. They use /health, so they do not need the database."""

from fastapi.testclient import TestClient

from app.config import CORS_ORIGINS, DEFAULT_CORS_ORIGINS, parse_cors_origins
from app.main import app

client = TestClient(app)
ALLOWED = "http://localhost:5173"


def preflight(origin: str, method: str = "POST", headers: str = "idempotency-key"):
    return client.options(
        "/transfers",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": headers,
        },
    )


def test_default_allows_only_the_vite_dev_server():
    assert DEFAULT_CORS_ORIGINS == ALLOWED
    # The tests assume the variable is not set when they run.
    assert CORS_ORIGINS == [ALLOWED]


def test_parse_cors_origins_splits_and_trims():
    assert parse_cors_origins(" https://a.example , https://b.example,, ") == [
        "https://a.example",
        "https://b.example",
    ]
    assert parse_cors_origins("") == []


def test_preflight_allows_the_idempotency_key_header():
    response = preflight(ALLOWED)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED
    assert "idempotency-key" in response.headers["access-control-allow-headers"].lower()
    assert "access-control-allow-credentials" not in response.headers


def test_preflight_rejects_other_origins():
    response = preflight("https://evil.example")

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_simple_request_exposes_retry_after_and_no_credentials():
    response = client.get("/health", headers={"Origin": ALLOWED})

    assert response.headers["access-control-allow-origin"] == ALLOWED
    assert "retry-after" in response.headers["access-control-expose-headers"].lower()
    assert "access-control-allow-credentials" not in response.headers


def test_other_origin_gets_no_cors_headers():
    response = client.get("/health", headers={"Origin": "https://evil.example"})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers

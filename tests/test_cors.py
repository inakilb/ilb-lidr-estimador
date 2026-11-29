"""Configurable CORS (spec: cors-config): parsing, headers, default off, invalid configuration."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.cors import ConfigurableCORSMiddleware
from app.main import app
from app.middleware import RequestIDMiddleware
from helpers import FAKE_ANTHROPIC_KEY

ALLOWED = "https://app.example.com"
OTHER = "https://evil.example"
PREFLIGHT = {
    "Access-Control-Request-Method": "POST",
    "Access-Control-Request-Headers": "content-type",
}


def configure(monkeypatch, origins: str | None) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)
    if origins is not None:
        monkeypatch.setenv("CORS_ALLOWED_ORIGINS", origins)
    get_settings.cache_clear()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def cors_headers(response) -> dict[str, str]:
    return {k: v for k, v in response.headers.items() if k.lower().startswith("access-control-")}


# --------------------------------------------------------------------------- settings


def test_origins_off_by_default(monkeypatch):
    configure(monkeypatch, None)
    assert Settings().cors_allowed_origins == []


@pytest.mark.parametrize("value", ["", "  ", " , ,"])
def test_empty_values_mean_off(monkeypatch, value):
    configure(monkeypatch, value)
    assert Settings().cors_allowed_origins == []


def test_list_parsed_trimmed_and_deduplicated(monkeypatch):
    configure(monkeypatch, f" {ALLOWED}, http://localhost:5173 ,{ALLOWED},http://127.0.0.1:8080")
    assert Settings().cors_allowed_origins == [
        ALLOWED,
        "http://localhost:5173",
        "http://127.0.0.1:8080",
    ]


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("*", "wildcard"),
        ("https://*.example.com", "wildcard"),
        ("app.example.com", "invalid origin"),
        ("https://app.example.com/", "invalid origin"),
        ("https://app.example.com/path", "invalid origin"),
        ("https://app.example.com?x=1", "invalid origin"),
        ("ftp://files.example.com", "invalid origin"),
        (f"{ALLOWED},null", "invalid origin"),
    ],
    ids=[
        "star",
        "wildcard-subdomain",
        "no-scheme",
        "trailing-slash",
        "path",
        "query",
        "ftp",
        "null",
    ],
)
def test_malformed_origins_rejected(monkeypatch, value, reason):
    configure(monkeypatch, value)
    with pytest.raises(ValidationError) as exc:
        Settings()
    message = str(exc.value)
    assert "CORS_ALLOWED_ORIGINS" in message and reason in message


# --------------------------------------------------------------------------- headers


def test_preflight_from_allowed_origin(monkeypatch, client):
    configure(monkeypatch, ALLOWED)
    response = client.options("/api/v1/estimate", headers={"Origin": ALLOWED, **PREFLIGHT})
    assert response.status_code == 200
    headers = cors_headers(response)
    assert headers["access-control-allow-origin"] == ALLOWED
    assert set(headers["access-control-allow-methods"].split(", ")) == {"GET", "POST"}
    allowed_headers = {h.lower() for h in headers["access-control-allow-headers"].split(", ")}
    assert {"content-type", "x-request-id"} <= allowed_headers
    assert headers["access-control-max-age"] == "600"
    assert "access-control-allow-credentials" not in headers
    assert "x-request-id" in {k.lower() for k in response.headers}  # preflights get an ID too


def test_preflight_for_a_method_not_allowed(monkeypatch, client):
    configure(monkeypatch, ALLOWED)
    response = client.options(
        "/api/v1/estimate",
        headers={"Origin": ALLOWED, "Access-Control-Request-Method": "DELETE"},
    )
    assert response.status_code == 400


def test_simple_request_from_allowed_origin_exposes_request_id(monkeypatch, client):
    configure(monkeypatch, ALLOWED)
    response = client.get("/health", headers={"Origin": ALLOWED})
    headers = cors_headers(response)
    assert headers["access-control-allow-origin"] == ALLOWED
    assert headers["access-control-expose-headers"] == "X-Request-ID"
    assert "access-control-allow-credentials" not in headers


def test_request_from_another_origin_gets_no_allow_origin(monkeypatch, client):
    configure(monkeypatch, ALLOWED)
    response = client.get("/health", headers={"Origin": OTHER})
    assert response.status_code == 200  # the server answers; the browser hides the response
    assert "access-control-allow-origin" not in cors_headers(response)
    preflight = client.options("/api/v1/estimate", headers={"Origin": OTHER, **PREFLIGHT})
    assert "access-control-allow-origin" not in cors_headers(preflight)


def test_cors_off_by_default(monkeypatch, client):
    configure(monkeypatch, None)
    for origin in (ALLOWED, OTHER):
        assert cors_headers(client.get("/health", headers={"Origin": origin})) == {}
        preflight = client.options("/api/v1/estimate", headers={"Origin": origin, **PREFLIGHT})
        assert cors_headers(preflight) == {} and preflight.status_code == 405


def test_request_without_origin_unchanged(monkeypatch, client):
    configure(monkeypatch, None)
    off = client.get("/health")
    configure(monkeypatch, ALLOWED)
    on = client.get("/health")
    assert on.status_code == off.status_code and on.json() == off.json()
    assert cors_headers(on) == cors_headers(off) == {}


# --------------------------------------------------------------------------- invalid configuration


def test_invalid_cors_setting_keeps_the_app_up(monkeypatch, client):
    configure(monkeypatch, "*")
    response = client.get("/health", headers={"Origin": ALLOWED})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded" and "CORS_ALLOWED_ORIGINS" in body["detail"]
    assert cors_headers(response) == {}


def test_cors_middleware_rebuilt_when_settings_change(monkeypatch, client):
    configure(monkeypatch, ALLOWED)
    assert "access-control-allow-origin" in cors_headers(
        client.get("/health", headers={"Origin": ALLOWED})
    )
    configure(monkeypatch, "http://localhost:5173")
    assert "access-control-allow-origin" not in cors_headers(
        client.get("/health", headers={"Origin": ALLOWED})
    )


def test_request_id_middleware_is_outermost():
    classes = [m.cls for m in app.user_middleware]  # outermost first
    assert classes.index(RequestIDMiddleware) < classes.index(ConfigurableCORSMiddleware)

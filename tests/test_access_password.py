"""The shared-password gate on the REST API."""

from __future__ import annotations

import pytest
from fastapi.routing import APIRoute
from pydantic import SecretStr

from api.security import ensure_safe_to_serve
from config.settings import AppSettings
from frontend.api_client import EduAgentClient, EduAgentClientError
from utils.errors import ConfigurationError

PASSWORD = "correct-höрse"  # non-ASCII on purpose  # noqa: RUF001


@pytest.fixture
def locked(client, settings):
    settings.app.access_password = SecretStr(PASSWORD)
    return client


def test_open_without_a_password(client):
    assert client.get("/health").json()["auth_required"] is False
    assert client.get("/api/v1/auth/check").status_code == 200


def test_health_stays_public(locked):
    response = locked.get("/health")
    assert response.status_code == 200
    assert response.json()["auth_required"] is True


def test_every_api_route_is_locked(locked):
    paths = locked.get("/openapi.json").json()["paths"]
    checked = 0
    for path, methods in paths.items():
        if not path.startswith("/api/"):
            continue
        for method in methods:
            for headers in ({}, {"X-Access-Password": "wrong"}):
                response = locked.request(method, path, headers=headers)
                assert response.status_code == 401, (method, path)
            checked += 1
    assert checked >= 11
    outside = {r.path for r in locked.app.routes if isinstance(r, APIRoute)} - set(paths)
    assert not outside


def test_frontend_client_can_sign_in(locked):
    client = EduAgentClient(base_url="http://testserver")
    client._client = locked  # httpx-compatible, so real headers are exercised
    with pytest.raises(EduAgentClientError, match="API error 401"):
        client.check_access()
    client.set_access_password(PASSWORD)
    client.check_access()
    assert client.get_dashboard("s1")["student_id"] == "s1"


def test_production_refuses_to_start_without_a_password():
    with pytest.raises(ConfigurationError):
        ensure_safe_to_serve(AppSettings(environment="production", access_password=" "))
    ensure_safe_to_serve(AppSettings(environment="production", access_password="x"))
    ensure_safe_to_serve(AppSettings(environment="development", access_password=""))


def test_password_is_not_shown_in_settings():
    assert PASSWORD not in repr(AppSettings(access_password=PASSWORD))

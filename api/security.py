"""Optional shared-password gate for the REST API.

With ``APP_ACCESS_PASSWORD`` set, every ``/api/v1`` endpoint needs the password
percent-encoded in the ``X-Access-Password`` header. Unset, the API is open for local use, but
an app with ``APP_ENVIRONMENT=production`` refuses to start.
"""

from __future__ import annotations

import secrets
from urllib.parse import unquote

from fastapi import Depends, Header, HTTPException

from api.dependencies import get_container_dep
from config.settings import AppSettings
from services.container import Container
from utils.errors import ConfigurationError


def password_required(settings: AppSettings) -> bool:
    return bool(settings.access_password.get_secret_value().strip())


def ensure_safe_to_serve(settings: AppSettings) -> None:
    """Stop a public deployment from starting without a password."""
    if settings.environment.strip().lower() == "production" and not password_required(settings):
        raise ConfigurationError(
            "APP_ENVIRONMENT=production needs APP_ACCESS_PASSWORD to be set."
        )


def require_access(
    x_access_password: str = Header(default=""),
    container: Container = Depends(get_container_dep),
) -> None:
    """Reject the request unless it carries the configured password."""
    settings = container.settings.app
    if not password_required(settings):
        return
    expected = settings.access_password.get_secret_value().strip().encode("utf-8")
    # Percent-encoded by the client, because header values are limited to ASCII.
    supplied = unquote(x_access_password).encode("utf-8")
    if not secrets.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Access password missing or incorrect.")

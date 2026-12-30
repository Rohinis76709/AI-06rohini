"""Lets a client check its access password without side effects."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get("/check")
async def check_access() -> dict[str, bool]:
    """Answer only if the password dependency on this router let us through."""
    return {"ok": True}

import hashlib
import hmac

from fastapi import Header, HTTPException, status

from app.config import get_settings


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def _extract_token(authorization: str | None, x_admin_token: str | None) -> str:
    if authorization:
        scheme, _, remainder = authorization.partition(" ")
        if scheme.lower() == "bearer" and remainder.strip():
            return remainder.strip()
    if x_admin_token and x_admin_token.strip():
        return x_admin_token.strip()
    return ""


def require_admin(
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> None:
    expected = get_settings().admin_api_token
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin authentication is not configured",
        )
    provided = _extract_token(authorization, x_admin_token)
    if not provided or not hmac.compare_digest(_digest(provided), _digest(expected)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

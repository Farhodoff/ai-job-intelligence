import hashlib
import secrets
import hmac
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AuthSession, User
from app.db.session import get_db

SESSION_COOKIE = "aijob_session"
CSRF_COOKIE = "aijob_csrf"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_session(db: Session, user: User, response: Response) -> AuthSession:
    settings = get_settings()
    raw = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    expires = utcnow() + timedelta(hours=settings.session_ttl_hours)
    row = AuthSession(
        user_id=user.id,
        token_hash=_hash_token(raw),
        csrf_token=csrf,
        expires_at=expires,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    max_age = int(settings.session_ttl_hours * 3600)
    cookie_kw = {
        "httponly": True,
        "samesite": settings.cookie_samesite,
        "secure": settings.cookie_secure,
        "max_age": max_age,
        "path": "/",
    }
    response.set_cookie(SESSION_COOKIE, raw, **cookie_kw)
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        httponly=False,
        samesite=settings.cookie_samesite,
        secure=settings.cookie_secure,
        max_age=max_age,
        path="/",
    )
    return row


def revoke_session(db: Session, session_row: AuthSession | None, response: Response) -> None:
    if session_row and session_row.revoked_at is None:
        session_row.revoked_at = utcnow()
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def load_session(
    db: Session,
    aijob_session: str | None,
) -> AuthSession | None:
    if not aijob_session:
        return None
    row = db.query(AuthSession).filter(AuthSession.token_hash == _hash_token(aijob_session)).one_or_none()
    if row is None or row.revoked_at is not None or row.expires_at <= utcnow():
        return None
    return row


def require_user(
    request: Request,
    db: Session = Depends(get_db),
    aijob_session: str | None = Cookie(default=None),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> User:
    session_row = load_session(db, aijob_session)
    if session_row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    if request.method not in SAFE_METHODS:
        provided = (x_csrf_token or "").strip()
        expected = session_row.csrf_token.encode("utf-8")
        given = provided.encode("utf-8")
        if not provided or len(given) != len(expected) or not hmac.compare_digest(given, expected):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")
    user = db.get(User, session_row.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    request.state.auth_session = session_row
    return user

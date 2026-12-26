from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.schemas import LoginIn, UserOut
from app.config import get_settings
from app.db.models import User
from app.db.session import get_db
from app.security.passwords import verify_password
from app.security.rate_limit import record_failed_attempt, too_many_attempts
from app.security.sessions import issue_session, load_session, require_user, revoke_session

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    settings = get_settings()
    key = f"{request.client.host if request.client else 'unknown'}:{body.email.lower()}"
    if too_many_attempts(key, settings.login_max_attempts, settings.login_window_seconds):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many login attempts")
    user = db.query(User).filter(User.email == body.email.lower().strip()).one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        record_failed_attempt(key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    issue_session(db, user, response)
    return user


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> dict:
    session_row = getattr(request.state, "auth_session", None)
    revoke_session(db, session_row, response)
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(require_user)) -> User:
    return user


@router.get("/csrf")
def csrf_probe(request: Request, db: Session = Depends(get_db)) -> dict:
    token = request.cookies.get("aijob_session")
    session_row = load_session(db, token)
    if session_row is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return {"csrf": session_row.csrf_token}

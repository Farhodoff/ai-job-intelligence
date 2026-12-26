from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import User, UserProfile
from app.security.passwords import hash_password


def create_user(db: Session, email: str, password: str, *, is_owner: bool = False) -> User:
    user = User(email=email.lower().strip(), password_hash=hash_password(password), is_owner=is_owner)
    db.add(user)
    db.flush()
    db.add(UserProfile(user_id=user.id, name="default", payload={}))
    db.commit()
    db.refresh(user)
    return user


def bootstrap_owner(db: Session) -> None:
    settings = get_settings()
    if db.query(User).count():
        return
    email = (settings.owner_email or "").strip().lower()
    password = settings.owner_password or ""
    if not email or not password:
        return
    create_user(db, email, password, is_owner=True)

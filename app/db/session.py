from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.models import Base, Source

engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def init_db() -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_sources(db)
        db.commit()


def seed_sources(db: Session) -> None:
    defaults = [
        ("japan_dev", "Japan Dev", "https://japan-dev.com"),
        ("tokyo_dev", "TokyoDev", "https://www.tokyodev.com"),
    ]
    existing = {row.slug for row in db.query(Source).all()}
    for slug, name, base_url in defaults:
        if slug not in existing:
            db.add(Source(slug=slug, name=name, base_url=base_url))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

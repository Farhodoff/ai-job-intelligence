from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.models import Source

engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def init_db() -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    from app.db.migrate import upgrade_database

    upgrade_database()
    with SessionLocal() as db:
        seed_sources(db)
        from app.security.users import bootstrap_owner

        bootstrap_owner(db)
        db.commit()


def seed_sources(db: Session) -> None:
    defaults = [
        ("japan_dev", "Japan Dev", "https://japan-dev.com"),
        ("tokyo_dev", "TokyoDev", "https://www.tokyodev.com"),
        ("lever", "Lever Postings API", "https://api.lever.co"),
        ("greenhouse", "Greenhouse Job Board API", "https://boards-api.greenhouse.io"),
        ("manual", "Manual import", "https://localhost"),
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

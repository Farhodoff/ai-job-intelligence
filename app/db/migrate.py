from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text as sa_text

from app.db.session import engine

ROOT = Path(__file__).resolve().parents[2]


def alembic_config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config


def upgrade_database() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    config = alembic_config()
    if "jobs" in tables and "alembic_version" not in tables:
        command.stamp(config, "0001_baseline")
    current = None
    if "alembic_version" in tables:
        with engine.connect() as conn:
            current = conn.execute(sa_text("SELECT version_num FROM alembic_version")).scalar()
    head = ScriptDirectory.from_config(config).get_current_head()
    if current == head:
        return
    command.upgrade(config, "head")

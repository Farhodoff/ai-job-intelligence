from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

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
    command.upgrade(config, "head")

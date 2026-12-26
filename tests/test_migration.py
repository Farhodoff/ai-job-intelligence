import os
import subprocess
from pathlib import Path

import psycopg
import pytest
from dotenv import dotenv_values

from app.db_safety import database_name, maintenance_database_url

ROOT = Path(__file__).resolve().parents[1]
BACKUP = ROOT / "backups" / "aijob-pre-p11-20261225-232803.dump"


def test_migration_upgrade_preserves_restored_copy() -> None:
    if not BACKUP.exists():
        pytest.skip("Local pg_dump backup is not checked into git")
    vals = dotenv_values(ROOT / ".env")
    app_url = vals["DATABASE_URL"]
    admin_url = maintenance_database_url(app_url)
    copy_name = "aijob_migrate_p11"
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (copy_name,),
        )
        conn.execute(f'DROP DATABASE IF EXISTS "{copy_name}"')
        conn.execute(f'CREATE DATABASE "{copy_name}"')

    dump_path = "/tmp/aijob_migrate_p11.dump"
    subprocess.run(["docker", "compose", "cp", str(BACKUP), f"db:{dump_path}"], check=True, cwd=ROOT)
    subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "pg_restore", "-U", "aijob", "-d", copy_name, "--no-owner", "--no-acl", dump_path],
        check=True,
        cwd=ROOT,
    )

    copy_url = app_url.rsplit("/", 1)[0] + f"/{copy_name}"
    env = os.environ.copy()
    env["DATABASE_URL"] = copy_url
    env["APP_ENV"] = "test"
    result = subprocess.run(
        [str(ROOT / ".venv/bin/python"), "-c", "from app.db.session import init_db; init_db()"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    parsed = app_url.replace("postgresql+psycopg://", "postgresql://", 1)
    copy_admin = parsed.rsplit("/", 1)[0] + f"/{copy_name}"
    with psycopg.connect(copy_admin) as conn:
        jobs = conn.execute("SELECT count(*) FROM jobs").fetchone()[0]
        facts = conn.execute("SELECT count(*) FROM job_facts").fetchone()[0]
        columns = {
            row[0]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'jobs'"
            )
        }
        fact_columns = {
            row[0]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'job_facts'"
            )
        }
        version = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        semantic_tables = {
            row[0]
            for row in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_name = 'job_semantic_embeddings'"
            )
        }
        user_tables = {
            row[0]
            for row in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_name IN ('users', 'notification_outbox')"
            )
        }
    assert jobs == 12
    assert facts == 75
    assert "uzbekistan_eligibility" in columns
    assert "deadline" in columns
    assert "json_path" in fact_columns
    assert "consecutive_misses" in columns
    assert "canonical_url" in columns
    assert version == "0005_p22_auth_monitoring"
    assert "job_semantic_embeddings" in semantic_tables
    assert "users" in user_tables
    assert "notification_outbox" in user_tables

    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (copy_name,),
        )
        conn.execute(f'DROP DATABASE "{copy_name}"')
        conn.execute(f'DROP DATABASE IF EXISTS "{copy_name}"')
    subprocess.run(["docker", "compose", "exec", "-T", "db", "rm", "-f", dump_path], check=False, cwd=ROOT)
    assert database_name(app_url) == "aijob"

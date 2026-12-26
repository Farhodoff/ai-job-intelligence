from datetime import date

from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient

from app.db.migrate import alembic_config
from app.db.models import IngestRun, Job, Notification, NotificationOutbox
from app.match.profile import TEST_PROFILE
from app.monitor.engine import evaluate_after_ingest
from app.monitor.outbox import FUTURE_PROVIDER_NOTE, process_outbox
from app.security.users import create_user
from tests.conftest import source_id


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    csrf = client.cookies.get("aijob_csrf")
    assert csrf
    return {"X-CSRF-Token": csrf}


def _eligible_job(db, slug="manual", external="elig-1", **overrides) -> Job:
    fields = dict(
        source_id=source_id(db, slug),
        external_id=external,
        url=f"https://example.test/{external}",
        title="Remote intern",
        company="Acme",
        status="active",
        work_mode="remote",
        remote_level="full",
        overseas_employment="yes",
        overseas_application="yes",
        uzbekistan_eligibility="yes",
        payment_contract_eligibility="yes",
        japanese_level="none",
        english_requirement="none",
        employment_type="intern",
        experience_min_years=0,
        seniority="internship",
        salary_min=4000000,
        salary_max=6000000,
        salary_currency="JPY",
        salary_period="year",
    )
    fields.update(overrides)
    job = Job(**fields)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def _nv_job(db, external="nv-1") -> Job:
    return _eligible_job(
        db,
        external=external,
        overseas_employment="unknown",
        uzbekistan_eligibility="unknown",
        payment_contract_eligibility="unknown",
        overseas_application="yes",
    )


def _run(db, status="completed", complete=True) -> IngestRun:
    run = IngestRun(
        status=status,
        trigger="test",
        stats={"sources": {"manual": {"complete": complete, "result": status}}},
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def test_login_logout_csrf_and_isolation(client, db, clean_users, clean_jobs) -> None:
    create_user(db, "owner@test.local", "owner-pass", is_owner=True)
    create_user(db, "other@test.local", "other-pass")
    job = _eligible_job(db)

    assert client.get("/me/profile").status_code == 401
    assert client.post("/auth/login", json={"email": "owner@test.local", "password": "wrong"}).status_code == 401

    headers = _login(client, "owner@test.local", "owner-pass")
    assert client.get("/auth/me").status_code == 200
    denied = client.put("/me/profile", json={"payload": TEST_PROFILE.model_dump()})
    assert denied.status_code == 403

    saved = client.put(
        "/me/profile",
        json={"payload": TEST_PROFILE.model_dump(), "monitoring_enabled": True},
        headers=headers,
    )
    assert saved.status_code == 200
    app_row = client.put(
        "/me/applications",
        json={"job_id": job.id, "status": "saved"},
        headers=headers,
    )
    assert app_row.status_code == 200

    other = TestClient(client.app)
    other_headers = _login(other, "other@test.local", "other-pass")
    other_apps = other.get("/me/applications")
    assert other_apps.status_code == 200
    assert other_apps.json() == []
    other.put(
        "/me/profile",
        json={"payload": {"country": "Japan"}},
        headers=other_headers,
    )
    mine = client.get("/me/profile")
    assert mine.json()["payload"]["jlpt"] == "N2"

    logout = client.post("/auth/logout", headers=headers)
    assert logout.status_code == 200
    assert client.get("/auth/me").status_code == 401


def test_local_import_once(client, db, clean_users, clean_jobs) -> None:
    create_user(db, "owner@test.local", "owner-pass", is_owner=True)
    job = _eligible_job(db)
    headers = _login(client, "owner@test.local", "owner-pass")
    first = client.post(
        "/me/import-local",
        json={"profile": TEST_PROFILE.model_dump(), "shortlist": {str(job.id): "saved"}},
        headers=headers,
    )
    assert first.status_code == 200
    assert first.json()["imported_local"] is True
    second = client.post(
        "/me/import-local",
        json={"profile": {"jlpt": "N1"}, "shortlist": {}},
        headers=headers,
    )
    assert second.json()["payload"]["jlpt"] == "N2"


def test_migration_has_downgrade() -> None:
    script = ScriptDirectory.from_config(alembic_config())
    rev = script.get_revision("0005_p22_auth_monitoring")
    assert rev is not None
    assert rev.down_revision == "0004_p13_hybrid_search"


def test_monitoring_baseline_idempotency_and_events(db, clean_users, clean_jobs) -> None:
    user = create_user(db, "owner@test.local", "owner-pass", is_owner=True)
    profile = user  # commit created default profile
    from app.db.models import UserProfile

    row = db.query(UserProfile).filter_by(user_id=user.id).one()
    row.payload = TEST_PROFILE.model_dump()
    row.monitoring_enabled = True
    row.alert_needs_verification = True
    db.commit()

    nv = _nv_job(db, "nv-base")
    onsite = _eligible_job(
        db,
        external="onsite-1",
        work_mode="onsite",
        remote_level="none",
        overseas_employment="no",
        uzbekistan_eligibility="no",
        payment_contract_eligibility="no",
    )
    dup = _eligible_job(db, external="dup-ja")
    dup.duplicate_of_id = nv.id
    db.commit()

    run1 = _run(db)
    stats = evaluate_after_ingest(db, run1)
    assert stats["baseline"] == 1
    assert db.query(Notification).count() == 0

    stats2 = evaluate_after_ingest(db, run1)
    assert db.query(Notification).count() == 0
    assert stats2["events"] == 0

    eligible = _eligible_job(db, external="new-elig")
    run2 = _run(db)
    evaluate_after_ingest(db, run2)
    types = {n.event_type for n in db.query(Notification).all()}
    assert "new_eligible" in types
    assert db.query(Notification).filter_by(event_type="new_eligible").count() == 1
    evaluate_after_ingest(db, run2)
    assert db.query(Notification).filter_by(event_type="new_eligible").count() == 1

    nv.overseas_employment = "yes"
    nv.uzbekistan_eligibility = "yes"
    nv.payment_contract_eligibility = "yes"
    db.commit()
    run3 = _run(db)
    evaluate_after_ingest(db, run3)
    assert db.query(Notification).filter_by(event_type="became_eligible").count() == 1

    eligible.salary_max = 8000000
    eligible.deadline = date(2027, 3, 1)
    db.commit()
    run4 = _run(db)
    evaluate_after_ingest(db, run4)
    assert db.query(Notification).filter_by(event_type="field_change").count() >= 1

    from app.db.models import UserApplication

    db.add(UserApplication(user_id=user.id, job_id=eligible.id, status="saved"))
    eligible.status = "closed"
    db.commit()
    partial = _run(db, status="partial", complete=False)
    before = db.query(Notification).count()
    evaluate_after_ingest(db, partial)
    assert db.query(Notification).filter_by(event_type="saved_job_closed").count() == 0
    assert db.query(Notification).count() == before

    failed = _run(db, status="failed", complete=False)
    evaluate_after_ingest(db, failed)
    assert db.query(Notification).filter_by(event_type="saved_job_closed").count() == 0

    complete = _run(db, status="completed", complete=True)
    evaluate_after_ingest(db, complete)
    assert db.query(Notification).filter_by(event_type="saved_job_closed").count() == 1
    assert all(n.event_type != "incompatible_match" for n in db.query(Notification).all())
    assert onsite.id not in {n.job_id for n in db.query(Notification).all() if n.event_type == "new_eligible"}


def test_outbox_retry_and_restart(db, clean_users, clean_jobs) -> None:
    user = create_user(db, "owner@test.local", "owner-pass", is_owner=True)
    from app.db.models import UserProfile

    row = db.query(UserProfile).filter_by(user_id=user.id).one()
    row.payload = TEST_PROFILE.model_dump()
    row.monitoring_enabled = True
    db.commit()
    _eligible_job(db, external="elig-outbox")
    row.baseline_ready = True
    db.commit()
    evaluate_after_ingest(db, _run(db))
    pending = db.query(NotificationOutbox).filter_by(status="pending").all()
    if not pending:
        pending = db.query(NotificationOutbox).all()
    assert pending
    for item in db.query(NotificationOutbox).all():
        item.status = "pending"
        item.attempts = 0
        item.sent_at = None
        from app.ingest.queue import utcnow

        item.next_retry_at = utcnow()
    db.commit()
    process_outbox(db, fail=True)
    failed = db.query(NotificationOutbox).first()
    assert failed.status in {"pending", "failed"}
    if failed.status == "pending":
        from app.ingest.queue import utcnow

        failed.next_retry_at = utcnow()
        db.commit()
        process_outbox(db)
    sent = db.query(NotificationOutbox).filter_by(status="sent").count()
    assert sent >= 1
    assert "opt-in" in FUTURE_PROVIDER_NOTE.lower() or "Telegram" in FUTURE_PROVIDER_NOTE


def test_admin_ingest_still_separate(client, admin_headers) -> None:
    assert client.post("/ingest/run", params={"max_jobs": 1}).status_code == 401
    assert client.post("/ingest/run", params={"max_jobs": 1}, headers=admin_headers).status_code == 200

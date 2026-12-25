from datetime import datetime, timezone

from app.db.models import IngestRun


def test_public_read_endpoints_stay_open(client) -> None:
    assert client.get("/health").status_code == 200
    assert client.get("/jobs").status_code == 200
    assert client.get("/ingest/runs").status_code == 200
    assert client.get("/demo/remote-vs-overseas").status_code == 200


def test_ingest_rejects_missing_credentials(client) -> None:
    response = client.post("/ingest/run", params={"max_jobs": 1})
    assert response.status_code == 401
    assert "token" not in response.text.lower()
    assert "test-admin-token" not in response.text


def test_ingest_rejects_invalid_credentials(client) -> None:
    response = client.post(
        "/ingest/run",
        params={"max_jobs": 1},
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert response.status_code == 401
    assert "wrong-token" not in response.text


def test_ingest_accepts_valid_admin_credentials(client, db, admin_headers, monkeypatch) -> None:
    def fake_run_ingest(session, trigger="manual", max_jobs=None):
        run = IngestRun(
            status="completed",
            trigger=trigger,
            stats={"jobs_upserted": 0, "max_jobs": max_jobs},
            finished_at=datetime.now(timezone.utc),
        )
        session.add(run)
        session.commit()
        session.refresh(run)
        return run

    monkeypatch.setattr("app.api.routes.run_ingest", fake_run_ingest)
    response = client.post("/ingest/run", params={"max_jobs": 1}, headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["trigger"] == "manual"
    assert "test-admin-token" not in response.text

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


def test_manual_import_rejects_missing_credentials(client) -> None:
    response = client.post("/ingest/manual", json={"url": "https://example.com/job", "text": "intern"})
    assert response.status_code == 401
    assert "test-admin-token" not in response.text


def test_ingest_rejects_invalid_credentials(client) -> None:
    response = client.post(
        "/ingest/run",
        params={"max_jobs": 1},
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert response.status_code == 401
    assert "wrong-token" not in response.text


def test_ingest_accepts_valid_admin_credentials(client, admin_headers) -> None:
    response = client.post("/ingest/run", params={"max_jobs": 1}, headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "queued"
    assert body["trigger"] == "manual"
    assert body["id"]
    assert "test-admin-token" not in response.text

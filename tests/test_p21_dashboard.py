from pathlib import Path

from app.db.models import Job, RawSnapshot, Source
from app.match.profile import RELOCATION_PROFILE, TEST_PROFILE
from tests.conftest import source_id

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


def test_stats_separates_raw_records_from_unique_jobs(client, db, clean_jobs) -> None:
    source = db.query(Source).filter(Source.slug == "lever").one()
    parent = Job(
        source_id=source.id,
        external_id="a",
        url="https://jobs.lever.co/woven-by-toyota/a",
        title="Backend intern",
        company="Woven",
        status="active",
    )
    child = Job(
        source_id=source.id,
        external_id="b",
        url="https://jobs.lever.co/woven-by-toyota/b",
        title="Backend intern JA",
        company="Woven",
        status="active",
    )
    db.add_all([parent, child])
    db.flush()
    child.duplicate_of_id = parent.id
    db.add(RawSnapshot(source_id=source.id, url=parent.url, external_id="a", content_hash="x", html="<p>a</p>", text="a", http_status=200))
    db.add(RawSnapshot(source_id=source.id, url=child.url, external_id="b", content_hash="y", html="<p>b</p>", text="b", http_status=200))
    db.commit()
    response = client.get("/stats")
    assert response.status_code == 200
    body = response.json()
    assert body["jobs_total"] == 2
    assert body["unique_jobs"] == 1
    assert body["duplicate_jobs"] == 1
    assert body["raw_snapshots"] == 2
    assert body["unique_jobs"] != body["raw_snapshots"]
    assert any(item["slug"] == "lever" and item["unique_jobs"] == 1 for item in body["sources"])


def test_match_counts_and_rejected_are_separated(client, db, clean_jobs) -> None:
    source = source_id(db, "manual")
    remote = Job(
        source_id=source,
        external_id="solara",
        url="https://solara.co.jp/recruit/jobs/dx-support-intern",
        title="DX intern",
        company="Solara",
        status="active",
        work_mode="remote",
        remote_level="full",
        overseas_employment="yes",
        payment_contract_eligibility="unknown",
        uzbekistan_eligibility="unknown",
        employment_type="intern",
        experience_min_years=0,
        japanese_level="none",
        english_requirement="none",
        stack=["Python"],
    )
    onsite = Job(
        source_id=source,
        external_id="woven",
        url="https://jobs.lever.co/woven-by-toyota/onsite",
        title="Backend intern onsite Tokyo",
        company="Woven",
        status="active",
        work_mode="onsite",
        labels={"attendance": "onsite"},
        employment_type="intern",
        experience_min_years=0,
        japanese_level="none",
        english_requirement="none",
        stack=["Python"],
    )
    db.add_all([remote, onsite])
    db.commit()
    remote_only = client.post("/match", json=TEST_PROFILE.model_dump(), params={"limit": 50})
    assert remote_only.status_code == 200
    body = remote_only.json()
    assert body["eligible_total"] == 0
    assert body["needs_verification_total"] >= 1
    assert body["incompatible_total"] >= 1
    visible_ids = [item["job"]["id"] for item in body["items"]]
    rejected_ids = [item["job"]["id"] for item in body["rejected"]]
    assert len(visible_ids) == len(set(visible_ids))
    assert remote.id in visible_ids
    assert onsite.id in rejected_ids
    assert onsite.id not in visible_ids
    assert all(item["eligibility"] != "incompatible" for item in body["items"])
    relocate = client.post("/match", json=RELOCATION_PROFILE.model_dump(), params={"limit": 50})
    reloc_ids = [item["job"]["id"] for item in relocate.json()["items"]]
    assert onsite.id in reloc_ids

    detail = client.get(f"/jobs/{remote.id}")
    assert detail.status_code == 200
    assert "live_crawl" in detail.json() or "verification_status" in detail.json()


def test_dashboard_frontend_is_safe_and_uzbek(client) -> None:
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    page = client.get("/")
    assert page.status_code == 200
    assert "lang=\"uz\"" in page.text
    assert "Tekshirish kerak" in index or "tekshirish" in index.lower()
    assert "innerHTML" not in app_js
    assert "localStorage.setItem" in app_js
    assert "ADMIN_API_TOKEN" not in app_js
    assert "aijob.profile.v1" in app_js
    assert "aijob.shortlist.v1" in app_js
    assert "els.adminToken.value" in app_js
    assert "localStorage.setItem(STORAGE.profile" not in app_js.replace("saveJson(STORAGE.profile", "")
    assert "adminToken" not in "".join(
        line for line in app_js.splitlines() if "localStorage" in line
    )
    assert "semantic" in index
    assert "Qisqa ro‘yxat" in index or "Qisqa ro'yxat" in index
    assert "Bildirishnomalar" in index
    assert "loginGate" in index
    assert "aijob_csrf" in app_js
    assert "innerHTML" not in app_js
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    assert "@media (max-width: 980px)" in css
    assert "skip-link" in index

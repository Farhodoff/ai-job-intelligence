import json
from pathlib import Path

import pytest

from app.db.models import Job, JobFact, JobSemanticEmbedding, RawSnapshot
from app.extract.pipeline import parse_source_job
from app.extract.rules import detect_english, parse_salary_from_text
from app.ingest.greenhouse import discover_feed as discover_greenhouse
from app.ingest.http import FetchResult
from app.ingest.lever import PAGE_SIZE, discover_feed as discover_lever
from app.ingest.manual import import_records
from app.ingest.pipeline import execute_run
from app.ingest.queue import claim_next_run, enqueue_run
from app.ingest.target import is_target_vacancy
from app.search.hybrid import search_jobs
from tests.conftest import source_id

FIXTURES = Path(__file__).parent / "fixtures"


class FakeClient:
    def __init__(self, mapping: dict[str, object]):
        self.mapping = mapping
        self.calls: list[str] = []

    def fetch(self, url: str):
        self.calls.append(url)
        payload = self.mapping.get(url)
        if payload is None:
            return FetchResult(url=url, status=404, text="", error_type="not_found", skipped_reason="not_found")
        if isinstance(payload, FetchResult):
            return payload
        status, text, error_type = payload
        return FetchResult(
            url=url,
            status=status,
            text=text,
            blocked=error_type == "blocked",
            error_type=error_type,
            skipped_reason=error_type,
        )

    def close(self) -> None:
        return None


def _lever_job(job_id: str, title: str, location: str = "Tokyo", commitment: str = "Intern") -> dict:
    return {
        "id": job_id,
        "text": title,
        "hostedUrl": f"https://jobs.lever.co/woven-by-toyota/{job_id}",
        "country": "JP",
        "categories": {"location": location, "commitment": commitment, "team": "Engineering"},
        "descriptionPlain": f"{title}. Python backend internship in Tokyo. インターン.",
        "lists": [],
    }


def _run_source(db, slug: str, mapping: dict, max_jobs: int = 0):
    run = enqueue_run(db, trigger="test", source_slug=slug, max_jobs=max_jobs)
    claimed = claim_next_run(db, "test-worker")
    assert claimed is not None
    return execute_run(db, claimed, client=FakeClient(mapping), max_jobs=max_jobs)


def test_bare_english_is_not_mandatory() -> None:
    level, quote = detect_english("The team uses English at lunch. Japanese conversational.")
    assert level is None
    assert quote is None
    level, quote = detect_english("Strong English (required). Conversational-level Japanese is required.")
    assert level == "mandatory"
    assert quote is not None
    assert quote != "English"
    assert "required" in quote.lower() or "mandatory" in quote.lower()
    level, quote = detect_english("Professional working proficiency in English or Japanese (reading/writing/speaking)")
    assert level is None
    level, quote = detect_english("英語でのビジネス上の実務レベルの運用能力（読み書き・会話）")
    assert level == "mandatory"
    level, quote = detect_english("PREFERRED QUALIFICATIONS Business-level proficiency in English")
    assert level == "preferred"


def test_preferred_jlpt_is_not_treated_as_required() -> None:
    from app.extract.rules import detect_jlpt

    level, quote = detect_jlpt("Japanese communication skills (equivalent to JLPT N3+) - a plus, not required")
    assert level is None
    level, quote = detect_jlpt("日本語でのコミュニケーション能力（JLPT N3相当以上）— あれば尚可、必須ではない")
    assert level is None
    level, quote = detect_jlpt("JLPT N2 required")
    assert level == "n2"


def test_domestic_housing_note_is_not_japan_only_employment() -> None:
    html = """
    <html><script type="application/ld+json">
    {"@type":"JobPosting","title":"Software Engineer Intern","description":"原則オンサイト。海外在住の留学生：航空券、ビザサポート、仮住まいを提供。国内在住（東京圏外）の学生：仮住まいを提供。During the internship, remote is not eligible.",
     "hiringOrganization":{"name":"Woven"},"employmentType":"INTERN"}
    </script><h1>Software Engineer Intern</h1>
    <p>原則オンサイト。海外在住の留学生：航空券、ビザサポート、仮住まいを提供。国内在住（東京圏外）の学生：仮住まいを提供。During the internship, remote is not eligible.</p>
    </html>
    """
    extraction = parse_source_job("lever", html, "https://jobs.lever.co/woven-by-toyota/example")
    assert extraction is not None
    assert extraction.uzbekistan_eligibility != "no" or extraction.overseas_application == "yes"
    assert extraction.overseas_application == "yes"
    assert extraction.uzbekistan_eligibility != "yes"


def test_job_62_english_quote_keeps_requirement_context() -> None:
    html = (FIXTURES / "japan_dev_job.html").read_text(encoding="utf-8")
    extraction = parse_source_job(
        "japan_dev",
        html,
        "https://japan-dev.com/jobs/90ds/90ds-ai-engineer-voice-2jzeb6",
    )
    assert extraction is not None
    assert extraction.english_requirement == "mandatory"
    quotes = [fact.quote for fact in extraction.facts if fact.field == "english_requirement"]
    assert quotes
    assert all(quote.strip() != "English" for quote in quotes)
    assert any("required" in quote.lower() or "mandatory" in quote.lower() for quote in quotes)


def test_hourly_salary_and_intern_employment() -> None:
    low, high, quote, currency = parse_salary_from_text("時給 1,300円〜2,500円")
    assert (low, high, currency) == (1300, 2500, "JPY")
    low, high, quote, currency = parse_salary_from_text("年収 380万円 〜 500万円（賞与含む）")
    assert (low, high, currency) == (3_800_000, 5_000_000, "JPY")
    assert quote is not None
    html = """
    <html><script type="application/ld+json">
    {"@type":"JobPosting","title":"DX支援インターン","description":"有給インターン。時給 1,300円〜2,500円。フルリモート。海外居住者の応募も受け付け、就業国は応募後に個別に確認します。",
     "hiringOrganization":{"name":"Solara"}}
    </script><h1>DX支援インターン</h1>
    <p>有給インターン。時給 1,300円〜2,500円。フルリモート。海外居住者の応募も受け付け、就業国は応募後に個別に確認します。</p>
    </html>
    """
    extraction = parse_source_job("manual", html, "https://solara.co.jp/recruit/jobs/dx-support-intern")
    assert extraction is not None
    assert extraction.employment_type == "intern"
    assert extraction.salary_min == 1300
    assert extraction.uzbekistan_eligibility != "yes"


def test_intern_employment_quote_is_not_full_time() -> None:
    html = """
    <html><script type="application/ld+json">
    {"@type":"JobPosting","title":"Software Engineer, Backend (FY27 Internship)","employmentType":"INTERN",
     "description":"This is a full-time internship in Tokyo. International students may apply.",
     "hiringOrganization":{"name":"Woven by Toyota"}}
    </script>
    <h1>Software Engineer, Backend (FY27 Internship)</h1>
    <p>This is a full-time internship in Tokyo. International students may apply.</p>
    </html>
    """
    extraction = parse_source_job("lever", html, "https://jobs.lever.co/woven-by-toyota/example")
    assert extraction is not None
    assert extraction.employment_type == "intern"
    quotes = [fact.quote for fact in extraction.facts if fact.field == "employment_type"]
    assert quotes
    assert all("full-time" not in quote.lower() or "intern" in quote.lower() for quote in quotes)
    assert any("intern" in quote.lower() for quote in quotes)


def test_target_filter_keeps_japan_intern_and_skips_unrelated() -> None:
    assert is_target_vacancy("Software Engineer, Backend (FY27 Internship)", "Tokyo", "Intern")
    assert not is_target_vacancy("Account Executive", "Tokyo", "Full-time")
    assert not is_target_vacancy("Software Engineer Intern", "Palo Alto, CA", "Intern")
    assert not is_target_vacancy("Robotics Mechanical Engineer, Robot PF Hardware (FY27 Internship)", "Tokyo", "Intern")
    assert not is_target_vacancy("Director / Senior Manager of AI Transformation", "Hybrid", "Full-time")
    assert not is_target_vacancy("アルバイト・パート採用♪／毎日無料社食有・福利厚生◎", "Tokyo, Japan", "アルバイト 倉庫内の軽作業")


def test_lever_partial_pagination_is_not_complete(db, clean_jobs) -> None:
    first_page = [_lever_job(f"id-{i}", f"Software Engineer Intern {i}") for i in range(PAGE_SIZE)]
    mapping = {
        "https://api.lever.co/v0/postings/woven-by-toyota?mode=json&skip=0&limit=100": (
            200,
            json.dumps(first_page),
            None,
        ),
        "https://api.lever.co/v0/postings/woven-by-toyota?mode=json&skip=100&limit=100": (
            503,
            "upstream",
            "server_error",
        ),
        "https://api.lever.co/v0/postings/mujininc?mode=json&skip=0&limit=100": (200, "[]", None),
        "https://api.lever.co/v0/postings/ion?mode=json&skip=0&limit=100": (200, "[]", None),
    }
    discovery = discover_lever(FakeClient(mapping))
    assert discovery["complete"] is False
    run = _run_source(db, "lever", mapping, max_jobs=0)
    source_stats = run.stats["sources"]["lever"]
    assert source_stats["complete"] is False
    jobs = db.query(Job).filter(Job.source_id == source_id(db, "lever")).all()
    assert jobs
    assert all(job.consecutive_misses == 0 for job in jobs)


def test_lever_block_does_not_close_jobs(db, clean_jobs) -> None:
    jobs = [_lever_job("aaa", "Software Engineer Intern Backend"), _lever_job("bbb", "Data Engineer Internship")]
    ok = {
        "https://api.lever.co/v0/postings/woven-by-toyota?mode=json&skip=0&limit=100": (200, json.dumps(jobs), None),
        "https://api.lever.co/v0/postings/mujininc?mode=json&skip=0&limit=100": (200, "[]", None),
        "https://api.lever.co/v0/postings/ion?mode=json&skip=0&limit=100": (200, "[]", None),
    }
    first = _run_source(db, "lever", ok)
    assert first.stats["sources"]["lever"]["complete"] is True
    blocked = dict(ok)
    blocked["https://api.lever.co/v0/postings/woven-by-toyota?mode=json&skip=0&limit=100"] = (
        403,
        "Just a moment...",
        "blocked",
    )
    run = _run_source(db, "lever", blocked)
    stored = db.query(Job).filter(Job.source_id == source_id(db, "lever")).all()
    assert run.stats["sources"]["lever"]["complete"] is False
    assert all(job.status == "active" for job in stored)
    assert all(job.consecutive_misses == 0 for job in stored)


def test_manual_import_is_not_live_crawl(db, client, admin_headers, clean_jobs) -> None:
    response = client.post(
        "/ingest/manual",
        headers=admin_headers,
        json={
            "url": "https://solara.co.jp/recruit/jobs/dx-support-intern",
            "title": "DX支援インターン",
            "company": "Solara",
            "text": "有給インターン。時給 1,300円〜2,500円。フルリモート。海外居住者の応募も受け付け、就業国は応募後に個別に確認します。",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["trigger"] == "manual_import"
    job = db.query(Job).filter(Job.source_id == source_id(db, "manual")).one()
    assert job.labels["live_crawl"] is False
    assert job.labels["ingest_kind"] == "manual"
    assert job.labels["provenance"]["method"] == "manual_import"
    listed = client.get("/jobs", params={"source": "manual"}).json()
    assert listed["total"] == 1
    assert listed["items"][0]["source"] == "manual"


def test_manual_csv_and_json_import(db, clean_jobs) -> None:
    csv_payload = "url,title,company,text\nhttps://rights-s.jp/recruitment/,Associate Engineer,Rights,アソシエイトエンジニア。エントリーレベル。年収 380万円 〜 500万円。原則リモート勤務。\n"
    from app.ingest.manual import parse_import_payload

    csv_run = import_records(db, parse_import_payload(csv_payload, "csv"))
    json_run = import_records(
        db,
        parse_import_payload(
            json.dumps(
                [
                    {
                        "url": "https://metadata.co.jp/contact/recruit.html",
                        "title": "AIエンジニア職の長期有給インターンシップ",
                        "company": "Metadata",
                        "text": "AIエンジニア職の長期有給インターンシップ募集。原則テレワーク。",
                    }
                ]
            ),
            "json",
        ),
    )
    assert csv_run.stats["created"] == 1
    assert json_run.stats["created"] == 1
    jobs = db.query(Job).filter(Job.source_id == source_id(db, "manual")).all()
    assert len(jobs) == 2
    assert all(job.labels.get("live_crawl") is False for job in jobs)


def test_greenhouse_parser_reads_public_board_payload() -> None:
    payload = {
        "jobs": [
            {
                "id": 11,
                "title": "Associate Technical Support Engineer",
                "absolute_url": "https://boards.greenhouse.io/tanium/jobs/11",
                "location": {"name": "Tokyo, Japan (Hybrid)"},
                "content": "Associate technical support engineer. Tokyo, Japan.",
                "departments": [{"name": "Support"}],
            },
            {
                "id": 12,
                "title": "Director of Sales",
                "absolute_url": "https://boards.greenhouse.io/tanium/jobs/12",
                "location": {"name": "Tokyo, Japan"},
                "content": "Sales director",
                "departments": [{"name": "Sales"}],
            },
        ]
    }
    mapping = {
        "https://boards-api.greenhouse.io/v1/boards/tanium/jobs?content=true": (200, json.dumps(payload), None),
        "https://boards-api.greenhouse.io/v1/boards/point72/jobs?content=true": (200, json.dumps({"jobs": []}), None),
        "https://boards-api.greenhouse.io/v1/boards/cloudflare/jobs?content=true": (200, json.dumps({"jobs": []}), None),
        "https://boards-api.greenhouse.io/v1/boards/paypay/jobs?content=true": (200, json.dumps({"jobs": []}), None),
    }
    discovery = discover_greenhouse(FakeClient(mapping))
    assert discovery["complete"] is True
    assert len(discovery["items"]) == 1
    assert discovery["items"][0]["external_id"] == "tanium:11"


def test_changed_job_refreshes_embedding_and_stale_row_is_excluded(db, clean_jobs) -> None:
    import os

    from app.search.semantic import semantic_available

    if os.environ.get("GITHUB_ACTIONS") or not semantic_available():
        pytest.skip("Semantic exclusion needs a loaded embedding model, not CI keyword fallback")
    jobs = [_lever_job("ccc", "Software Engineer Intern Backend")]
    mapping = {
        "https://api.lever.co/v0/postings/woven-by-toyota?mode=json&skip=0&limit=100": (200, json.dumps(jobs), None),
        "https://api.lever.co/v0/postings/mujininc?mode=json&skip=0&limit=100": (200, "[]", None),
        "https://api.lever.co/v0/postings/ion?mode=json&skip=0&limit=100": (200, "[]", None),
    }
    _run_source(db, "lever", mapping)
    job = db.query(Job).filter(Job.source_id == source_id(db, "lever")).one()
    row = db.query(JobSemanticEmbedding).filter(JobSemanticEmbedding.job_id == job.id).one()
    first_status = row.status
    jobs[0]["descriptionPlain"] = "Updated Python backend internship with FastAPI."
    mapping["https://api.lever.co/v0/postings/woven-by-toyota?mode=json&skip=0&limit=100"] = (
        200,
        json.dumps(jobs),
        None,
    )
    _run_source(db, "lever", mapping)
    db.refresh(row)
    assert row.status in {"ready", "unknown", "error"}
    row.status = "error"
    row.embedding = None
    db.commit()
    result = search_jobs(db, "Python backend", mode="semantic", limit=10)
    assert all(hit.job_id != job.id for hit in result.hits)
    assert first_status in {"ready", "unknown", "error"}
    assert db.query(RawSnapshot).count() >= 2
    assert db.query(JobFact).filter(JobFact.job_id == job.id, JobFact.is_current.is_(True)).count() >= 1

from app.extract.pipeline import parse_source_job
from app.ingest.http import is_bot_challenge
from app.ingest.japan_dev import discover_urls as japan_dev_urls
from app.ingest.sitemap import parse_sitemap_locs
from app.ingest.tokyo_dev import discover_urls as tokyo_dev_urls
from app.search.dedup import normalize_company, normalize_title
from tests.conftest import FIXTURES


def test_japan_dev_extracts_salary_stack_and_conflict(japan_dev_html: str) -> None:
    extraction = parse_source_job(
        "japan_dev",
        japan_dev_html,
        "https://japan-dev.com/jobs/90ds/90ds-ai-engineer-voice-2jzeb6",
    )
    assert extraction is not None
    assert extraction.title == "AI Engineer (Voice)"
    assert extraction.company == "90dS"
    assert extraction.salary_min == 6_000_000
    assert extraction.salary_max == 9_000_000
    assert extraction.remote_level == "partial"
    assert extraction.japanese_level == "conversational"
    assert extraction.jlpt_level is None
    assert "LLM" in extraction.stack or "AI" in extraction.stack
    assert "Python" not in extraction.stack
    assert extraction.overseas_application == "yes"
    assert extraction.overseas_employment == "no"
    assert extraction.overseas_conflict is True
    assert extraction.uzbekistan_eligibility == "no"
    assert extraction.employment_type == "full_time"
    assert extraction.deadline is not None
    assert any(fact.field == "overseas_conflict" for fact in extraction.facts)
    assert any(fact.json_path for fact in extraction.facts)


def test_full_remote_japan_only_is_not_overseas(japan_dev_full_remote_html: str) -> None:
    extraction = parse_source_job(
        "japan_dev",
        japan_dev_full_remote_html,
        "https://japan-dev.com/jobs/abbeal/abbeal-founding-senior-firmware-engineer-cc-motor-control-iot-fully-remote-lo1e7j",
    )
    assert extraction is not None
    assert extraction.remote_level == "full"
    assert extraction.work_mode == "remote"
    assert extraction.overseas_employment == "no"
    assert extraction.overseas_ok == "no"
    assert extraction.uzbekistan_eligibility == "no"
    assert extraction.japanese_level == "none"
    assert extraction.salary_min is None
    assert "C++" in extraction.stack or "ROS2" in extraction.stack


def test_tokyo_dev_extracts_apply_from_abroad(tokyo_dev_html: str) -> None:
    extraction = parse_source_job(
        "tokyo_dev",
        tokyo_dev_html,
        "https://www.tokyodev.com/companies/paypay-securities/jobs/backend-engineer",
    )
    assert extraction is not None
    assert extraction.company == "PayPay Securities"
    assert extraction.remote_level == "partial"
    assert extraction.overseas_application == "yes"
    assert extraction.relocation == "required"
    assert extraction.overseas_employment != "yes"
    assert extraction.uzbekistan_eligibility != "yes"
    assert extraction.japanese_level == "none"
    assert extraction.experience_min_years == 5
    assert extraction.employment_type == "full_time"
    assert "Python" in extraction.stack
    assert "Java" in extraction.stack


def test_sitemaps_keep_only_job_urls() -> None:
    japan_xml = (FIXTURES / "japan_dev_sitemap.xml").read_text(encoding="utf-8")
    tokyo_xml = (FIXTURES / "tokyo_dev_sitemap.xml").read_text(encoding="utf-8")
    assert japan_dev_urls(japan_xml) == [
        "https://japan-dev.com/jobs/90ds/90ds-ai-engineer-voice-2jzeb6",
        "https://japan-dev.com/jobs/example/full-remote-overseas",
    ]
    assert tokyo_dev_urls(tokyo_xml) == [
        "https://www.tokyodev.com/companies/paypay-securities/jobs/backend-engineer"
    ]
    assert "https://japan-dev.com/jobs" not in japan_dev_urls(japan_xml)
    assert parse_sitemap_locs(japan_xml)


def test_cloudflare_challenge_is_detected() -> None:
    html = (FIXTURES / "cloudflare_challenge.html").read_text(encoding="utf-8")
    assert is_bot_challenge(403, html) is True
    assert is_bot_challenge(200, html) is True
    assert is_bot_challenge(200, "<html><body>Backend Engineer</body></html>") is False


def test_duplicate_normalization() -> None:
    assert normalize_company("90dS Inc.") == normalize_company("90dS")
    assert normalize_title("AI Engineer (Voice)") == normalize_title("AI Engineer Voice")

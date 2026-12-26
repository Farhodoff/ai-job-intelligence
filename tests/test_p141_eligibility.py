from datetime import date

from app.db.models import Job
from app.extract.engine import extract_from_html
from app.extract.rules import detect_english, detect_graduate, detect_internship_dates, detect_remote, detect_salary_period
from app.ingest.lifecycle import OUT_OF_SCOPE
from app.match.eligibility import evaluate_eligibility
from app.match.profile import RELOCATION_PROFILE, TEST_PROFILE
from app.match.service import match_jobs
from app.search.dedup import mark_duplicates, role_tokens
from tests.conftest import source_id
from tests.test_p14_corpus import FakeClient, _lever_job, _run_source
import json


def _job(**kwargs) -> Job:
    job = Job(
        source_id=kwargs.pop("source_id", 1),
        external_id=kwargs.pop("external_id", "x"),
        url=kwargs.pop("url", "https://example.com/job"),
        title=kwargs.pop("title", "Role"),
        company=kwargs.pop("company", "Co"),
        description_text=kwargs.pop("description_text", ""),
        status=kwargs.pop("status", "active"),
        facts=[],
    )
    for key, value in kwargs.items():
        setattr(job, key, value)
    return job


def test_remote_only_onsite_woven_is_incompatible() -> None:
    job = _job(
        title="Software Engineer, Backend & Frontend & Facility (FY27 Internship)",
        work_mode="onsite",
        labels={"attendance": "onsite"},
        overseas_application="yes",
        visa_coe_support="yes",
        employment_type="intern",
        english_requirement=None,
        japanese_level=None,
        experience_min_years=0,
    )
    result = evaluate_eligibility(job, TEST_PROFILE)
    location = next(check for check in result.checks if check.name == "location")
    assert location.state == "incompatible"
    assert result.status == "incompatible"


def test_relocation_profile_keeps_onsite_as_needs_verification() -> None:
    job = _job(
        title="Software Engineer Intern",
        work_mode="onsite",
        labels={"attendance": "onsite"},
        overseas_application="yes",
        visa_coe_support="yes",
        employment_type="intern",
        experience_min_years=0,
        japanese_level="none",
        english_requirement="none",
    )
    remote_only = evaluate_eligibility(job, TEST_PROFILE)
    relocate = evaluate_eligibility(job, RELOCATION_PROFILE)
    assert remote_only.status == "incompatible"
    assert relocate.status == "needs_verification"
    assert next(check for check in relocate.checks if check.name == "location").state == "needs_verification"


def test_worldwide_remote_payment_unknown_is_needs_verification_not_yes() -> None:
    job = _job(
        title="DX intern",
        work_mode="remote",
        remote_level="full",
        overseas_employment="yes",
        overseas_application="yes",
        uzbekistan_eligibility="unknown",
        payment_contract_eligibility="unknown",
        employment_type="intern",
        experience_min_years=0,
        japanese_level="none",
        english_requirement="none",
    )
    result = evaluate_eligibility(job, TEST_PROFILE)
    location = next(check for check in result.checks if check.name == "location")
    assert result.status == "needs_verification"
    assert location.state == "needs_verification"
    assert "Uzbekistan payment/contract" in location.reason or "not confirmed" in location.reason or "Global remote" in location.reason


def test_english_or_japanese_and_preferred_are_not_mandatory() -> None:
    level, quote = detect_english("Professional working proficiency in English or Japanese (reading/writing/speaking)")
    assert level is None
    assert quote is not None
    level, quote = detect_english("PREFERRED QUALIFICATIONS Exposure to cloud. Business-level proficiency in English")
    assert level == "preferred"
    job = _job(english_requirement="preferred", japanese_level="none", employment_type="intern", work_mode="remote", remote_level="full", experience_min_years=0)
    english = next(check for check in evaluate_eligibility(job, TEST_PROFILE).checks if check.name == "english")
    assert english.state == "matched"


def test_n1_and_expired_are_incompatible() -> None:
    n1 = _job(jlpt_level="n1", japanese_level="native", english_requirement="none", employment_type="intern", experience_min_years=0)
    assert next(check for check in evaluate_eligibility(n1, TEST_PROFILE).checks if check.name == "japanese").state == "incompatible"
    expired = _job(deadline=date(2020, 1, 1), deadline_status="expired", employment_type="intern")
    assert evaluate_eligibility(expired, TEST_PROFILE).status == "incompatible"


def test_fy27_internship_is_not_27_cohort() -> None:
    year, is_new_grad, quote, status = detect_graduate(
        "FY27 Internship in Tokyo. Start date: June 1, 2027.",
        title="Software Engineer, Backend (FY27 Internship)",
        employment_type="intern",
    )
    assert year is None
    assert is_new_grad is False
    start, deadline, start_quote, due_quote = detect_internship_dates(
        "Start date: June 1, 2027 (Tuesday) FINAL APPLICATION DUE DATES Tokyo-based Japanese students: March 19, 2027 (Friday)"
    )
    assert start == date(2027, 6, 1)
    assert deadline == date(2027, 3, 19)


def test_remote_not_eligible_and_hourly_without_amount() -> None:
    mode, quote = detect_remote("Must be available for a 3-month on-site internship in 2027 (During the internship, remote is not eligible.)")
    assert mode == "onsite"
    period, period_quote = detect_salary_period("Salary Type: Hourly wage")
    assert period == "hour"


def test_woven_html_extracts_onsite_and_not_graduation_cohort() -> None:
    html = """
    <html><script type="application/ld+json">
    {"@type":"JobPosting","title":"Software Engineer, Backend & Frontend & Facility (FY27 Internship)","employmentType":"INTERN",
     "description":"Must be available for a 3-month on-site internship in 2027 (During the internship, remote is not eligible.) Professional working proficiency in English or Japanese. Salary Type: Hourly wage. Start date: June 1, 2027. Tokyo-based Japanese students: March 19, 2027. International students visa support.",
     "hiringOrganization":{"name":"Woven by Toyota"}}
    </script><p>Must be available for a 3-month on-site internship in 2027 (During the internship, remote is not eligible.) Professional working proficiency in English or Japanese. Salary Type: Hourly wage. Start date: June 1, 2027. Tokyo-based Japanese students: March 19, 2027.</p></html>
    """
    extraction = extract_from_html(html, "https://jobs.lever.co/woven-by-toyota/example", "lever")
    assert extraction is not None
    assert extraction.work_mode == "onsite"
    assert extraction.is_new_grad is False
    assert extraction.graduation_cohort is None
    assert extraction.english_requirement is None
    assert extraction.salary_period == "hour"
    assert extraction.deadline == date(2027, 3, 19)
    result = evaluate_eligibility(
        _job(
            work_mode=extraction.work_mode,
            labels={"attendance": extraction.attendance or "onsite"},
            english_requirement=extraction.english_requirement,
            employment_type=extraction.employment_type,
            experience_min_years=0,
            overseas_application="yes",
        ),
        TEST_PROFILE,
    )
    assert result.status == "incompatible"


def test_bilingual_role_groups_confident_pairs_only() -> None:
    en = role_tokens("Software Engineer, Backend & Frontend & Facility (FY27 Internship)")
    ja = role_tokens("ソフトウェアエンジニア・Backend & Frontend & Facility (FY27 インターンシップ)")
    assert len(en & ja) >= 3
    other = role_tokens("Junior ML Platform Engineer, AD (FY27 Internship)")
    assert len(en & other) / len(en | other) < 0.8


def test_bilingual_duplicates_and_out_of_scope_hide_not_delete(db, clean_jobs) -> None:
    en = _lever_job("aaa", "Software Engineer, Backend & Frontend & Facility (FY27 Internship)")
    ja = _lever_job("bbb", "ソフトウェアエンジニア・Backend & Frontend & Facility (FY27 インターンシップ)")
    ja["hostedUrl"] = "https://jobs.lever.co/woven-by-toyota/bbb"
    hardware = _lever_job("hw1", "Robotics Mechanical Engineer, Robot PF Hardware (FY27 Internship)")
    mapping = {
        "https://api.lever.co/v0/postings/woven-by-toyota?mode=json&skip=0&limit=100": (
            200,
            json.dumps([en, ja, hardware]),
            None,
        ),
        "https://api.lever.co/v0/postings/mujininc?mode=json&skip=0&limit=100": (200, "[]", None),
        "https://api.lever.co/v0/postings/ion?mode=json&skip=0&limit=100": (200, "[]", None),
    }
    preexisting = Job(
        source_id=source_id(db, "lever"),
        external_id="woven-by-toyota:hw1",
        url="https://jobs.lever.co/woven-by-toyota/hw1",
        title="Robotics Mechanical Engineer, Robot PF Hardware (FY27 Internship)",
        company="Woven by Toyota",
        status="active",
        description_text="hardware intern",
    )
    db.add(preexisting)
    db.commit()
    _run_source(db, "lever", mapping)
    jobs = db.query(Job).filter(Job.source_id == source_id(db, "lever")).all()
    hidden = [job for job in jobs if job.external_id == "woven-by-toyota:hw1"]
    assert hidden
    assert hidden[0].status == OUT_OF_SCOPE
    assert db.query(Job).filter(Job.external_id == "woven-by-toyota:hw1").count() == 1
    bilingual = [job for job in jobs if "Backend" in job.title or "ソフトウェアエンジニア" in job.title]
    marked = mark_duplicates(db)
    db.commit()
    assert marked >= 1
    parents = [job for job in bilingual if job.duplicate_of_id is None]
    children = [job for job in bilingual if job.duplicate_of_id is not None]
    assert len(parents) == 1
    assert children


def test_match_hides_incompatible_and_boosts_global_remote(db, clean_jobs) -> None:
    source = source_id(db, "lever")
    onsite = Job(
        source_id=source,
        external_id="onsite-1",
        url="https://jobs.lever.co/woven-by-toyota/onsite-1",
        title="Backend intern onsite",
        company="Woven",
        status="active",
        work_mode="onsite",
        labels={"attendance": "onsite"},
        employment_type="intern",
        experience_min_years=0,
        japanese_level="none",
        english_requirement="none",
        stack=["Python"],
        description_text="Python backend internship onsite Tokyo",
    )
    remote = Job(
        source_id=source,
        external_id="remote-1",
        url="https://solara.co.jp/recruit/jobs/dx-support-intern",
        title="DX intern remote",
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
        description_text="Python remote intern worldwide",
    )
    db.add_all([onsite, remote])
    db.commit()
    payload = match_jobs(db, TEST_PROFILE, limit=5)
    assert all(item["eligibility"] != "incompatible" for item in payload["items"])
    assert any(item["job"].id == remote.id for item in payload["items"])
    assert any(item["job"].id == onsite.id for item in payload["rejected"])
    relocate = match_jobs(db, RELOCATION_PROFILE, limit=5)
    assert any(item["job"].id == onsite.id for item in relocate["items"])
    assert all(item["job"].id != onsite.id or item["eligibility"] != "eligible" for item in relocate["items"])

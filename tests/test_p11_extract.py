from pathlib import Path

from app.extract.llm import validate_llm_payload
from app.extract.pipeline import parse_source_job

FIXTURES = Path(__file__).parent / "fixtures" / "p11"


def _extract(name: str):
    html = (FIXTURES / name).read_text(encoding="utf-8")
    extraction = parse_source_job("tokyo_dev", html, f"https://example.com/jobs/{name}")
    assert extraction is not None
    return extraction


def test_missing_salary_stays_null_and_ignores_related_card() -> None:
    extraction = _extract("missing_salary.html")
    assert extraction.salary_min is None
    assert extraction.salary_max is None
    assert extraction.employment_type == "full_time"
    assert extraction.deadline is not None


def test_unrelated_salary_card_is_not_used() -> None:
    extraction = _extract("unrelated_salary_card.html")
    assert extraction.salary_min is None
    assert extraction.salary_max is None


def test_graduation_cohorts_are_distinguished() -> None:
    first = _extract("cohort_27.html")
    second = _extract("cohort_28.html")
    assert first.graduation_cohort == "2027"
    assert second.graduation_cohort == "2028"
    assert first.salary_min == 4_000_000
    assert second.jlpt_level == "n2"


def test_n2_is_not_inferred_from_business_japanese() -> None:
    n2 = _extract("n2_required.html")
    business = _extract("business_japanese.html")
    assert n2.jlpt_level == "n2"
    assert business.japanese_level == "business"
    assert business.jlpt_level is None


def test_english_mandatory_and_professional_experience() -> None:
    english = _extract("english_mandatory.html")
    experience = _extract("professional_experience.html")
    assert english.english_requirement == "mandatory"
    assert english.experience_min_years == 5
    assert experience.experience_kind == "professional_required"
    assert experience.experience_min_years == 5


def test_expired_deadline_and_employment_type() -> None:
    extraction = _extract("expired_deadline.html")
    assert extraction.deadline.isoformat() == "2024-01-15"
    assert extraction.deadline_status == "expired"
    assert extraction.employment_type == "intern"


def test_japan_only_remote_is_not_uzbekistan_eligible() -> None:
    extraction = _extract("japan_only_remote.html")
    assert extraction.work_mode == "remote"
    assert extraction.overseas_employment == "no"
    assert extraction.uzbekistan_eligibility == "no"


def test_global_remote_allows_overseas_employment_but_uzbekistan_stays_unknown() -> None:
    extraction = _extract("global_remote.html")
    assert extraction.overseas_employment == "yes"
    assert extraction.uzbekistan_eligibility == "unknown"
    assert extraction.payment_contract_eligibility == "unknown"


def test_overseas_application_with_relocation_is_not_overseas_employment() -> None:
    extraction = _extract("apply_abroad_relocate.html")
    assert extraction.overseas_application == "yes"
    assert extraction.relocation == "required"
    assert extraction.overseas_employment == "no"
    assert extraction.visa_coe_support == "yes"
    assert extraction.uzbekistan_eligibility == "no"


def test_conflicting_evidence_is_recorded() -> None:
    extraction = _extract("conflicting_evidence.html")
    assert extraction.overseas_application == "yes"
    assert extraction.overseas_employment == "no"
    assert extraction.overseas_conflict is True
    assert extraction.graduation_cohort is None
    assert any(fact.field == "graduation_cohort" and fact.status == "conflicting" for fact in extraction.facts)


def test_unknown_uzbekistan_contract_and_payment() -> None:
    extraction = _extract("uzbekistan_unknown_payment.html")
    assert extraction.overseas_application == "yes"
    assert extraction.uzbekistan_eligibility == "unknown"
    assert extraction.payment_contract_eligibility == "unknown"


def test_job63_style_company_blurb_is_not_visa_conflict() -> None:
    both_no = parse_source_job(
        "japan_dev",
        (FIXTURES / "visa_both_no.html").read_text(encoding="utf-8"),
        "https://example.com/jobs/visa-both-no",
    )
    conflict = parse_source_job(
        "japan_dev",
        (FIXTURES / "visa_real_conflict.html").read_text(encoding="utf-8"),
        "https://example.com/jobs/visa-real-conflict",
    )
    assert both_no is not None
    assert both_no.visa_coe_support == "no"
    assert conflict is not None
    assert conflict.visa_coe_support == "conflicting"


def test_negated_visa_sponsorship_is_not_conflicting() -> None:
    extraction = parse_source_job(
        "japan_dev",
        (Path(__file__).parent / "fixtures" / "japan_dev_job.html").read_text(encoding="utf-8"),
        "https://japan-dev.com/jobs/90ds/90ds-ai-engineer-voice-2jzeb6",
    )
    assert extraction is not None
    assert extraction.visa_coe_support == "no"
    assert extraction.relocation == "no"
    assert extraction.jlpt_level is None
    firmware = parse_source_job(
        "japan_dev",
        (Path(__file__).parent / "fixtures" / "japan_dev_full_remote.html").read_text(encoding="utf-8"),
        "https://japan-dev.com/jobs/abbeal/firmware",
    )
    assert firmware is not None
    assert firmware.visa_coe_support == "no"
    assert firmware.salary_min is None


def test_llm_rejects_unsupported_quotes() -> None:
    facts = validate_llm_payload(
        {
            "facts": [
                {"field": "jlpt_level", "value": "n2", "quote": "JLPT N2 required"},
                {"field": "uzbekistan_eligibility", "value": "yes", "quote": "invented quote"},
            ]
        },
        "JLPT N2 required. Full remote.",
    )
    assert [fact.field for fact in facts] == ["jlpt_level"]
    assert facts[0].quote == "JLPT N2 required"

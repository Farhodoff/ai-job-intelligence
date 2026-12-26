from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.db.models import Job, JobFact
from app.match.profile import CandidateProfile

JLPT_RANK = {
    "none": 0,
    "n5": 1,
    "n4": 2,
    "conversational": 3,
    "n3": 3,
    "business": 4,
    "n2": 4,
    "fluent": 5,
    "native": 5,
    "n1": 5,
}


@dataclass
class RequirementCheck:
    name: str
    state: str
    job_value: str | None
    candidate_value: str | None
    reason: str
    evidence: list[dict] = field(default_factory=list)


@dataclass
class EligibilityResult:
    status: str
    checks: list[RequirementCheck]


def evaluate_eligibility(job: Job, profile: CandidateProfile, facts: list[JobFact] | None = None) -> EligibilityResult:
    facts = facts if facts is not None else [fact for fact in job.facts if fact.is_current]
    checks = [
        _closed_check(job, facts),
        _japanese_check(job, profile, facts),
        _english_check(job, profile, facts),
        _location_check(job, profile, facts),
        _experience_check(job, profile, facts),
        _graduate_check(job, profile, facts),
        _internship_check(job, profile, facts),
        _salary_check(job, profile, facts),
    ]
    if any(check.state == "incompatible" for check in checks):
        status = "incompatible"
    elif any(check.state in {"unknown", "needs_verification"} for check in checks):
        status = "needs_verification"
    else:
        status = "eligible"
    return EligibilityResult(status=status, checks=checks)


def _closed_check(job: Job, facts: list[JobFact]) -> RequirementCheck:
    expired = job.deadline_status == "expired" or (job.deadline is not None and job.deadline < date.today())
    if job.status == "closed" or expired:
        return RequirementCheck(
            "vacancy_status",
            "incompatible",
            job.status if job.status == "closed" else "expired",
            None,
            "Closed or expired vacancies are not eligible.",
            _evidence(facts, {"deadline", "deadline_status"}, job.url),
        )
    return RequirementCheck("vacancy_status", "matched", job.status, None, "Vacancy is listable.", [])


def _japanese_check(job: Job, profile: CandidateProfile, facts: list[JobFact]) -> RequirementCheck:
    required = _language_rank(job.jlpt_level) or _language_rank(job.japanese_level)
    candidate = _language_rank(profile.jlpt)
    evidence = _evidence(facts, {"jlpt_level", "japanese_level"}, job.url)
    job_value = job.jlpt_level or job.japanese_level
    if required is None:
        return RequirementCheck(
            "japanese",
            "needs_verification",
            job_value,
            profile.jlpt,
            "Japanese requirement is unknown and is not treated as yes.",
            evidence,
        )
    if candidate is None:
        return RequirementCheck(
            "japanese",
            "needs_verification",
            job_value,
            profile.jlpt,
            "Candidate JLPT is unknown.",
            evidence,
        )
    if required > candidate:
        return RequirementCheck(
            "japanese",
            "incompatible",
            job_value,
            profile.jlpt,
            "Mandatory Japanese level is above the candidate JLPT.",
            evidence,
        )
    return RequirementCheck("japanese", "matched", job_value, profile.jlpt, "Japanese requirement is met.", evidence)


def _english_check(job: Job, profile: CandidateProfile, facts: list[JobFact]) -> RequirementCheck:
    requirement = (job.english_requirement or "unknown").lower()
    english = (profile.english or "unknown").lower()
    evidence = _evidence(facts, {"english_requirement"}, job.url)
    if requirement in {"none", "optional", "not_required", "preferred"}:
        return RequirementCheck("english", "matched", requirement, english, "English is not mandatory.", evidence)
    if requirement == "mandatory":
        if english in {"unavailable", "none", "no"}:
            return RequirementCheck(
                "english",
                "incompatible",
                requirement,
                english,
                "English is mandatory and the candidate marked English unavailable.",
                evidence,
            )
        if english in {"unknown", ""}:
            return RequirementCheck(
                "english",
                "needs_verification",
                requirement,
                english,
                "English is mandatory and the candidate level is unknown.",
                evidence,
            )
        return RequirementCheck("english", "matched", requirement, english, "Candidate reports usable English.", evidence)
    return RequirementCheck(
        "english",
        "needs_verification",
        requirement,
        english,
        "English requirement is unknown and is not treated as yes.",
        evidence,
    )


def _location_check(job: Job, profile: CandidateProfile, facts: list[JobFact]) -> RequirementCheck:
    country = (profile.country or "").strip().lower()
    evidence = _evidence(
        facts,
        {
            "overseas_ok",
            "overseas_application",
            "overseas_employment",
            "uzbekistan_eligibility",
            "payment_contract_eligibility",
            "work_location",
            "remote_level",
            "work_mode",
            "attendance",
            "relocation",
            "visa_coe_support",
        },
        job.url,
    )
    attendance = _attendance(job)
    remote_only = _wants_remote_only(profile)
    relocate = bool(profile.willing_to_relocate)
    japan_resident_only = (
        job.uzbekistan_eligibility == "no"
        or job.overseas_employment == "no"
        or ((job.work_location or "").lower() == "japan" and job.remote_level in {None, "none"} and attendance == "onsite")
    )
    already_live = job.relocation == "no" and job.overseas_employment == "no"
    if country and country not in {"japan", "jp", "日本"}:
        if remote_only and attendance in {"onsite", "hybrid_required"}:
            return RequirementCheck(
                "location",
                "incompatible",
                attendance,
                profile.desired_work_mode,
                "Remote-only profile is incompatible with onsite or mandatory hybrid work.",
                evidence,
            )
        if japan_resident_only and not relocate:
            return RequirementCheck(
                "location",
                "incompatible",
                job.uzbekistan_eligibility,
                profile.country,
                "Japan-resident or Japan-only work cannot be treated as Uzbekistan remote work.",
                evidence,
            )
        if already_live or (job.overseas_employment == "no" and attendance in {"onsite", "hybrid_required"} and not relocate):
            return RequirementCheck(
                "location",
                "incompatible",
                job.overseas_employment,
                profile.country,
                "Japan-resident or Japan-only work cannot be treated as Uzbekistan remote work.",
                evidence,
            )
        if relocate and attendance in {"onsite", "hybrid_required"}:
            return RequirementCheck(
                "location",
                "needs_verification",
                attendance,
                "relocate",
                "Relocation to an onsite role is not confirmed as Uzbekistan remote employment.",
                evidence,
            )
        if job.overseas_application == "yes" and job.overseas_employment != "yes":
            return RequirementCheck(
                "location",
                "needs_verification",
                job.overseas_application,
                profile.country,
                "Overseas application or visa support is not evidence of overseas or Uzbekistan remote work.",
                evidence,
            )
        if job.overseas_employment == "yes" or (job.remote_level == "full" and job.overseas_ok == "yes"):
            if job.payment_contract_eligibility != "yes":
                return RequirementCheck(
                    "location",
                    "needs_verification",
                    job.payment_contract_eligibility,
                    profile.country,
                    "Global remote stays needs verification until Uzbekistan payment/contract is confirmed.",
                    evidence,
                )
            if country in {"uzbekistan", "uz"} and job.uzbekistan_eligibility != "yes":
                return RequirementCheck(
                    "location",
                    "needs_verification",
                    job.uzbekistan_eligibility,
                    profile.country,
                    "Uzbekistan eligibility is not confirmed.",
                    evidence,
                )
            return RequirementCheck(
                "location",
                "matched",
                job.uzbekistan_eligibility,
                profile.country,
                "Overseas work and payment/contract are confirmed.",
                evidence,
            )
        return RequirementCheck(
            "location",
            "needs_verification",
            job.overseas_employment,
            profile.country,
            "Overseas work eligibility is unknown and is not treated as yes.",
            evidence,
        )
    if not country:
        return RequirementCheck(
            "location",
            "needs_verification",
            job.work_location,
            profile.country,
            "Candidate country is unknown.",
            evidence,
        )
    return RequirementCheck("location", "matched", job.work_location, profile.country, "Candidate is in Japan.", evidence)


def _wants_remote_only(profile: CandidateProfile) -> bool:
    mode = (profile.desired_work_mode or "").lower()
    return mode in {"remote", "remote-only", "full_remote", "full-remote"} and not profile.willing_to_relocate


def _attendance(job: Job) -> str:
    labels = job.labels or {}
    labeled = str(labels.get("attendance") or "").lower()
    if labeled in {"onsite", "hybrid_required", "remote", "hybrid"}:
        return labeled
    mode = (job.work_mode or "").lower()
    if mode in {"onsite", "hybrid_required"}:
        return mode
    if mode == "hybrid":
        return "hybrid_required" if job.remote_level in {None, "none", "partial"} else "hybrid"
    if mode == "remote" or job.remote_level == "full":
        return "remote"
    return "unknown"


def _experience_check(job: Job, profile: CandidateProfile, facts: list[JobFact]) -> RequirementCheck:
    evidence = _evidence(facts, {"experience_min_years", "seniority", "experience_kind"}, job.url)
    years = profile.professional_experience_years or 0
    entry = (profile.seniority or "").lower() in {"entry-level", "entry", "internship", "new-grad"} or years < 1
    if job.experience_min_years is not None and job.experience_min_years >= 2 and years < job.experience_min_years:
        return RequirementCheck(
            "experience",
            "incompatible",
            str(job.experience_min_years),
            str(years),
            "Strict professional experience requirement is not met.",
            evidence,
        )
    if (job.seniority or "").lower() in {"senior", "lead", "manager"} and entry:
        return RequirementCheck(
            "experience",
            "incompatible",
            job.seniority,
            profile.seniority,
            "Senior role is incompatible with an entry-level profile.",
            evidence,
        )
    if job.experience_min_years is None and not job.seniority:
        return RequirementCheck(
            "experience",
            "needs_verification",
            None,
            str(years),
            "Experience requirement is unknown and is not treated as yes.",
            evidence,
        )
    return RequirementCheck(
        "experience",
        "matched",
        str(job.experience_min_years) if job.experience_min_years is not None else job.seniority,
        str(years),
        "Experience requirement is compatible.",
        evidence,
    )


def _graduate_check(job: Job, profile: CandidateProfile, facts: list[JobFact]) -> RequirementCheck:
    evidence = _evidence(facts, {"graduate_year", "graduation_cohort", "is_new_grad"}, job.url)
    job_cohort = _normalize_cohort(job.graduation_cohort or job.graduate_year)
    candidate_cohort = _normalize_cohort(profile.graduation_cohort)
    if job.is_new_grad or job_cohort:
        if not candidate_cohort:
            return RequirementCheck(
                "new_grad",
                "needs_verification",
                job_cohort,
                profile.graduation_cohort,
                "New-grad vacancy requires a graduation cohort.",
                evidence,
            )
        if job_cohort and candidate_cohort != job_cohort:
            return RequirementCheck(
                "new_grad",
                "incompatible",
                job_cohort,
                candidate_cohort,
                "Graduation cohort does not match the new-grad vacancy.",
                evidence,
            )
        if not profile.current_student and job.is_new_grad:
            return RequirementCheck(
                "new_grad",
                "needs_verification",
                "new_grad",
                profile.graduation_cohort,
                "New-grad eligibility needs confirmation that the candidate is in the target cohort.",
                evidence,
            )
        return RequirementCheck(
            "new_grad",
            "matched",
            job_cohort or "new_grad",
            candidate_cohort,
            "New-grad cohort is compatible.",
            evidence,
        )
    return RequirementCheck("new_grad", "matched", None, profile.graduation_cohort, "Vacancy is not new-grad specific.", evidence)


def _internship_check(job: Job, profile: CandidateProfile, facts: list[JobFact]) -> RequirementCheck:
    evidence = _evidence(facts, {"employment_type"}, job.url)
    job_intern = (job.employment_type or "").lower() in {"internship", "intern"}
    wants_intern = (profile.desired_employment or "").lower() in {"internship", "intern"} or (
        profile.seniority or ""
    ).lower() == "internship"
    if job_intern and not wants_intern and not profile.current_student:
        return RequirementCheck(
            "internship",
            "incompatible",
            job.employment_type,
            profile.desired_employment,
            "Internship vacancy is separate from experienced-hire eligibility.",
            evidence,
        )
    if wants_intern and job.employment_type and not job_intern and (job.experience_min_years or 0) >= 2:
        return RequirementCheck(
            "internship",
            "incompatible",
            job.employment_type,
            profile.desired_employment,
            "Experienced full-time role is not an internship match.",
            evidence,
        )
    if wants_intern and not job.employment_type:
        return RequirementCheck(
            "internship",
            "needs_verification",
            job.employment_type,
            profile.desired_employment,
            "Employment type is unknown for an internship search.",
            evidence,
        )
    return RequirementCheck(
        "internship",
        "matched",
        job.employment_type,
        profile.desired_employment,
        "Internship constraint is not violated.",
        evidence,
    )


def _salary_check(job: Job, profile: CandidateProfile, facts: list[JobFact]) -> RequirementCheck:
    pref = profile.salary_preference
    evidence = _evidence(facts, {"salary_min", "salary_max", "salary_currency", "salary_period", "salary"}, job.url)
    if pref is None or pref.amount is None:
        return RequirementCheck("salary", "matched", job.salary_raw, None, "No salary preference was provided.", evidence)
    if not job.salary_currency or not job.salary_period or (job.salary_min is None and job.salary_max is None):
        return RequirementCheck(
            "salary",
            "needs_verification",
            job.salary_raw,
            f"{pref.amount} {pref.currency}/{pref.period}",
            "Salary cannot be compared without currency, period, and amount evidence.",
            evidence,
        )
    if (pref.currency or "").upper() != (job.salary_currency or "").upper() or (pref.period or "") != (job.salary_period or ""):
        return RequirementCheck(
            "salary",
            "needs_verification",
            f"{job.salary_currency}/{job.salary_period}",
            f"{pref.currency}/{pref.period}",
            "Different currency or period is not compared without conversion evidence.",
            evidence,
        )
    ceiling = job.salary_max or job.salary_min or 0
    if ceiling < pref.amount:
        return RequirementCheck(
            "salary",
            "needs_verification",
            str(ceiling),
            str(pref.amount),
            "Salary preference is a soft constraint and does not by itself make the vacancy incompatible.",
            evidence,
        )
    return RequirementCheck("salary", "matched", str(ceiling), str(pref.amount), "Salary preference is compatible.", evidence)


def _language_rank(value: str | None) -> int | None:
    if not value:
        return None
    return JLPT_RANK.get(value.strip().lower())


def _normalize_cohort(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) == 4:
        return digits[-2:] + "卒"
    if len(digits) == 2:
        return digits + "卒"
    return value.strip()


def _evidence(facts: list[JobFact], fields: set[str], fallback_url: str) -> list[dict]:
    items = []
    for fact in facts:
        if fact.field in fields and fact.is_current:
            items.append(
                {
                    "field": fact.field,
                    "value": fact.value,
                    "quote": fact.quote,
                    "source_url": fact.source_url or fallback_url,
                }
            )
    return items

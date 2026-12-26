from __future__ import annotations

from app.db.models import Job
from app.match.eligibility import EligibilityResult
from app.match.profile import CandidateProfile

# Documented P1.3 weights. Score is independent of hard eligibility.
SCORE_WEIGHTS = {
    "skills": 0.30,
    "role_relevance": 0.25,
    "experience": 0.15,
    "language": 0.15,
    "location": 0.10,
    "salary": 0.05,
}


def score_job(job: Job, profile: CandidateProfile, eligibility: EligibilityResult, retrieval_score: float | None = None) -> dict:
    components = {
        "skills": _skills_score(job, profile),
        "role_relevance": _role_score(job, profile, retrieval_score),
        "experience": _state_score(eligibility, "experience"),
        "language": min(_state_score(eligibility, "japanese"), _state_score(eligibility, "english")),
        "location": _state_score(eligibility, "location"),
        "salary": _salary_score(eligibility),
    }
    total = sum(components[name] * weight for name, weight in SCORE_WEIGHTS.items())
    return {
        "score": round(total, 4),
        "weights": SCORE_WEIGHTS,
        "components": {name: round(value, 4) for name, value in components.items()},
    }


def _skills_score(job: Job, profile: CandidateProfile) -> float:
    wanted = {skill.strip().lower() for skill in profile.skills if skill.strip()}
    if not wanted:
        return 0.0
    haystack = " ".join([job.title or "", " ".join(job.stack or []), job.description_text or ""]).lower()
    hits = sum(1 for skill in wanted if skill in haystack)
    return hits / len(wanted)


def _role_score(job: Job, profile: CandidateProfile, retrieval_score: float | None) -> float:
    title = (job.title or "").lower()
    skill_hit = any(skill.strip().lower() in title for skill in profile.skills if skill.strip())
    base = 0.7 if skill_hit else 0.3
    if retrieval_score is None:
        return base
    return max(0.0, min(1.0, 0.5 * base + 0.5 * max(0.0, min(1.0, retrieval_score))))


def _state_score(eligibility: EligibilityResult, name: str) -> float:
    check = next((item for item in eligibility.checks if item.name == name), None)
    if check is None:
        return 0.0
    if check.state == "matched":
        return 1.0
    if check.state in {"unknown", "needs_verification"}:
        return 0.4
    return 0.0


def _salary_score(eligibility: EligibilityResult) -> float:
    check = next((item for item in eligibility.checks if item.name == "salary"), None)
    if check is None:
        return 0.4
    if check.state == "matched":
        return 1.0
    return 0.4

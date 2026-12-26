from sqlalchemy.orm import Session, joinedload

from app.db.models import Job
from app.ingest.lifecycle import LISTABLE_STATUSES
from app.match.eligibility import evaluate_eligibility
from app.match.profile import CandidateProfile
from app.match.scoring import score_job
from app.search.hybrid import search_jobs

ELIGIBILITY_RANK = {
    "eligible": 0,
    "confirmed_eligible": 0,
    "needs_verification": 1,
    "incompatible": 2,
}


def match_jobs(
    db: Session,
    profile: CandidateProfile,
    *,
    query: str | None = None,
    mode: str = "hybrid",
    limit: int = 5,
    offset: int = 0,
    rejected_limit: int | None = None,
) -> dict:
    retrieval_scores: dict[int, float] = {}
    if query:
        retrieved = search_jobs(db, query, mode=mode, limit=max(limit + offset, 20), offset=0)
        retrieval_scores = {hit.job_id: hit.fused_score for hit in retrieved.hits}
        job_ids = [hit.job_id for hit in retrieved.hits]
        jobs = (
            db.query(Job)
            .options(joinedload(Job.source), joinedload(Job.facts))
            .filter(Job.id.in_(job_ids or [-1]))
            .all()
        )
        jobs_by_id = {job.id: job for job in jobs}
        ordered = [jobs_by_id[job_id] for job_id in job_ids if job_id in jobs_by_id]
    else:
        ordered = (
            db.query(Job)
            .options(joinedload(Job.source), joinedload(Job.facts))
            .filter(Job.status.in_(list(LISTABLE_STATUSES)), Job.duplicate_of_id.is_(None))
            .order_by(Job.id.asc())
            .all()
        )

    ranked = []
    for job in ordered:
        eligibility = evaluate_eligibility(job, profile)
        scored = score_job(job, profile, eligibility, retrieval_scores.get(job.id))
        ranked.append((job, eligibility, scored))
    ranked.sort(
        key=lambda item: (
            ELIGIBILITY_RANK.get(item[1].status, 9),
            _needs_verification_bucket(item[0], item[1]),
            -item[2]["score"],
            item[0].id,
        )
    )
    visible = [item for item in ranked if item[1].status != "incompatible"]
    rejected = [item for item in ranked if item[1].status == "incompatible"]
    page = visible[offset : offset + limit]
    reject_cap = rejected_limit if rejected_limit is not None else max(limit, 20)
    eligible_total = sum(1 for item in visible if item[1].status in {"eligible", "confirmed_eligible"})
    needs_verification_total = sum(1 for item in visible if item[1].status == "needs_verification")
    return {
        "total": len(visible),
        "rejected_total": len(rejected),
        "eligible_total": eligible_total,
        "needs_verification_total": needs_verification_total,
        "incompatible_total": len(rejected),
        "limit": limit,
        "offset": offset,
        "items": [_serialize(*item) for item in page],
        "rejected": [_serialize(*item) for item in rejected[:reject_cap]],
    }


def _needs_verification_bucket(job: Job, eligibility) -> int:
    if eligibility.status != "needs_verification":
        return 0
    remote = (job.work_mode or "") == "remote" or job.remote_level == "full"
    worldwide = job.overseas_employment == "yes" or job.overseas_ok == "yes"
    if remote and worldwide and job.uzbekistan_eligibility != "yes" and job.payment_contract_eligibility != "yes":
        return 0
    if remote and job.uzbekistan_eligibility != "yes":
        return 1
    return 2


def _serialize(job: Job, eligibility, scored: dict) -> dict:
    return {
        "job": job,
        "eligibility": eligibility.status,
        "score": scored["score"],
        "score_breakdown": scored,
        "requirements": [
            {
                "name": check.name,
                "state": check.state,
                "job_value": check.job_value,
                "candidate_value": check.candidate_value,
                "reason": check.reason,
                "evidence": check.evidence,
            }
            for check in eligibility.checks
        ],
    }

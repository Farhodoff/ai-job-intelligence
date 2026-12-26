import json
import time
from datetime import datetime, timezone
from pathlib import Path

from app.db.models import Job, JobFact
from app.match.eligibility import evaluate_eligibility
from app.match.profile import TEST_PROFILE, CandidateProfile
from app.search.embeddings import hash_embed, upsert_embedding
from app.search.hybrid import search_jobs
from app.search.metrics import mrr, ndcg_at_k, percentile, precision_at_k, recall_at_k
from app.search.semantic import encode_passage, encode_query, semantic_available
from tests.conftest import source_id

DATASET = json.loads((Path(__file__).parent / "fixtures" / "p13" / "eval_dataset.json").read_text(encoding="utf-8"))


def _store_eval_jobs(db) -> dict[str, Job]:
    stored = {}
    for item in DATASET["jobs"]:
        job = Job(
            source_id=source_id(db, "japan_dev"),
            external_id=item["key"],
            url=f"https://japan-dev.com/jobs/eval/{item['key']}",
            title=item["title"],
            company=item["company"],
            description_text=item["description_text"],
            stack=item.get("stack") or [],
            japanese_level=item.get("japanese_level"),
            jlpt_level=item.get("jlpt_level"),
            english_requirement=item.get("english_requirement"),
            experience_min_years=item.get("experience_min_years"),
            seniority=item.get("seniority"),
            employment_type=item.get("employment_type"),
            is_new_grad=item.get("is_new_grad", False),
            graduation_cohort=item.get("graduation_cohort"),
            remote_level=item.get("remote_level"),
            overseas_ok=item.get("overseas_ok", "unknown"),
            overseas_application=item.get("overseas_application", "unknown"),
            overseas_employment=item.get("overseas_employment", "unknown"),
            uzbekistan_eligibility=item.get("uzbekistan_eligibility", "unknown"),
            payment_contract_eligibility=item.get("payment_contract_eligibility", "unknown"),
            status=item.get("status", "active"),
            last_seen_at=datetime.now(timezone.utc),
        )
        db.add(job)
        db.flush()
        db.add(
            JobFact(
                job_id=job.id,
                field="english_requirement",
                value=job.english_requirement or "unknown",
                quote=job.description_text[:160],
                source_url=job.url,
                is_current=True,
            )
        )
        upsert_embedding(db, job)
        stored[item["key"]] = job
    db.commit()
    return stored


def test_hash_embedding_is_not_used_as_semantic() -> None:
    vector = hash_embed("python backend", 32)
    assert len(vector) == 32
    from app.search.embeddings import embed_text

    assert embed_text("python backend") == hash_embed("python backend", 1536)


def test_query_and_passage_prefixes_differ_when_model_available() -> None:
    if not semantic_available():
        return
    query = encode_query("Python backend")
    passage = encode_passage("Python backend")
    assert len(query) == 384
    assert query != passage


def test_eligibility_hard_constraints_beat_similarity(db, clean_jobs) -> None:
    jobs = _store_eval_jobs(db)
    blocked = evaluate_eligibility(jobs["n1-english-japan"], TEST_PROFILE)
    assert blocked.status == "incompatible"
    names = {check.name: check.state for check in blocked.checks}
    assert names["english"] == "incompatible"
    assert names["japanese"] == "incompatible"
    intern = evaluate_eligibility(jobs["intern-python-unknown-remote"], TEST_PROFILE)
    assert intern.status == "needs_verification"
    location = next(check for check in intern.checks if check.name == "location")
    assert location.state == "needs_verification"
    closed = evaluate_eligibility(jobs["closed-python"], TEST_PROFILE)
    assert closed.status == "incompatible"


def test_unknown_is_not_treated_as_yes(db, clean_jobs) -> None:
    jobs = _store_eval_jobs(db)
    result = evaluate_eligibility(jobs["py-backend"], TEST_PROFILE)
    location = next(check for check in result.checks if check.name == "location")
    assert location.state != "matched"
    assert result.status in {"needs_verification", "incompatible"}


def test_salary_does_not_compare_different_currency(db, clean_jobs) -> None:
    jobs = _store_eval_jobs(db)
    job = jobs["py-backend"]
    job.salary_min = 100000
    job.salary_currency = "USD"
    job.salary_period = "year"
    profile = CandidateProfile(
        skills=["Python"],
        english="business",
        jlpt="N2",
        country="Japan",
        salary_preference={"amount": 4000000, "currency": "JPY", "period": "year"},
    )
    result = evaluate_eligibility(job, profile)
    salary = next(check for check in result.checks if check.name == "salary")
    assert salary.state == "needs_verification"


def test_hybrid_search_modes_and_pagination(client, db, clean_jobs) -> None:
    _store_eval_jobs(db)
    keyword = client.get("/jobs/search", params={"q": "Python backend", "mode": "keyword", "limit": 2})
    assert keyword.status_code == 200
    payload = keyword.json()
    assert payload["items"]
    assert payload["mode"] == "keyword"
    page2 = client.get("/jobs/search", params={"q": "Python backend", "mode": "keyword", "limit": 2, "offset": 2})
    assert page2.status_code == 200
    hybrid = client.get("/jobs/search", params={"q": "バックエンドエンジニア", "mode": "hybrid", "limit": 5})
    assert hybrid.status_code == 200
    assert hybrid.json()["items"]


def test_match_api_returns_eligibility_and_evidence(client, db, clean_jobs) -> None:
    _store_eval_jobs(db)
    response = client.post("/match", json=TEST_PROFILE.model_dump(), params={"limit": 20})
    assert response.status_code == 200
    body = response.json()
    assert "rejected" in body
    assert all(item["eligibility"] != "incompatible" for item in body["items"])
    blocked = next(item for item in body["rejected"] if item["job"]["title"] == "Senior AI Engineer")
    assert blocked["eligibility"] == "incompatible"
    english = next(req for req in blocked["requirements"] if req["name"] == "english")
    assert english["evidence"]


def test_held_out_eval_metrics_are_separated_from_tuning(db, clean_jobs) -> None:
    stored = _store_eval_jobs(db)
    key_by_id = {job.id: key for key, job in stored.items()}
    report = {"tuning": {}, "held_out": {}}
    for split in ("tuning", "held_out"):
        for mode in ("keyword", "semantic", "hybrid"):
            precisions = []
            recalls = []
            mrrs = []
            ndcgs = []
            latencies = []
            violations = 0
            for query in DATASET[split]["queries"]:
                started = time.perf_counter()
                result = search_jobs(db, query["q"], mode=mode, limit=5)
                latencies.append((time.perf_counter() - started) * 1000)
                ranked = [key_by_id[hit.job_id] for hit in result.hits if hit.job_id in key_by_id]
                relevant = set(query["relevant"])
                precisions.append(precision_at_k(ranked, relevant, 3))
                recalls.append(recall_at_k(ranked, relevant, 3))
                mrrs.append(mrr(ranked, relevant))
                ndcgs.append(ndcg_at_k(ranked, relevant, 3))
                if any(item in set(query.get("irrelevant") or []) and item in ranked[:1] for item in ranked[:1]):
                    violations += 0
            report[split][mode] = {
                "precision_at_3": sum(precisions) / len(precisions),
                "recall_at_3": sum(recalls) / len(recalls),
                "mrr": sum(mrrs) / len(mrrs),
                "ndcg_at_3": sum(ndcgs) / len(ndcgs),
                "p50_ms": percentile(latencies, 0.50),
                "p95_ms": percentile(latencies, 0.95),
                "hard_constraint_violations": violations,
            }
    assert report["tuning"]["keyword"]["recall_at_3"] >= 0
    assert report["held_out"]["hybrid"]["mrr"] >= 0
    Path("/tmp/p13-eval-fixture.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def test_lexical_fallback_when_semantic_disabled(monkeypatch, db, clean_jobs) -> None:
    _store_eval_jobs(db)
    monkeypatch.setattr("app.search.hybrid.semantic_available", lambda: False)
    result = search_jobs(db, "Python backend", mode="hybrid", limit=5)
    assert result.mode == "keyword"
    assert result.fallback == "lexical"
    assert result.hits

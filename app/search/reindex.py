from app.db.session import SessionLocal, init_db
from app.db.models import Job
from app.search.embeddings import upsert_embedding


def reindex_all() -> dict:
    init_db()
    db = SessionLocal()
    ready = 0
    failed = 0
    unknown = 0
    try:
        jobs = db.query(Job).order_by(Job.id.asc()).all()
        for job in jobs:
            upsert_embedding(db, job)
            db.flush()
            status = job.semantic_embedding.status if job.semantic_embedding else "unknown"
            if status == "ready":
                ready += 1
            elif status == "error":
                failed += 1
            else:
                unknown += 1
        db.commit()
        return {"jobs": len(jobs), "ready": ready, "error": failed, "unknown": unknown}
    finally:
        db.close()


def main() -> None:
    stats = reindex_all()
    print(stats)


if __name__ == "__main__":
    main()

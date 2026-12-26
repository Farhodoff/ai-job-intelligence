import argparse
import os
import socket
import time

from app.config import get_settings
from app.db.session import SessionLocal, init_db
from app.ingest.pipeline import execute_run
from app.ingest.queue import claim_next_run, heartbeat, recover_stale_runs
from app.observability import log_event
from app.scheduler import start_scheduler, stop_scheduler


def worker_id() -> str:
    return os.environ.get("WORKER_ID") or f"{socket.gethostname()}-{os.getpid()}"


def process_once(worker_name: str | None = None) -> int | None:
    name = worker_name or worker_id()
    db = SessionLocal()
    try:
        recover_stale_runs(db)
        heartbeat(db, name, status="idle")
        run = claim_next_run(db, name)
        if run is None:
            return None
        heartbeat(db, name, run, status="running")
        execute_run(db, run)
        from app.monitor.outbox import process_outbox

        process_outbox(db)
        heartbeat(db, name, run, status="idle")
        return run.id
    finally:
        db.close()


def run_forever() -> None:
    init_db()
    start_scheduler()
    name = worker_id()
    log_event("worker_started", worker_id=name)
    try:
        while True:
            process_once(name)
            time.sleep(get_settings().worker_poll_seconds)
    finally:
        stop_scheduler()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Job Intelligence ingest worker")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    init_db()
    if args.once:
        process_once()
        return
    run_forever()


if __name__ == "__main__":
    main()

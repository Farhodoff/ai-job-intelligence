import json
import logging
from typing import Any

logger = logging.getLogger("ai_job.ingest")

SECRET_KEYS = {"authorization", "token", "password", "api_key", "admin_api_token", "openai_api_key"}


def log_event(event: str, **fields: Any) -> None:
    safe = {key: value for key, value in fields.items() if key.lower() not in SECRET_KEYS}
    logger.info("%s %s", event, json.dumps(safe, default=str, ensure_ascii=False))

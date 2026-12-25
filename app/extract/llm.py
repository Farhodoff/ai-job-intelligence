import json
import logging

import httpx

from app.config import get_settings
from app.extract.rules import Extraction, Fact

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You extract structured facts from a Japan job posting.
Only use information that appears in the posting text.
If a field is not stated, return null.
Every non-null field must include a short quote copied from the posting.
Do not guess overseas eligibility from a remote label alone.
Return JSON only."""


def llm_enabled() -> bool:
    return bool(get_settings().openai_api_key)


def extract_with_llm(text: str, source_url: str) -> list[Fact]:
    settings = get_settings()
    if not settings.openai_api_key:
        return []

    schema_hint = {
        "stack": ["Python"],
        "salary_min": 6000000,
        "salary_max": 9000000,
        "japanese_level": "n2",
        "graduate_year": "2027",
        "is_new_grad": False,
        "remote_level": "full",
        "overseas_ok": "no",
        "visa_sponsorship": "no",
        "relocation": "required",
        "quotes": {"overseas_ok": "Applicants must already live in Japan"},
    }
    payload = {
        "model": settings.openai_model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Source URL: {source_url}\n"
                    f"Schema example: {json.dumps(schema_hint)}\n\n"
                    f"Posting:\n{text[:12000]}"
                ),
            },
        ],
    }
    try:
        with httpx.Client(timeout=settings.http_timeout_seconds) as client:
            response = client.post(
                f"{settings.openai_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json=payload,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            data = json.loads(content)
    except Exception:
        logger.exception("LLM extraction failed")
        return []

    quotes = data.get("quotes") or {}
    facts: list[Fact] = []
    for field in [
        "stack",
        "salary_min",
        "salary_max",
        "japanese_level",
        "graduate_year",
        "is_new_grad",
        "remote_level",
        "overseas_ok",
        "visa_sponsorship",
        "relocation",
    ]:
        value = data.get(field)
        quote = quotes.get(field)
        if value in (None, "", []):
            continue
        if not quote or quote not in text:
            continue
        facts.append(Fact(field=field, value=json.dumps(value) if isinstance(value, list) else str(value), quote=quote, confidence=0.75))
    return facts


def merge_llm_facts(extraction: Extraction, facts: list[Fact], text: str) -> None:
    existing = {fact.field for fact in extraction.facts}
    for fact in facts:
        if fact.quote not in text:
            continue
        if fact.field not in existing:
            extraction.facts.append(fact)
        if fact.field == "japanese_level" and not extraction.japanese_level:
            extraction.japanese_level = fact.value
        if fact.field == "remote_level" and not extraction.remote_level:
            extraction.remote_level = fact.value
        if fact.field == "overseas_ok" and extraction.overseas_ok == "unknown":
            extraction.overseas_ok = fact.value
        if fact.field == "graduate_year" and not extraction.graduate_year:
            extraction.graduate_year = fact.value
            extraction.is_new_grad = True
        if fact.field == "stack" and not extraction.stack:
            try:
                parsed = json.loads(fact.value)
                if isinstance(parsed, list):
                    extraction.stack = [str(item) for item in parsed]
            except json.JSONDecodeError:
                extraction.stack = [fact.value]

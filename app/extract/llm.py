import json
import logging
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.config import get_settings
from app.extract.rules import Extraction, Fact, add_fact

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You extract structured facts from a Japan job posting.
Only use information that appears in the posting text.
If a field is not stated, return null.
Every non-null field must include a short quote copied from the posting.
Do not infer JLPT from conversational or business labels.
Do not treat full remote, apply from anywhere, or anywhere in Japan as Uzbekistan eligibility.
An overseas interview or application is not overseas employment.
Return JSON only."""


class LLMFactIn(BaseModel):
    field: str
    value: Any
    quote: str
    json_path: str | None = None


class LLMExtractionIn(BaseModel):
    facts: list[LLMFactIn] = Field(default_factory=list)
    salary_min: int | None = None
    salary_max: int | None = None
    japanese_level: str | None = None
    jlpt_level: str | None = None
    graduate_year: str | None = None
    quotes: dict[str, str] = Field(default_factory=dict)


def llm_enabled() -> bool:
    settings = get_settings()
    return bool(settings.openai_extraction_enabled and settings.openai_api_key)


def validate_llm_payload(data: dict, source_text: str) -> list[Fact]:
    try:
        parsed = LLMExtractionIn.model_validate(data)
    except ValidationError:
        logger.warning("LLM payload failed schema validation")
        return []

    facts: list[Fact] = []
    candidates = list(parsed.facts)
    for field in [
        "salary_min",
        "salary_max",
        "japanese_level",
        "jlpt_level",
        "graduate_year",
        "overseas_ok",
        "visa_sponsorship",
        "relocation",
    ]:
        value = getattr(parsed, field, None) if hasattr(parsed, field) else data.get(field)
        quote = parsed.quotes.get(field)
        if value in (None, "", []):
            continue
        if quote:
            candidates.append(LLMFactIn(field=field, value=value, quote=quote))

    for item in candidates:
        if item.value in (None, "", []):
            continue
        if not item.quote or item.quote not in source_text:
            continue
        facts.append(
            Fact(
                field=item.field,
                value=json.dumps(item.value) if isinstance(item.value, list) else str(item.value),
                quote=item.quote,
                confidence=0.75,
                raw_value=str(item.value),
                json_path=item.json_path,
                extraction_method="llm",
                claim_kind="direct",
                status="accepted",
            )
        )
    return facts


def extract_with_llm(text: str, source_url: str) -> tuple[list[Fact], dict | None]:
    settings = get_settings()
    if not llm_enabled():
        return [], None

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
                    "Return {\"facts\": [{\"field\": \"...\", \"value\": \"...\", \"quote\": \"...\"}]}\n\n"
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
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            data = json.loads(content)
    except Exception:
        logger.exception("LLM extraction failed")
        return [], None

    usage = body.get("usage") if isinstance(body, dict) else None
    recorded = None
    if isinstance(usage, dict) and {"prompt_tokens", "completion_tokens"} <= set(usage):
        recorded = {
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
        }
    return validate_llm_payload(data, text), recorded


def merge_llm_facts(extraction: Extraction, facts: list[Fact], text: str) -> None:
    existing = {(fact.field, fact.value) for fact in extraction.facts}
    known_fields = {fact.field: fact.value for fact in extraction.facts}
    for fact in facts:
        fact.source_url = extraction.source_url
        fact.observed_at = extraction.observed_at
        if fact.quote not in text:
            continue
        if fact.field in known_fields and known_fields[fact.field] != fact.value:
            fact.status = "conflicting"
            extraction.facts.append(fact)
            continue
        if (fact.field, fact.value) not in existing:
            extraction.facts.append(fact)
        if fact.field == "japanese_level" and not extraction.japanese_level:
            extraction.japanese_level = fact.value
        if fact.field == "jlpt_level" and not extraction.jlpt_level:
            extraction.jlpt_level = fact.value
        if fact.field == "remote_level" and not extraction.remote_level:
            extraction.remote_level = fact.value
        if fact.field == "graduate_year" and not extraction.graduate_year:
            extraction.graduate_year = fact.value
            extraction.graduation_cohort = fact.value
            extraction.is_new_grad = True
        if fact.field == "stack" and not extraction.stack:
            try:
                parsed = json.loads(fact.value)
                if isinstance(parsed, list):
                    extraction.stack = [str(item) for item in parsed]
            except json.JSONDecodeError:
                extraction.stack = [fact.value]

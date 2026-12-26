from datetime import date, datetime, timezone

from app.extract.eligibility import apply_eligibility, apply_structured_location_hints
from app.extract.htmlutil import find_job_posting, find_nuxt_job
from app.extract.rules import (
    EMPLOYMENT_MAP,
    JAPANESE_MAP,
    REMOTE_LEVEL_MAP,
    REMOTE_MAP,
    SENIORITY_MAP,
    Extraction,
    add_fact,
    detect_english,
    detect_employment_from_text,
    detect_experience,
    detect_graduate,
    detect_internship_dates,
    detect_japanese_level,
    detect_jlpt,
    detect_remote,
    detect_salary_period,
    detect_stack,
    parse_iso_date,
    parse_salary_from_text,
)
from app.extract.scope import scoped_visible_text, vacancy_description, visible_quote


def extract_from_html(html: str, url: str, source_slug: str) -> Extraction | None:
    posting = find_job_posting(html) or {}
    nuxt = find_nuxt_job(html) or {}
    title = nuxt.get("title") or posting.get("title")
    company = None
    if isinstance(nuxt.get("company"), dict):
        company = nuxt["company"].get("name")
    if not company and isinstance(posting.get("hiringOrganization"), dict):
        company = posting["hiringOrganization"].get("name")
    if not title:
        return None
    if not company:
        company = "Unknown"

    description = vacancy_description(html, posting, nuxt)
    visible = scoped_visible_text(html)
    rule_text = f"{description}\n{visible}".strip()
    extraction = Extraction(
        title=str(title),
        company=str(company),
        location=_location(nuxt, posting),
        description_text=description,
        source_url=url,
        observed_at=datetime.now(timezone.utc),
        labels={
            "source": source_slug,
            "remote_level": nuxt.get("remote_level"),
            "candidate_location": nuxt.get("candidate_location"),
            "sponsors_visas": nuxt.get("sponsors_visas"),
            "japanese_level_enum": nuxt.get("japanese_level_enum"),
            "english_level_enum": nuxt.get("english_level_enum"),
            "seniority_level": nuxt.get("seniority_level"),
            "employment_type": nuxt.get("employment_type") or posting.get("employmentType"),
        },
    )

    _extract_salary(extraction, nuxt, posting, description, rule_text)
    _extract_work_mode(extraction, nuxt, posting, rule_text)
    _extract_languages(extraction, nuxt, rule_text)
    _extract_employment(extraction, nuxt, posting, rule_text)
    _extract_graduate(extraction, rule_text)
    _extract_experience(extraction, nuxt, rule_text)
    _extract_dates(extraction, posting, rule_text)
    _extract_stack(extraction, nuxt, rule_text)
    apply_structured_location_hints(extraction, nuxt.get("candidate_location"), nuxt.get("remote_level"))
    _extract_visa_structured(extraction, nuxt)
    structured_visa = extraction.visa_coe_support
    apply_eligibility(extraction, rule_text)
    _merge_visa_signals(extraction, structured_visa)
    if extraction.work_location is None and extraction.location:
        extraction.work_location = extraction.location
    return extraction


def _extract_salary(extraction: Extraction, nuxt: dict, posting: dict, description: str, rule_text: str) -> None:
    salary_min = nuxt.get("salary_min")
    salary_max = nuxt.get("salary_max")
    method = None
    path = None
    raw = None
    if salary_min is not None or salary_max is not None:
        method = "structured_nuxt"
        path = "nuxt.salary_min/salary_max"
        raw = f"{salary_min}-{salary_max}"
        extraction.salary_currency = "JPY"
    elif isinstance(posting.get("baseSalary"), dict):
        value = posting["baseSalary"].get("value") or {}
        salary_min = value.get("minValue")
        salary_max = value.get("maxValue")
        extraction.salary_currency = posting["baseSalary"].get("currency")
        unit = value.get("unitText")
        if isinstance(unit, str):
            extraction.salary_period = {"YEAR": "year", "MONTH": "month", "HOUR": "hour"}.get(unit.upper())
        method = "structured_jsonld"
        path = "jsonld.baseSalary"
        raw = str(posting.get("baseSalary"))
    if salary_min is None and salary_max is None:
        parsed_min, parsed_max, quote, currency = parse_salary_from_text(description)
        salary_min, salary_max = parsed_min, parsed_max
        extraction.salary_currency = currency
        method = "description_rule"
        raw = quote
        path = None
    extraction.salary_min = int(salary_min) if salary_min else None
    extraction.salary_max = int(salary_max) if salary_max else None
    period, period_quote = detect_salary_period(description)
    if not period:
        period, period_quote = detect_salary_period(rule_text)
    if period and not extraction.salary_period:
        extraction.salary_period = period
        add_fact(extraction, "salary_period", period, period_quote, 0.8, raw_value=period_quote)
    if extraction.salary_min or extraction.salary_max:
        extraction.salary_raw = raw
        quote = visible_quote(description, raw) if raw and method == "description_rule" else visible_quote(description, "¥")
        add_fact(
            extraction,
            "salary",
            f"{extraction.salary_min}-{extraction.salary_max}",
            quote,
            0.95 if method != "description_rule" else 0.82,
            raw_value=raw,
            json_path=path,
            structured_value=raw,
            extraction_method=method or "description_rule",
        )
    if re_bonus := _search(description, r"賞与|ボーナス|including bonuses|salary bonus|annual bonus|bonus pay"):
        extraction.salary_bonus = "yes"
        add_fact(extraction, "salary_bonus", "yes", re_bonus, 0.75, raw_value=re_bonus)
    if overtime := _search(description, r"fixed overtime|みなし残業|固定残業"):
        extraction.salary_compensation = "fixed_overtime"
        add_fact(extraction, "salary_compensation", "fixed_overtime", overtime, 0.8, raw_value=overtime)
    elif extraction.salary_min:
        extraction.salary_compensation = "base"
        add_fact(
            extraction,
            "salary_compensation",
            "base",
            visible_quote(description, "¥") or visible_quote(rule_text, "/yr"),
            0.55,
            raw_value=extraction.salary_raw,
            json_path=path,
            structured_value=raw,
            extraction_method=method or "description_rule",
            claim_kind="inferred",
        )


def _extract_work_mode(extraction: Extraction, nuxt: dict, posting: dict, description: str) -> None:
    remote_enum = nuxt.get("remote_level")
    if remote_enum in REMOTE_MAP:
        extraction.work_mode = REMOTE_MAP[remote_enum]
        extraction.remote_level = REMOTE_LEVEL_MAP[extraction.work_mode]
        quote = _work_mode_quote(description, extraction.work_mode)
        add_fact(
            extraction,
            "work_mode",
            extraction.work_mode,
            quote,
            0.95,
            json_path="nuxt.remote_level",
            structured_value=str(remote_enum),
            extraction_method="structured_nuxt",
        )
        add_fact(
            extraction,
            "remote_level",
            extraction.remote_level,
            quote,
            0.9,
            json_path="nuxt.remote_level",
            structured_value=str(remote_enum),
            extraction_method="structured_nuxt",
            claim_kind="inferred",
        )
    else:
        mode, quote = detect_remote(description)
        if mode:
            attendance = mode
            mapped = "hybrid" if mode == "hybrid_required" else mode
            extraction.attendance = attendance
            extraction.work_mode = mapped
            extraction.remote_level = REMOTE_LEVEL_MAP.get(mapped)
            extraction.labels["attendance"] = attendance
            add_fact(extraction, "work_mode", mapped, quote, 0.85, raw_value=quote)
            add_fact(extraction, "attendance", attendance, quote, 0.88, raw_value=quote)
            if extraction.remote_level:
                add_fact(extraction, "remote_level", extraction.remote_level, quote, 0.85)
    if posting.get("jobLocationType") == "TELECOMMUTE" and not extraction.work_mode:
        extraction.work_mode = "remote"
        extraction.remote_level = "full"
        add_fact(
            extraction,
            "work_mode",
            "remote",
            None,
            0.8,
            json_path="jsonld.jobLocationType",
            structured_value="TELECOMMUTE",
            extraction_method="structured_jsonld",
        )
    if remote_enum == "remote_level_full_japan" or _search(description, r"anywhere in Japan"):
        extraction.work_location = "japan"


def _extract_languages(extraction: Extraction, nuxt: dict, description: str) -> None:
    jp_enum = nuxt.get("japanese_level_enum")
    if jp_enum in JAPANESE_MAP:
        extraction.japanese_level = JAPANESE_MAP[jp_enum]
        add_fact(
            extraction,
            "japanese_level",
            extraction.japanese_level,
            visible_quote(description, extraction.japanese_level),
            0.9,
            json_path="nuxt.japanese_level_enum",
            structured_value=str(jp_enum),
            extraction_method="structured_nuxt",
        )
    else:
        level, quote = detect_japanese_level(description)
        extraction.japanese_level = level
        if level and quote:
            add_fact(extraction, "japanese_level", level, quote, 0.82, raw_value=quote)

    jlpt, jlpt_quote = detect_jlpt(description)
    extraction.jlpt_level = jlpt
    if jlpt and jlpt_quote:
        add_fact(extraction, "jlpt_level", jlpt, jlpt_quote, 0.92, raw_value=jlpt_quote)

    english_enum = nuxt.get("english_level_enum")
    if isinstance(english_enum, str) and english_enum:
        mapped = {
            "english_level_not_required": "none",
            "english_level_business_level": "mandatory",
            "english_level_fluent": "mandatory",
            "english_level_conversational": "preferred",
        }.get(english_enum)
        # Structured English level is a requirement signal, not a JLPT inference.
        if mapped:
            extraction.english_requirement = mapped
            context_quote = detect_english(description)[1]
            if context_quote:
                add_fact(
                    extraction,
                    "english_requirement",
                    mapped,
                    context_quote,
                    0.78,
                    json_path="nuxt.english_level_enum",
                    structured_value=english_enum,
                    extraction_method="structured_nuxt",
                    claim_kind="inferred",
                )
    level, quote = detect_english(description)
    if level and quote:
        extraction.english_requirement = level
        add_fact(extraction, "english_requirement", level, quote, 0.88, raw_value=quote)


def _extract_graduate(extraction: Extraction, description: str) -> None:
    year, is_new_grad, quote, status = detect_graduate(
        description,
        title=extraction.title,
        employment_type=extraction.employment_type,
    )
    extraction.graduate_year = year
    extraction.graduation_cohort = year
    extraction.is_new_grad = is_new_grad
    if quote:
        add_fact(
            extraction,
            "graduation_cohort",
            year or "new_grad",
            quote,
            0.86,
            raw_value=quote,
            status=status,
        )


def _extract_experience(extraction: Extraction, nuxt: dict, description: str) -> None:
    seniority = nuxt.get("seniority_level")
    if seniority in SENIORITY_MAP:
        extraction.seniority = SENIORITY_MAP[seniority]
        add_fact(
            extraction,
            "seniority",
            extraction.seniority,
            None,
            0.88,
            json_path="nuxt.seniority_level",
            structured_value=str(seniority),
            extraction_method="structured_nuxt",
        )
    years, kind, years_quote, kind_quote = detect_experience(description)
    extraction.experience_min_years = years
    extraction.experience_kind = kind
    if years is not None and years_quote:
        add_fact(extraction, "experience_min_years", str(years), years_quote, 0.84, raw_value=years_quote)
    if kind and kind_quote:
        add_fact(extraction, "experience_kind", kind, kind_quote, 0.8, raw_value=kind_quote)


def _employment_quote(description: str, mapped: str, raw: str) -> str:
    needles = {
        "intern": ("Internship", "internship", "Intern", "intern", "インターンシップ", "インターン"),
        "full_time": ("full-time", "Full-time", "Full Time", "正社員"),
        "part_time": ("part-time", "Part-time", "アルバイト", "パート"),
        "contract": ("Contractor", "contract", "業務委託"),
        "temporary": ("Temporary", "temporary"),
    }.get(mapped, ())
    for needle in needles:
        quote = visible_quote(description, needle)
        if quote:
            return quote
    return raw


def _extract_employment(extraction: Extraction, nuxt: dict, posting: dict, description: str) -> None:
    raw = nuxt.get("employment_type") or posting.get("employmentType")
    if isinstance(raw, str) and raw in EMPLOYMENT_MAP:
        extraction.employment_type = EMPLOYMENT_MAP[raw]
        path = "nuxt.employment_type" if nuxt.get("employment_type") else "jsonld.employmentType"
        method = "structured_nuxt" if nuxt.get("employment_type") else "structured_jsonld"
        add_fact(
            extraction,
            "employment_type",
            extraction.employment_type,
            _employment_quote(description, extraction.employment_type, raw),
            0.93,
            json_path=path,
            structured_value=raw,
            extraction_method=method,
        )
    elif not extraction.employment_type:
        detected, quote = detect_employment_from_text(description)
        if detected and quote:
            extraction.employment_type = detected
            add_fact(extraction, "employment_type", detected, quote, 0.8, raw_value=quote)
    hours = _search(description, r"\d{1,2}:\d{2}\s*[~〜-]\s*\d{1,2}:\d{2}|フレックス|flex(?:ible)? hours|working hours")
    if hours:
        extraction.working_hours = hours
        add_fact(extraction, "working_hours", hours, hours, 0.8, raw_value=hours)


def _extract_dates(extraction: Extraction, posting: dict, description: str) -> None:
    deadline = parse_iso_date(posting.get("validThrough") if isinstance(posting.get("validThrough"), str) else None)
    if deadline:
        extraction.deadline = deadline
        extraction.deadline_status = "expired" if deadline < date.today() else "open"
        add_fact(
            extraction,
            "deadline",
            deadline.isoformat(),
            None,
            0.95,
            json_path="jsonld.validThrough",
            structured_value=str(posting.get("validThrough")),
            extraction_method="structured_jsonld",
        )
        add_fact(extraction, "deadline_status", extraction.deadline_status, deadline.isoformat(), 0.9, claim_kind="inferred")
    start = parse_iso_date(posting.get("jobStartDate") if isinstance(posting.get("jobStartDate"), str) else None)
    if start:
        extraction.start_date = start
        add_fact(
            extraction,
            "start_date",
            start.isoformat(),
            None,
            0.85,
            json_path="jsonld.jobStartDate",
            structured_value=str(posting.get("jobStartDate")),
            extraction_method="structured_jsonld",
        )
    intern_start, intern_deadline, start_quote, deadline_quote = detect_internship_dates(description)
    if intern_start and not extraction.start_date:
        extraction.start_date = intern_start
        add_fact(extraction, "start_date", intern_start.isoformat(), start_quote, 0.84, raw_value=start_quote)
    if intern_deadline and not extraction.deadline:
        extraction.deadline = intern_deadline
        extraction.deadline_status = "expired" if intern_deadline < date.today() else "open"
        add_fact(extraction, "deadline", intern_deadline.isoformat(), deadline_quote, 0.84, raw_value=deadline_quote)
        add_fact(extraction, "deadline_status", extraction.deadline_status, intern_deadline.isoformat(), 0.8, claim_kind="inferred")


def _extract_stack(extraction: Extraction, nuxt: dict, description: str) -> None:
    skills = []
    for skill in nuxt.get("skills") or []:
        if isinstance(skill, dict) and skill.get("name"):
            skills.append(skill["name"])
    extraction.stack = detect_stack(f"{extraction.title}\n{description}", skills)
    if extraction.stack:
        quoted = [term for term in extraction.stack if visible_quote(description, term) or visible_quote(extraction.title, term)]
        quote = ", ".join(quoted[:8]) if quoted else None
        add_fact(
            extraction,
            "stack",
            ", ".join(extraction.stack),
            quote,
            0.8,
            raw_value=", ".join(extraction.stack),
            json_path="nuxt.skills" if skills else None,
            structured_value=", ".join(skills) if skills else None,
            extraction_method="structured_nuxt" if skills else "description_rule",
        )


def _extract_visa_structured(extraction: Extraction, nuxt: dict) -> None:
    visa = nuxt.get("sponsors_visas")
    if visa == "sponsors_visas_yes":
        extraction.visa_coe_support = "yes"
        add_fact(
            extraction,
            "visa_coe_support",
            "yes",
            None,
            0.9,
            json_path="nuxt.sponsors_visas",
            structured_value=visa,
            extraction_method="structured_nuxt",
        )
    elif visa == "sponsors_visas_no":
        extraction.visa_coe_support = "no"
        add_fact(
            extraction,
            "visa_coe_support",
            "no",
            None,
            0.9,
            json_path="nuxt.sponsors_visas",
            structured_value=visa,
            extraction_method="structured_nuxt",
        )


def _location(nuxt: dict, posting: dict) -> str | None:
    if nuxt.get("location"):
        return str(nuxt["location"])
    location = posting.get("jobLocation")
    if isinstance(location, dict):
        address = location.get("address") or {}
        if isinstance(address, dict):
            return address.get("addressLocality") or address.get("addressRegion")
    return None


def _merge_visa_signals(extraction: Extraction, structured_visa: str) -> None:
    text_visa = extraction.visa_coe_support
    decisive = {"yes", "no"}
    if structured_visa in decisive and text_visa in decisive and structured_visa != text_visa:
        extraction.visa_coe_support = "conflicting"
        add_fact(
            extraction,
            "visa_coe_support",
            "conflicting",
            f"structured:{structured_visa} | text:{text_visa}",
            0.9,
            status="conflicting",
        )
        return
    if text_visa in {None, "", "unknown"} and structured_visa in decisive:
        extraction.visa_coe_support = structured_visa
        return
    if structured_visa in decisive and text_visa == structured_visa:
        extraction.visa_coe_support = structured_visa


def _work_mode_quote(text: str, mode: str | None) -> str | None:
    needles = {
        "hybrid": ["Partial Remote", "Partially remote", "ハイブリッド"],
        "remote": ["Fully Remote", "Full Remote", "Fully remote", "フルリモート"],
        "onsite": ["office-based", "No remote", "出社"],
    }.get(mode or "", [])
    for needle in needles:
        quote = visible_quote(text, needle)
        if quote:
            return quote
    return None


def _search(text: str, pattern: str) -> str | None:
    import re

    match = re.search(pattern, text, re.I)
    return match.group(0) if match else None

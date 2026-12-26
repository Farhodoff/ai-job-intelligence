import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

STACK_TERMS = [
    "Python", "Go", "Golang", "Java", "Kotlin", "Scala", "Ruby", "PHP",
    "JavaScript", "TypeScript", "React", "Vue", "Next.js", "Node.js",
    "Django", "FastAPI", "Spring", "AWS", "GCP", "Azure", "Kubernetes",
    "Docker", "PostgreSQL", "MySQL", "Redis", "Kafka", "LLM", "PyTorch",
    "TensorFlow", "C++", "C#", "Swift", "Rust", "ROS2", "Terraform",
]

JAPANESE_MAP = {
    "japanese_level_not_required": "none",
    "japanese_level_basic": "basic",
    "japanese_level_conversational": "conversational",
    "japanese_level_business_level": "business",
    "japanese_level_fluent": "fluent",
    "japanese_level_native": "native",
}

REMOTE_MAP = {
    "remote_level_none": "onsite",
    "remote_level_partial": "hybrid",
    "remote_level_full": "remote",
    "remote_level_full_japan": "remote",
}

REMOTE_LEVEL_MAP = {
    "onsite": "none",
    "hybrid": "partial",
    "remote": "full",
}

SENIORITY_MAP = {
    "seniority_level_junior": "junior",
    "seniority_level_middle": "mid",
    "seniority_level_mid": "mid",
    "seniority_level_senior": "senior",
    "seniority_level_lead": "lead",
}

EMPLOYMENT_MAP = {
    "FULL_TIME": "full_time",
    "PART_TIME": "part_time",
    "CONTRACTOR": "contract",
    "TEMPORARY": "temporary",
    "INTERN": "intern",
    "employment_type_full_time": "full_time",
    "employment_type_part_time": "part_time",
    "employment_type_contract": "contract",
    "employment_type_freelance": "contract",
}


@dataclass
class Fact:
    field: str
    value: str
    quote: str
    confidence: float = 0.8
    raw_value: str | None = None
    json_path: str | None = None
    structured_value: str | None = None
    extraction_method: str = "description_rule"
    claim_kind: str = "direct"
    status: str = "accepted"
    observed_at: datetime | None = None
    source_url: str | None = None


@dataclass
class Extraction:
    title: str
    company: str
    location: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_compensation: str | None = None
    salary_bonus: str | None = None
    salary_raw: str | None = None
    remote_level: str | None = None
    work_mode: str | None = None
    work_location: str | None = None
    overseas_ok: str = "unknown"
    overseas_conflict: bool = False
    overseas_application: str = "unknown"
    overseas_employment: str = "unknown"
    uzbekistan_eligibility: str = "unknown"
    relocation: str = "unknown"
    visa_coe_support: str = "unknown"
    payment_contract_eligibility: str = "unknown"
    japanese_level: str | None = None
    jlpt_level: str | None = None
    english_requirement: str | None = None
    graduate_year: str | None = None
    graduation_cohort: str | None = None
    is_new_grad: bool = False
    experience_min_years: float | None = None
    seniority: str | None = None
    experience_kind: str | None = None
    employment_type: str | None = None
    working_hours: str | None = None
    attendance: str | None = None
    start_date: date | None = None
    deadline: date | None = None
    deadline_status: str | None = None
    stack: list[str] = field(default_factory=list)
    description_text: str = ""
    labels: dict = field(default_factory=dict)
    facts: list[Fact] = field(default_factory=list)
    source_url: str = ""
    observed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def add_fact(
    extraction: Extraction,
    field_name: str,
    value: str,
    quote: str | None,
    confidence: float,
    *,
    raw_value: str | None = None,
    json_path: str | None = None,
    structured_value: str | None = None,
    extraction_method: str = "description_rule",
    claim_kind: str = "direct",
    status: str = "accepted",
) -> None:
    if value in (None, ""):
        return
    evidence = quote or (f"{json_path}={structured_value}" if json_path and structured_value is not None else None)
    if not evidence:
        return
    extraction.facts.append(
        Fact(
            field=field_name,
            value=str(value),
            quote=evidence[:500],
            confidence=confidence,
            raw_value=raw_value or str(value),
            json_path=json_path,
            structured_value=None if structured_value is None else str(structured_value),
            extraction_method=extraction_method,
            claim_kind=claim_kind,
            status=status,
            observed_at=extraction.observed_at,
            source_url=extraction.source_url,
        )
    )


def parse_salary_from_text(text: str) -> tuple[int | None, int | None, str | None, str | None]:
    match = re.search(
        r"¥\s*([0-9]+(?:\.[0-9]+)?)\s*M\s*[~〜-]\s*¥?\s*([0-9]+(?:\.[0-9]+)?)\s*M",
        text,
        re.I,
    )
    if match:
        return int(float(match.group(1)) * 1_000_000), int(float(match.group(2)) * 1_000_000), match.group(0), "JPY"
    match = re.search(r"¥\s*([0-9]+(?:\.[0-9]+)?)\s*M\s*or more", text, re.I)
    if match:
        return int(float(match.group(1)) * 1_000_000), None, match.group(0), "JPY"
    match = re.search(r"([0-9]{3,4})\s*万円?\s*[〜~-]\s*([0-9]{3,4})\s*万円?", text)
    if match:
        return int(match.group(1)) * 10_000, int(match.group(2)) * 10_000, match.group(0), "JPY"
    match = re.search(r"([0-9]{3,4})\s*万円", text)
    if match:
        amount = int(match.group(1)) * 10_000
        return amount, amount, match.group(0), "JPY"
    match = re.search(r"時給\s*([0-9,]+)\s*円?\s*[〜~-]\s*([0-9,]+)\s*円?", text)
    if match:
        low = int(match.group(1).replace(",", ""))
        high = int(match.group(2).replace(",", ""))
        return low, high, match.group(0), "JPY"
    match = re.search(r"時給\s*([0-9,]+)\s*円", text)
    if match:
        amount = int(match.group(1).replace(",", ""))
        return amount, amount, match.group(0), "JPY"
    return None, None, None, None


def detect_salary_period(text: str) -> tuple[str | None, str | None]:
    checks = [
        (r"/\s*yr|per year|annual|年収|年俸", "year"),
        (r"/\s*mo|per month|monthly|月給|月収", "month"),
        (r"/\s*hr|per hour|hourly|時給", "hour"),
    ]
    for pattern, period in checks:
        match = re.search(pattern, text, re.I)
        if match:
            return period, match.group(0)
    return None, None


def detect_jlpt(text: str) -> tuple[str | None, str | None]:
    match = re.search(r"\bN([1-5])\b|JLPT\s*N([1-5])|日本語能力試験\s*N([1-5])", text, re.I)
    if not match:
        return None, None
    after = text[match.end() : match.end() + 36]
    before = text[max(0, match.start() - 24) : match.start()]
    preferred = re.search(r"not required|必須ではない|尚可|a plus|\bplus\b|preferred|歓迎|あれば", after, re.I)
    required = re.search(r"(?<!not )required|(?<!非)必須(?!ではない)", after, re.I)
    if preferred and (required is None or preferred.start() < required.start()):
        return None, None
    if re.search(r"preferred|尚可", before, re.I):
        return None, None
    level = next(group for group in match.groups() if group)
    return f"n{level}", match.group(0)


def detect_japanese_level(text: str) -> tuple[str | None, str | None]:
    patterns = [
        (r"native[- ]level japanese|ネイティブ", "native"),
        (r"business[- ]level japanese|ビジネスレベル|ビジネス日本語", "business"),
        (r"conversational[- ]level japanese|日常会話", "conversational"),
        (r"no japanese required|japanese not required|日本語不問|日本語不要", "none"),
    ]
    for pattern, level in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return level, match.group(0)
    return None, None


def detect_english(text: str) -> tuple[str | None, str | None]:
    either = re.search(
        r"english(?:\s*/\s*|\s+or\s+)japanese|japanese(?:\s*/\s*|\s+or\s+)english|"
        r"professional working proficiency in english or japanese|"
        r"英語または日本語|英語もしくは日本語",
        text,
        re.I,
    )
    if either:
        return None, either.group(0)
    preferred = re.search(
        r"english preferred|preferred.{0,40}english|英語尚可|英語があれば|英語歓迎",
        text,
        re.I,
    )
    pref_block = re.search(
        r"PREFERRED QUALIFICATIONS.{0,900}english|歓迎[^\n]{0,200}英語",
        text,
        re.I | re.S,
    )
    mandatory = re.search(
        r"strong english\s*\(\s*required\s*\)|english\s*\(\s*required\s*\)|"
        r"english (is )?mandatory|must.{0,40}english|business english required|"
        r"REQUIRED QUALIFICATIONS.{0,400}english|"
        r"必須条件.{0,200}英語|"
        r"英語必須|英語が必須|ビジネスレベルの英語力|英語でのビジネス上の実務レベル",
        text,
        re.I | re.S,
    )
    if preferred and (mandatory is None or preferred.start() < mandatory.start()):
        return "preferred", preferred.group(0)
    if pref_block and mandatory is None:
        quote = re.search(r".{0,80}english.{0,80}", pref_block.group(0), re.I)
        return "preferred", (quote.group(0) if quote else pref_block.group(0))[:180]
    if mandatory:
        return "mandatory", mandatory.group(0)[:180]
    none = re.search(r"no english required|english not required|英語不問", text, re.I)
    if none:
        return "none", none.group(0)
    return None, None


def detect_employment_from_text(text: str) -> tuple[str | None, str | None]:
    checks = [
        (r"インターンシップ|インターン|\bintern(?:ship)?\b", "intern"),
        (r"アルバイト|パートタイム|part[- ]time", "part_time"),
        (r"業務委託|フリーランス|\bcontractor\b", "contract"),
        (r"正社員|full[- ]time", "full_time"),
    ]
    for pattern, value in checks:
        match = re.search(pattern, text, re.I)
        if match:
            return value, match.group(0)
    return None, None


def detect_graduate(text: str, *, title: str | None = None, employment_type: str | None = None) -> tuple[str | None, bool, str | None, str]:
    blob = f"{title or ''} {text}"
    internish = (employment_type or "").lower() in {"intern", "internship"} or bool(
        re.search(r"intern(?:ship)?|インターン", blob, re.I)
    )
    years = re.findall(r"(2[0-9])\s*卒", text)
    unique = sorted(set(years))
    if internish and re.search(r"FY\s*27|FY27", blob, re.I) and not unique:
        return None, False, None, "unknown"
    if len(unique) > 1:
        return None, True, " / ".join(f"{year}卒" for year in unique), "conflicting"
    if unique:
        return f"20{unique[0]}", True, f"{unique[0]}卒", "accepted"
    if internish:
        return None, False, None, "unknown"
    match = re.search(r"新卒|new graduate|fresh graduate", text, re.I)
    if match:
        return None, True, match.group(0), "accepted"
    return None, False, None, "unknown"


def detect_experience(text: str) -> tuple[float | None, str | None, str | None, str | None]:
    years = None
    quote = None
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years|yrs)(?:\s+of)?\s+(?:professional\s+)?(?:experience|shipping|working|developing)"
        r"|(\d+(?:\.\d+)?)\s*\+?\s*年以上(?:の)?(?:実務)?経験"
        r"|実務経験\s*(\d+(?:\.\d+)?)\s*年",
        text,
        re.I,
    )
    if match:
        years = float(next(group for group in match.groups() if group))
        quote = match.group(0)
    kind = None
    kind_quote = None
    if re.search(r"professional experience|実務経験|業務経験", text, re.I):
        kind = "professional_required"
        kind_quote = re.search(r"professional experience|実務経験|業務経験", text, re.I).group(0)
    elif re.search(r"personal projects?( accepted| ok| welcome)?|個人開発可", text, re.I):
        kind = "personal_projects_accepted"
        kind_quote = re.search(r"personal projects?( accepted| ok| welcome)?|個人開発可", text, re.I).group(0)
    return years, kind, quote, kind_quote


def detect_stack(text: str, extra: list[str] | None = None) -> list[str]:
    found: list[str] = []
    for term in extra or []:
        if term and term not in found and term.lower() not in {"engineering", "job_type", "other", "eng - other"}:
            found.append(term)
    for term in STACK_TERMS:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, re.I):
            if term not in found:
                found.append(term)
    return found


def detect_remote(text: str) -> tuple[str | None, str | None]:
    checks = [
        (
            r"remote is not eligible|remote (?:is )?not (?:allowed|eligible)|"
            r"during the internship,\s*remote is not eligible|"
            r"原則オンサイト|on-site internship|onsite internship|"
            r"must be available for a .{0,60}on-?site|"
            r"出社必須|no remote|office-based|リモート不可",
            "onsite",
        ),
        (
            r"requiring your presence onsite|onsite \d+ days per week|週\d日出社",
            "hybrid_required",
        ),
        (r"full remote|fully remote|フルリモート|完全リモート|原則リモート|原則テレワーク", "remote"),
        (r"partial(?:ly)? remote|一部リモート|ハイブリッド|\bhybrid\b", "hybrid"),
    ]
    for pattern, mode in checks:
        match = re.search(pattern, text, re.I)
        if match:
            return mode, match.group(0)
    return None, None


def detect_internship_dates(text: str) -> tuple[date | None, date | None, str | None, str | None]:
    start = None
    start_quote = None
    deadline = None
    deadline_quote = None
    start_match = re.search(
        r"(?:Start date|開始日)\s*[:：]\s*([A-Za-z]+ \d{1,2}, \d{4}|\d{4}年\d{1,2}月\d{1,2}日)",
        text,
        re.I,
    )
    if start_match:
        start = _parse_human_date(start_match.group(1))
        start_quote = start_match.group(0)
    due_match = re.search(
        r"(?:Tokyo-based Japanese students|東京在住の日本人学生)\s*[:：]\s*([A-Za-z]+ \d{1,2}, \d{4}|\d{4}年\d{1,2}月\d{1,2}日)",
        text,
        re.I,
    )
    if due_match:
        deadline = _parse_human_date(due_match.group(1))
        deadline_quote = due_match.group(0)
    if deadline is None:
        generic = re.search(
            r"(?:FINAL APPLICATION DUE DATES|応募締切)[^\n]{0,80}(\d{4}年\d{1,2}月\d{1,2}日|[A-Za-z]+ \d{1,2}, \d{4})",
            text,
            re.I,
        )
        if generic:
            deadline = _parse_human_date(generic.group(1))
            deadline_quote = generic.group(0)
    return start, deadline, start_quote, deadline_quote


def _parse_human_date(value: str) -> date | None:
    text = (value or "").strip()
    ja = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日", text)
    if ja:
        return date(int(ja.group(1)), int(ja.group(2)), int(ja.group(3)))
    months = {
        "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
        "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    }
    en = re.fullmatch(r"([A-Za-z]+)\s+(\d{1,2}),\s+(\d{4})", text)
    if en:
        month = months.get(en.group(1).lower())
        if month:
            return date(int(en.group(3)), month, int(en.group(2)))
    return parse_iso_date(text)


def parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None

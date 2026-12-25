import re
from dataclasses import dataclass, field

from app.extract.htmlutil import first_quote

STACK_TERMS = [
    "Python",
    "Go",
    "Golang",
    "Java",
    "Kotlin",
    "Scala",
    "Ruby",
    "PHP",
    "JavaScript",
    "TypeScript",
    "React",
    "Vue",
    "Next.js",
    "Node.js",
    "Django",
    "FastAPI",
    "Spring",
    "AWS",
    "GCP",
    "Azure",
    "Kubernetes",
    "Docker",
    "PostgreSQL",
    "MySQL",
    "Redis",
    "Kafka",
    "LLM",
    "PyTorch",
    "TensorFlow",
    "C++",
    "C#",
    "Swift",
    "Rust",
    "ROS2",
    "Terraform",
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
    "remote_level_none": "none",
    "remote_level_partial": "partial",
    "remote_level_full": "full",
    "remote_level_full_japan": "full",
}


@dataclass
class Fact:
    field: str
    value: str
    quote: str
    confidence: float = 0.8


@dataclass
class Extraction:
    title: str
    company: str
    location: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    remote_level: str | None = None
    overseas_ok: str = "unknown"
    overseas_conflict: bool = False
    japanese_level: str | None = None
    graduate_year: str | None = None
    is_new_grad: bool = False
    stack: list[str] = field(default_factory=list)
    description_text: str = ""
    labels: dict = field(default_factory=dict)
    facts: list[Fact] = field(default_factory=list)


def add_fact(extraction: Extraction, field_name: str, value: str, quote: str | None, confidence: float) -> None:
    if not value or not quote:
        return
    extraction.facts.append(Fact(field=field_name, value=value, quote=quote[:500], confidence=confidence))


def parse_salary_from_text(text: str) -> tuple[int | None, int | None, str | None]:
    match = re.search(
        r"¥\s*([0-9]+(?:\.[0-9]+)?)\s*M\s*[~〜-]\s*¥?\s*([0-9]+(?:\.[0-9]+)?)\s*M",
        text,
        re.I,
    )
    if match:
        return int(float(match.group(1)) * 1_000_000), int(float(match.group(2)) * 1_000_000), match.group(0)
    match = re.search(r"¥\s*([0-9]+(?:\.[0-9]+)?)\s*M\s*or more", text, re.I)
    if match:
        return int(float(match.group(1)) * 1_000_000), None, match.group(0)
    match = re.search(r"([0-9]{3,4})\s*万\s*[〜~-]\s*([0-9]{3,4})\s*万", text)
    if match:
        return int(match.group(1)) * 10_000, int(match.group(2)) * 10_000, match.group(0)
    return None, None, None


def detect_japanese_level(text: str) -> tuple[str | None, str | None]:
    patterns = [
        (r"\bN1\b|JLPT\s*N1|日本語能力試験\s*N1", "n1"),
        (r"\bN2\b|JLPT\s*N2|日本語能力試験\s*N2", "n2"),
        (r"\bN3\b|JLPT\s*N3", "n3"),
        (r"native[- ]level japanese|ネイティブ", "native"),
        (r"business[- ]level japanese|ビジネスレベル", "business"),
        (r"conversational[- ]level japanese|日常会話", "conversational"),
        (r"no japanese required|japanese not required|日本語不問|日本語不要", "none"),
    ]
    for pattern, level in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return level, match.group(0)
    return None, None


def detect_graduate(text: str) -> tuple[str | None, bool, str | None]:
    match = re.search(r"(2[0-9])\s*卒|新卒|new graduate|fresh graduate", text, re.I)
    if not match:
        return None, False, None
    year = None
    year_match = re.search(r"(2[0-9])\s*卒", text)
    if year_match:
        year = f"20{year_match.group(1)}"
    return year, True, match.group(0)


def detect_stack(text: str, extra: list[str] | None = None) -> list[str]:
    found: list[str] = []
    for term in extra or []:
        if term and term not in found and term.lower() not in {"engineering", "job_type"}:
            found.append(term)
    for term in STACK_TERMS:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, re.I):
            if term not in found:
                found.append(term)
    return found


def detect_remote(text: str) -> tuple[str | None, str | None]:
    checks = [
        (r"full remote|fully remote|フルリモート|完全リモート", "full"),
        (r"partial(?:ly)? remote|一部リモート|ハイブリッド|hybrid", "partial"),
        (r"no remote|office-based|出社必須|リモート不可", "none"),
    ]
    for pattern, level in checks:
        match = re.search(pattern, text, re.I)
        if match:
            return level, match.group(0)
    return None, None


def detect_overseas_from_text(text: str) -> tuple[str, str | None]:
    deny = re.search(
        r"must already live in Japan|already live in Japan|residents only|Japan residents only|"
        r"candidate_location_japan_only|anywhere in Japan|国内在住|日本在住|海外不可",
        text,
        re.I,
    )
    allow = re.search(
        r"apply from anywhere|apply from abroad|work from overseas|海外勤務可能|海外在住可|"
        r"candidates abroad|candidate_location_anywhere",
        text,
        re.I,
    )
    if deny and not allow:
        return "no", deny.group(0)
    if allow and not deny:
        return "yes", allow.group(0)
    if deny and allow:
        return "conflict", f"{allow.group(0)} | {deny.group(0)}"
    return "unknown", None


def apply_conflict_rules(extraction: Extraction, page_text: str) -> None:
    label_blob = " ".join(
        str(value) for value in extraction.labels.values() if value is not None
    )
    combined = f"{label_blob}\n{page_text}"
    overseas_from_text, quote = detect_overseas_from_text(combined)
    remote_full = extraction.remote_level == "full"
    labeled_overseas = bool(
        re.search(r"apply from anywhere|apply from abroad|candidate_location_anywhere", combined, re.I)
    )
    requires_japan = bool(
        re.search(
            r"must already live in Japan|already live in Japan|residents only|"
            r"japan_only|anywhere in Japan|日本在住|国内在住",
            combined,
            re.I,
        )
    )

    if overseas_from_text == "yes":
        extraction.overseas_ok = "yes"
    elif overseas_from_text == "no":
        extraction.overseas_ok = "no"
    elif overseas_from_text == "conflict":
        extraction.overseas_ok = "no"
        extraction.overseas_conflict = True

    if (remote_full or labeled_overseas) and requires_japan:
        extraction.overseas_conflict = True
        extraction.overseas_ok = "no"
        conflict_quote = quote or first_quote(
            combined,
            ["Fully remote", "Apply from Anywhere", "must already live in Japan", "anywhere in Japan"],
        )
        add_fact(
            extraction,
            "overseas_conflict",
            "true",
            conflict_quote or combined[:180],
            0.9,
        )

    if extraction.overseas_ok != "unknown":
        add_fact(
            extraction,
            "overseas_ok",
            extraction.overseas_ok,
            quote or first_quote(combined, ["Apply from", "Residents", "Japan", "海外"]) or combined[:160],
            0.85,
        )

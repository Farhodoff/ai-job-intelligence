import re

from sqlalchemy.orm import Session

from app.db.models import Job

ROLE_ALIASES = (
    ("ソフトウェアエンジニア", "software engineer"),
    ("マシーンラーニングプラットフォームエンジニア", "machine learning platform engineer"),
    ("機械学習エンジニア", "machine learning engineer"),
    ("データエンジニア", "data engineer"),
    ("リサーチサイエンティスト", "research scientist"),
    ("リサーチエンジニア", "research engineer"),
    ("組込みソフトウェアエンジニア", "embedded software engineer"),
    ("ジュニア", "junior"),
    ("インターンシップ", "internship"),
    ("インターン", "intern"),
)

STRIP_MARKERS = re.compile(
    r"\bfy\s*27\b|\bintern(?:ship)?\b|インターンシップ|インターン",
    re.I,
)


def normalize_title(title: str) -> str:
    value = title.lower()
    value = re.sub(r"[^a-z0-9\u3040-\u30ff\u4e00-\u9fff]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_company(company: str) -> str:
    value = company.lower()
    value = re.sub(r"\b(inc|kk|k\.k\.|ltd|co|corp|corporation|株式会社)\b", " ", value)
    value = re.sub(r"[^a-z0-9\u3040-\u30ff\u4e00-\u9fff]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def location_bucket(location: str | None) -> str:
    blob = (location or "").lower()
    if any(marker in blob for marker in ("tokyo", "東京", "日本橋")):
        return "tokyo"
    if any(marker in blob for marker in ("japan", "日本", "osaka", "大阪")):
        return "japan"
    return re.sub(r"\s+", " ", blob).strip()


def intern_flag(job: Job) -> bool:
    blob = f"{job.title or ''} {job.employment_type or ''}".lower()
    return "intern" in blob or "インターン" in blob


def role_tokens(title: str) -> set[str]:
    mapped = title or ""
    for source, dest in ROLE_ALIASES:
        mapped = mapped.replace(source, f" {dest} ")
    mapped = STRIP_MARKERS.sub(" ", mapped.lower())
    tokens = set(re.findall(r"[a-z][a-z0-9+#]{1,}", mapped))
    tokens -= {"the", "and", "for", "with"}
    return tokens


def bilingual_role_key(job: Job) -> tuple | None:
    tokens = role_tokens(job.title or "")
    if len(tokens) < 3:
        return None
    return (
        job.source_id,
        normalize_company(job.company or ""),
        intern_flag(job),
        location_bucket(job.location),
        tuple(sorted(tokens)),
    )


def mark_duplicates(db: Session) -> int:
    jobs = db.query(Job).filter(Job.status.in_(["active", "open", "suspected_closed"])).order_by(Job.id.asc()).all()
    marked = 0
    seen: dict[tuple[str, str, str], Job] = {}
    for job in jobs:
        job.duplicate_of_id = None
        key = (normalize_company(job.company), normalize_title(job.title), (job.location or "").strip().lower())
        if key in seen:
            job.duplicate_of_id = seen[key].id
            job.labels = {**(job.labels or {}), "duplicate_reason": "exact_title"}
            marked += 1
        else:
            seen[key] = job

    groups: dict[tuple, Job] = {}
    for job in jobs:
        if job.duplicate_of_id is not None:
            continue
        key = bilingual_role_key(job)
        if key is None:
            continue
        tokens = set(key[-1])
        matched = None
        for existing_key, canonical in groups.items():
            if existing_key[:-1] != key[:-1]:
                continue
            other = set(existing_key[-1])
            if not tokens or not other:
                continue
            overlap = len(tokens & other) / len(tokens | other)
            if overlap >= 0.8 and len(tokens & other) >= 3:
                matched = canonical
                break
        if matched is not None:
            job.duplicate_of_id = matched.id
            job.labels = {**(job.labels or {}), "duplicate_reason": "bilingual_role", "role_key": " ".join(key[-1])}
            marked += 1
        else:
            groups[key] = job
            job.labels = {**(job.labels or {}), "role_key": " ".join(key[-1])}
    return marked


def title_overlap(left: str, right: str) -> float:
    left_tokens = set(normalize_title(left).split())
    right_tokens = set(normalize_title(right).split())
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)

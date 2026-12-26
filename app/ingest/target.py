import re

JAPAN_MARKERS = (
    "japan",
    "tokyo",
    "osaka",
    "kyoto",
    "nagoya",
    "yokohama",
    "日本",
    "東京",
    "大阪",
    "京都",
    "名古屋",
    "横浜",
    "中央区",
)

JUNIOR_MARKERS = (
    "intern",
    "internship",
    "インターン",
    "junior",
    "ジュニア",
    "new grad",
    "newgrad",
    "graduate",
    "新卒",
    "第二新卒",
    "第2新卒",
    "27卒",
    "28卒",
    "entry",
    "associate",
    "アソシエイト",
    "業務委託",
    "part-time",
    "part time",
    "アルバイト",
    "未経験",
)

TECH_MARKERS = (
    "software",
    "engineer",
    "エンジニア",
    "developer",
    "backend",
    "frontend",
    "python",
    "machine learning",
    "ml",
    "ai",
    "data",
    "データ",
    "cloud",
    "qa",
    "sre",
    "platform",
    "robot",
    "ロボット",
    "embedded",
    "組込",
    "組み込み",
    "research",
    "リサーチ",
    "機械学習",
)

SKIP_MARKERS = (
    "mechanical",
    "機構設計",
    "electrical system",
    "電気システム",
    "sales",
    "account executive",
    "marketing",
    "recruit",
    "client service",
    "director",
    "senior manager",
    "consultant",
    "コンサルタント",
    "倉庫内",
    "軽作業",
)


def is_japan_location(location: str | None, country: str | None = None) -> bool:
    blob = f"{location or ''} {country or ''}".lower()
    return any(marker in blob for marker in JAPAN_MARKERS)


def is_target_vacancy(title: str, location: str | None, extra: str = "", country: str | None = None) -> bool:
    blob = f"{title} {location or ''} {extra}".lower()
    if not is_japan_location(location, country) and not any(marker in blob for marker in ("japan", "日本", "東京")):
        return False
    if any(marker in blob for marker in SKIP_MARKERS):
        return False
    junior = any(marker in blob for marker in JUNIOR_MARKERS)
    tech = any(marker in blob for marker in TECH_MARKERS)
    return junior and tech


def looks_japanese(text: str) -> bool:
    return bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", text or ""))

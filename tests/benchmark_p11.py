import json
from collections import defaultdict
from pathlib import Path

from app.extract.pipeline import parse_source_job

ROOT = Path(__file__).parent
FIXTURES = ROOT / "fixtures" / "p11"
LABELS = json.loads((FIXTURES / "labels.json").read_text(encoding="utf-8"))
FIELDS = [
    "salary_min",
    "graduation_cohort",
    "jlpt_level",
    "japanese_level",
    "english_requirement",
    "experience_min_years",
    "experience_kind",
    "deadline_status",
    "employment_type",
    "work_mode",
    "overseas_application",
    "overseas_employment",
    "relocation",
    "uzbekistan_eligibility",
    "payment_contract_eligibility",
]


def _norm(value):
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        return float(value)
    return value


def run_benchmark() -> dict:
    stats = {field: {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "support": 0, "unknown_labels": 0} for field in FIELDS}
    failures = []
    for label in LABELS:
        html = (FIXTURES / label["file"]).read_text(encoding="utf-8")
        extraction = parse_source_job("tokyo_dev", html, f"https://example.com/{label['file']}")
        predicted = extraction.__dict__ if extraction else {}
        for field, expected in label.items():
            if field == "file" or field not in stats:
                continue
            actual = _norm(predicted.get(field))
            expected_n = _norm(expected)
            stats[field]["support"] += 1
            if expected_n is None:
                stats[field]["unknown_labels"] += 1
            if actual == expected_n:
                if expected_n is None:
                    stats[field]["tn"] += 1
                else:
                    stats[field]["tp"] += 1
            else:
                failures.append(
                    {
                        "file": label["file"],
                        "field": field,
                        "expected": expected_n,
                        "actual": actual,
                    }
                )
                if actual is not None:
                    stats[field]["fp"] += 1
                if expected_n is not None:
                    stats[field]["fn"] += 1
    report = {
        "fields": {},
        "failures": failures,
        "fixtures": len(LABELS),
        "counting": {
            "support": "Labeled fixture-field pairs, including expected null/unknown.",
            "tp": "Expected non-null value matched.",
            "tn": "Expected null/unknown matched; excluded from precision/recall.",
            "precision_recall": "Computed only from tp/fp/fn. Fixture scores are not production accuracy.",
        },
    }
    for field, row in stats.items():
        precision = row["tp"] / (row["tp"] + row["fp"]) if (row["tp"] + row["fp"]) else None
        recall = row["tp"] / (row["tp"] + row["fn"]) if (row["tp"] + row["fn"]) else None
        report["fields"][field] = {
            **row,
            "precision": precision,
            "recall": recall,
        }
    return report


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), ensure_ascii=False, indent=2, default=str))

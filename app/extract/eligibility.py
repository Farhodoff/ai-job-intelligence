import re

from app.extract.rules import Extraction, add_fact
from app.extract.scope import visible_quote

YES = "yes"
NO = "no"
UNKNOWN = "unknown"
CONFLICTING = "conflicting"


def _state_from_hits(allow: str | None, deny: str | None) -> str:
    if allow and deny:
        return CONFLICTING
    if deny:
        return NO
    if allow:
        return YES
    return UNKNOWN


def apply_eligibility(extraction: Extraction, description: str) -> None:
    text = description or ""
    apply_quote = _first(
        text,
        [
            r"apply from anywhere",
            r"apply from abroad",
            r"overseas applicants? (may|can) apply",
            r"海外から応募",
            r"海外居住者の応募も受け付け",
            r"海外在住の留学生",
            r"international students",
        ],
    )
    apply_deny = _first(text, [r"applications? (only )?from japan", r"日本国内からの応募のみ"])
    described_application = _state_from_hits(apply_quote, apply_deny)
    if described_application != UNKNOWN:
        extraction.overseas_application = described_application
        add_fact(
            extraction,
            "overseas_application",
            extraction.overseas_application,
            apply_quote or apply_deny,
            0.86,
        )

    work_allow = _first(
        text,
        [
            r"work from overseas",
            r"work from anywhere",
            r"overseas employment",
            r"海外勤務可能",
            r"海外在住可",
            r"fully remote worldwide",
            r"世界中のどこでも",
            r"アジア各国在住の.{0,20}学生さんも長期で勤務",
        ],
    )
    work_deny = _first(
        text,
        [
            r"must already live in Japan",
            r"already live in Japan",
            r"must be (currently )?based in Japan",
            r"residents only",
            r"Japan residents only",
            r"anywhere in Japan",
            r"日本国内在住者のみ",
            r"日本在住者のみ",
            r"海外不可",
            r"relocate to Japan",
            r"relocation to Japan required",
        ],
    )
    described_employment = _state_from_hits(work_allow, work_deny)
    if described_employment != UNKNOWN:
        extraction.overseas_employment = described_employment
    if extraction.overseas_employment != UNKNOWN and (work_allow or work_deny):
        status = "conflicting" if extraction.overseas_employment == CONFLICTING else "accepted"
        add_fact(
            extraction,
            "overseas_employment",
            extraction.overseas_employment,
            " | ".join(part for part in [work_allow, work_deny] if part),
            0.9,
            status=status,
        )

    interview_only = _first(text, [r"overseas interview", r"interview from abroad", r"remote interview"])
    if interview_only and extraction.overseas_employment == UNKNOWN:
        add_fact(
            extraction,
            "overseas_employment",
            UNKNOWN,
            interview_only,
            0.7,
            claim_kind="direct",
            status="unknown",
        )

    relocation_required = _first(text, [r"relocate to Japan", r"relocation (is )?required", r"日本への移住"])
    relocation_supported = _first(text, [r"relocation support", r"relocation assistance", r"引っ越し支援"])
    relocation_no = _first(text, [r"no relocation", r"does not support relocation", r"relocation (is )?not (available|offered|supported)"])
    if relocation_required and relocation_no:
        extraction.relocation = CONFLICTING
        add_fact(extraction, "relocation", CONFLICTING, f"{relocation_required} | {relocation_no}", 0.88, status="conflicting")
    elif relocation_required:
        extraction.relocation = "required"
        add_fact(extraction, "relocation", "required", relocation_required, 0.88)
    elif relocation_supported:
        extraction.relocation = "supported"
        add_fact(extraction, "relocation", "supported", relocation_supported, 0.8)
    elif relocation_no:
        extraction.relocation = NO
        add_fact(extraction, "relocation", NO, relocation_no, 0.86)

    visa_no_patterns = [
        r"no visa sponsorship",
        r"do not offer visa sponsorship",
        r"does not support relocation or visa sponsorship",
        r"no relocation or visa sponsorship",
        r"not sponsoring relocation or visa",
        r"visa sponsorship (is )?not (available|offered)",
        r"ビザサポートなし",
    ]
    visa_no = _first(text, visa_no_patterns)
    visa_yes_text = text
    for pattern in visa_no_patterns:
        visa_yes_text = re.sub(pattern, " ", visa_yes_text, flags=re.I)
    visa_yes = _first(
        visa_yes_text,
        [
            r"visa sponsorship (is )?(available|provided|offered|possible)",
            r"(?:we|they|company) (?:will |can )?sponsor(?:s|ing)? visas?",
            r"sponsor(?:s|ing)? visas?",
            r"visa support",
            r"COE support",
            r"ビザサポート(?:あり)?",
        ],
    )
    extraction.visa_coe_support = _state_from_hits(visa_yes, visa_no)
    if visa_yes and visa_no:
        extraction.visa_coe_support = CONFLICTING
    if extraction.visa_coe_support != UNKNOWN:
        add_fact(
            extraction,
            "visa_coe_support",
            extraction.visa_coe_support,
            " | ".join(part for part in [visa_yes, visa_no] if part),
            0.88,
            status="conflicting" if extraction.visa_coe_support == CONFLICTING else "accepted",
        )

    uz_yes = _first(text, [r"Uzbekistan", r"ウズベキスタン"])
    uz_no = None
    if extraction.overseas_employment == NO or extraction.work_location == "japan":
        uz_no = work_deny or "Japan-only work location"
    if uz_yes and not uz_no:
        extraction.uzbekistan_eligibility = YES
        add_fact(extraction, "uzbekistan_eligibility", YES, uz_yes, 0.9)
    elif uz_no and (work_deny or extraction.uzbekistan_eligibility == UNKNOWN):
        extraction.uzbekistan_eligibility = NO
        if work_deny:
            add_fact(extraction, "uzbekistan_eligibility", NO, work_deny, 0.84)
    elif extraction.uzbekistan_eligibility == UNKNOWN:
        extraction.uzbekistan_eligibility = UNKNOWN

    payment_yes = _first(text, [r"contractor payment from overseas", r"paid outside Japan", r"海外在住のまま契約"])
    payment_no = _first(text, [r"must have a Japanese bank account", r"payroll in Japan only", r"日本国内での雇用のみ"])
    extraction.payment_contract_eligibility = _state_from_hits(payment_yes, payment_no)
    if extraction.payment_contract_eligibility != UNKNOWN:
        add_fact(
            extraction,
            "payment_contract_eligibility",
            extraction.payment_contract_eligibility,
            payment_yes or payment_no,
            0.82,
        )

    if extraction.overseas_employment == YES:
        extraction.overseas_ok = YES
    elif extraction.overseas_employment in {NO, CONFLICTING}:
        extraction.overseas_ok = NO
    else:
        extraction.overseas_ok = UNKNOWN
    extraction.overseas_conflict = extraction.overseas_employment == CONFLICTING or (
        extraction.overseas_application == YES and extraction.overseas_employment == NO
    )
    if extraction.overseas_conflict:
        add_fact(
            extraction,
            "overseas_conflict",
            "true",
            " | ".join(part for part in [apply_quote, work_deny, work_allow] if part) or text[:160],
            0.9,
            status="conflicting",
        )
    overseas_quote = work_deny or work_allow or apply_quote
    if overseas_quote:
        add_fact(extraction, "overseas_ok", extraction.overseas_ok, overseas_quote, 0.8)


def apply_structured_location_hints(extraction: Extraction, candidate_location: str | None, remote_enum: str | None) -> None:
    if candidate_location == "candidate_location_anywhere" and extraction.overseas_application == UNKNOWN:
        extraction.overseas_application = YES
        add_fact(
            extraction,
            "overseas_application",
            YES,
            None,
            0.8,
            json_path="nuxt.candidate_location",
            structured_value=candidate_location,
            extraction_method="structured_nuxt",
        )
    if candidate_location == "candidate_location_japan_only":
        if extraction.overseas_application == UNKNOWN:
            extraction.overseas_application = NO
        if extraction.overseas_employment == UNKNOWN:
            extraction.overseas_employment = NO
            extraction.overseas_ok = NO
        if extraction.uzbekistan_eligibility == UNKNOWN:
            extraction.uzbekistan_eligibility = NO
        add_fact(
            extraction,
            "overseas_employment",
            extraction.overseas_employment,
            None,
            0.9,
            json_path="nuxt.candidate_location",
            structured_value=candidate_location,
            extraction_method="structured_nuxt",
        )
    if remote_enum == "remote_level_full_japan":
        extraction.work_location = extraction.work_location or "japan"
        add_fact(
            extraction,
            "work_location",
            "japan",
            None,
            0.9,
            json_path="nuxt.remote_level",
            structured_value=remote_enum,
            extraction_method="structured_nuxt",
        )


def _first(text: str, patterns: list[str]) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return match.group(0)
    return None

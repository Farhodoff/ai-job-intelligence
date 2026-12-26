from pydantic import BaseModel, Field


class SalaryPreference(BaseModel):
    amount: int | None = Field(default=None, ge=0)
    currency: str | None = None
    period: str | None = None


class CandidateProfile(BaseModel):
    graduation_cohort: str | None = None
    current_student: bool = False
    skills: list[str] = Field(default_factory=list)
    professional_experience_years: float = 0
    personal_experience: str | None = None
    jlpt: str | None = None
    english: str = "unknown"
    country: str | None = None
    desired_work_mode: str | None = None
    desired_employment: str | None = None
    salary_preference: SalaryPreference | None = None
    seniority: str | None = None
    willing_to_relocate: bool = False


TEST_PROFILE = CandidateProfile(
    graduation_cohort="27卒",
    current_student=True,
    skills=["Python", "backend", "AI"],
    professional_experience_years=0,
    personal_experience="academic projects",
    jlpt="N2",
    english="unavailable",
    country="Uzbekistan",
    desired_work_mode="remote",
    desired_employment="internship",
    salary_preference=SalaryPreference(amount=4000000, currency="JPY", period="year"),
    seniority="entry-level",
    willing_to_relocate=False,
)

RELOCATION_PROFILE = TEST_PROFILE.model_copy(update={"willing_to_relocate": True})

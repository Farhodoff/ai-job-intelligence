from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.db_safety import DatabaseSafetyError, require_database_url

LOCAL_ENVS = {"local", "dev", "development", "test"}
INSECURE_DB_MARKERS = ("://aijob:aijob@", "://postgres:postgres@", "://user:password@")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    database_url: str
    openai_api_key: str = ""
    openai_extraction_enabled: bool = False
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    ingest_max_jobs: int = 25
    ingest_delay_seconds: float = 1.0
    scheduler_enabled: bool = True
    scheduler_hour: int = 6
    user_agent: str = "AIJobIntelligence/0.1 (+personal research; respectful crawler)"
    http_timeout_seconds: float = 20.0
    embedding_dim: int = 1536
    closed_miss_threshold: int = 2
    duplicate_similarity_threshold: float = 0.92
    admin_api_token: str = ""


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    require_database_url(settings.database_url)
    enforce_deployment_safety(settings)
    return settings


def enforce_deployment_safety(settings: Settings) -> None:
    env = settings.app_env.strip().lower() or "local"
    if env in LOCAL_ENVS:
        return
    lowered = settings.database_url.lower()
    if any(marker in lowered for marker in INSECURE_DB_MARKERS):
        raise DatabaseSafetyError(
            "Insecure default database credentials are not allowed outside local environments"
        )
    if not settings.admin_api_token:
        raise DatabaseSafetyError("ADMIN_API_TOKEN must be set outside local environments")

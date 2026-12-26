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
    ingest_concurrency: int = 1
    ingest_max_retries: int = 3
    ingest_lease_seconds: int = 120
    ingest_run_timeout_seconds: int = 900
    worker_poll_seconds: float = 2.0
    scheduler_enabled: bool = False
    scheduler_hour: int = 6
    scheduler_interval_minutes: int = 60
    user_agent: str = "AIJobIntelligence/0.1 (+personal research; respectful crawler)"
    http_timeout_seconds: float = 20.0
    embedding_dim: int = 1536
    semantic_embedding_enabled: bool = True
    semantic_model_name: str = "intfloat/multilingual-e5-small"
    semantic_model_revision: str = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
    semantic_embedding_dim: int = 384
    semantic_embedding_version: str = "p1.3-e5-small"
    search_rrf_k: int = 60
    closed_miss_threshold: int = 2
    duplicate_similarity_threshold: float = 0.92
    admin_api_token: str = ""
    session_secret: str = "dev-only-session-secret-change-me"
    session_ttl_hours: int = 168
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    owner_email: str = ""
    owner_password: str = ""
    login_max_attempts: int = 5
    login_window_seconds: int = 900
    outbox_max_attempts: int = 8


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
    if not settings.session_secret or settings.session_secret.startswith("dev-only"):
        raise DatabaseSafetyError("SESSION_SECRET must be set to a non-default value outside local environments")
    if not settings.cookie_secure:
        raise DatabaseSafetyError("COOKIE_SECURE must be true outside local environments")

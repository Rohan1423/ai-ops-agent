from typing import Optional
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://ops:ops@db:5432/ops"

    llm_provider: str = "openai"
    llm_model: str = "gpt-4o-mini"
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None

    embeddings_provider: str = "local"
    embed_dim: int = 384
    rag_reranker: str = "bge"
    rag_reranker_model: str = "BAAI/bge-reranker-base"
    rag_reranker_candidates: int = Field(default=20, ge=1, le=100)

    use_mcp: bool = False
    mcp_url: str = "http://mcp:8001/mcp"
    max_agent_steps: int = Field(default=8, ge=1, le=50)
    seed_demo_data: bool = True
    db_pool_size: int = Field(default=10, ge=1, le=50)
    db_max_overflow: int = Field(default=20, ge=0, le=100)

    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    environment: str = "development"
    log_level: str = "INFO"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("database_url")
    @classmethod
    def database_must_be_asyncpg(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the postgresql+asyncpg:// driver")
        return value

    @field_validator("llm_provider")
    @classmethod
    def provider_must_be_supported(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"openai", "anthropic"}:
            raise ValueError("LLM_PROVIDER must be openai or anthropic")
        return value

    @field_validator("embeddings_provider")
    @classmethod
    def embeddings_provider_must_be_supported(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"local", "openai"}:
            raise ValueError("EMBEDDINGS_PROVIDER must be local or openai")
        return value

    @field_validator("rag_reranker")
    @classmethod
    def reranker_must_be_supported(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"none", "bge"}:
            raise ValueError("RAG_RERANKER must be none or bge")
        return value

    @field_validator("environment")
    @classmethod
    def environment_must_be_supported(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"development", "test", "production"}:
            raise ValueError("ENVIRONMENT must be development, test or production")
        return value

    @field_validator("log_level")
    @classmethod
    def log_level_must_be_supported(cls, value: str) -> str:
        value = value.strip().upper()
        if value not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL")
        return value

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.environment == "production":
            api_key = self.openai_api_key if self.llm_provider == "openai" else self.anthropic_api_key
            if not api_key or not api_key.strip() or "..." in api_key:
                raise ValueError(f"{self.llm_provider.upper()}_API_KEY is required in production")
            if self.embeddings_provider == "openai" and (
                not self.openai_api_key or "..." in self.openai_api_key
            ):
                raise ValueError("OPENAI_API_KEY is required for OpenAI embeddings")
            if self.seed_demo_data:
                raise ValueError("SEED_DEMO_DATA must be false in production")
            db_password = urlsplit(self.database_url).password
            if not db_password or db_password in {"ops", "replace-with-a-long-random-url-safe-secret"}:
                raise ValueError("DATABASE_URL must use a non-default database password in production")
            origins = self.allowed_origins
            if not origins or "*" in origins or any(
                not origin.startswith("https://")
                or origin.startswith(("https://localhost", "https://127.0.0.1"))
                for origin in origins
            ):
                raise ValueError("Production CORS_ORIGINS must contain only explicit HTTPS origins")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def psycopg_url(self) -> str:
        return self.database_url.replace("+asyncpg", "")


settings = Settings()

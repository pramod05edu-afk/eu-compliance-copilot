"""Application settings, read from environment variables (12-factor style)."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings. Values come from env vars or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    log_level: str = "INFO"
    git_sha: str = "dev"  # set at image build time; lets a deploy check which commit is live

    # Data and retrieval
    data_dir: Path = Path("data")
    embedding_model: str = "jina-embeddings-v3"  # or gemini-embedding-001, or a local model
    embedding_api_key: SecretStr | None = None  # free Jina key (jina.ai/api-key)
    warmup: bool = False  # build indexes at startup instead of on the first request

    # LLM: any OpenAI-compatible chat completions API. Default: Groq free tier.
    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-20b"
    llm_reasoning_effort: str | None = "low"  # gpt-oss only; set empty for other models
    llm_timeout_seconds: float = 30.0
    answer_mode: str = "agent"  # "agent" (Step 5, retries with a rewritten query) or "pipeline"

    # Abuse and cost protection for the public URL
    max_question_chars: int = 500
    rate_limit_per_minute: int = 5  # per client IP
    daily_request_cap: int = 200  # all clients together; protects the free LLM quota


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (read once per process)."""
    return Settings()

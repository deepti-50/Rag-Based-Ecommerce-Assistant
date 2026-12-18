"""
Module 2: Application Configuration
Reads all settings from .env file.
"""
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # "ignore" (not "allow") so a typo'd env var doesn't silently become a new attribute
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    LOG_LEVEL: str = "INFO"                    # DEBUG for more detail while troubleshooting
    LOG_FORMAT: Literal["text", "json"] = "text"  # json for log tools (Loki/Grafana)

    DATABASE_URL: str ="postgresql+asyncpg://postgres:postgres@localhost:5432/ecommerce_rag"
    # Per-process pool. Total connections = (pool + overflow) x workers x replicas,
    # so keep this small and tune per deployment instead of hardcoding 20+10.
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5

    REDIS_URL: str = "redis://localhost:6379/0"

    # Required, no default: the app must refuse to start rather than sign tokens
    # with a publicly known key. Generate with: python -c "import secrets; print(secrets.token_urlsafe(48))"
    SECRET_KEY: str = Field(min_length=32)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    SESSION_IDLE_MINUTES: int = 30  # sliding idle timeout for a login session

    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_WINDOW_SECONDS: int = 300

    LLM_PROVIDER: str = "ollama"
    OLLAMA_MODEL: str = "llama3.1:8b"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    GROQ_API_KEY: str = ""          # free key: console.groq.com
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    OPENROUTER_API_KEY: str = ""    # openrouter.ai/keys
    OPENROUTER_MODEL: str = "recursive/flint-v1.1:free"  # free + tool calling; alt: scaledown/toolcall:free, openrouter/free. llama-3.3-70b (DeepInfra) errors on our prompt
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    # Tried in order when the main model is rate-limited or errors. Free models only (see app/agent/llm.py).
    OPENROUTER_FALLBACK_MODELS: str = "openrouter/free"

    # Embeddings: chromadb's built-in all-MiniLM-L6-v2 (ONNX, free, runs locally), not configurable yet
    CHROMA_PERSIST_DIR: str = "./chroma_db"
    CHROMA_COLLECTION: str = "products"

    # --- Assistant (app/agent) ---
    RAG_TOP_K: int = 5              # products returned per search
    AGENT_MAX_STEPS: int = 12       # LangGraph recursion_limit: caps agent<->tools loops
    CHAT_HISTORY_LIMIT: int = 20    # past messages sent to the LLM per turn
    LLM_TIMEOUT_SECONDS: int = 120
    LLM_RETRY_ATTEMPTS: int = 2      # total tries for a transient LLM failure (connection drop, timeout)
    LLM_RETRY_DELAY_SECONDS: float = 0.5
    CHAT_RATE_LIMIT: int = 10       # /chat requests allowed per user per window (each one costs LLM time)
    CHAT_RATE_WINDOW_SECONDS: int = 60


settings = Settings()

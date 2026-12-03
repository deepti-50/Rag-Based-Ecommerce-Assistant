"""Which chat model the agent uses. Ollama (local) or Groq (hosted, free tier)."""
from langchain_core.language_models import BaseChatModel

from app.core.config import settings


def get_llm() -> BaseChatModel:
    if settings.LLM_PROVIDER == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.OLLAMA_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0,  # factual shop answers, not creative writing
            client_kwargs={"timeout": settings.LLM_TIMEOUT_SECONDS},
        )
    if settings.LLM_PROVIDER == "groq":
        from langchain_groq import ChatGroq

        if not settings.GROQ_API_KEY:
            raise ValueError("LLM_PROVIDER=groq but GROQ_API_KEY is not set")
        return ChatGroq(
            model=settings.GROQ_MODEL,
            api_key=settings.GROQ_API_KEY,
            temperature=0,
            timeout=settings.LLM_TIMEOUT_SECONDS,
            max_retries=2,  # transient network / rate-limit blips are retried before we give up
        )
    raise ValueError(f"LLM_PROVIDER={settings.LLM_PROVIDER!r} is not supported (use 'ollama' or 'groq')")

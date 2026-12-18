"""Which chat model the agent uses. Ollama (local), Groq or OpenRouter (hosted)."""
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
    if settings.LLM_PROVIDER == "openrouter":
        from langchain_openai import ChatOpenAI

        if not settings.OPENROUTER_API_KEY:
            raise ValueError("LLM_PROVIDER=openrouter but OPENROUTER_API_KEY is not set")
        # This project must never spend money: only ":free" models (or the free router) are allowed.
        chain = [settings.OPENROUTER_MODEL, *[m.strip() for m in settings.OPENROUTER_FALLBACK_MODELS.split(",") if m.strip()]]
        paid = [m for m in chain if not (m.endswith(":free") or m == "openrouter/free")]
        if paid:
            raise ValueError(f"OpenRouter model(s) {paid} are not free; use ':free' models only")
        return ChatOpenAI(  # OpenRouter speaks the OpenAI API
            model=chain[0],
            extra_body={"models": chain},  # OpenRouter falls through this list on 429 / provider errors
            api_key=settings.OPENROUTER_API_KEY,
            base_url=settings.OPENROUTER_BASE_URL,
            temperature=0,
            max_tokens=1024,  # without a cap OpenRouter reserves the model's max and rejects low-credit accounts
            timeout=settings.LLM_TIMEOUT_SECONDS,
            max_retries=2,
        )
    raise ValueError(f"LLM_PROVIDER={settings.LLM_PROVIDER!r} is not supported (use 'ollama', 'groq' or 'openrouter')")

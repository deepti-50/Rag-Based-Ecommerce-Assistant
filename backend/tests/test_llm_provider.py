import pytest

from app.agent.llm import get_llm
from app.core.config import settings


def test_groq_requires_api_key(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        get_llm()


def test_groq_builds_client_with_key(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_dummy")
    assert type(get_llm()).__name__ == "ChatGroq"


def test_unknown_provider_rejected(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "nope")
    with pytest.raises(ValueError, match="not supported"):
        get_llm()


def _openrouter(monkeypatch, model, fallbacks="openrouter/free"):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "sk-or-test-dummy")
    monkeypatch.setattr(settings, "OPENROUTER_MODEL", model)
    monkeypatch.setattr(settings, "OPENROUTER_FALLBACK_MODELS", fallbacks)


def test_openrouter_requires_api_key(monkeypatch):
    _openrouter(monkeypatch, "recursive/flint-v1.1:free")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "")
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        get_llm()


def test_openrouter_free_models_get_a_fallback_chain(monkeypatch):
    _openrouter(monkeypatch, "recursive/flint-v1.1:free")
    llm = get_llm()
    assert type(llm).__name__ == "ChatOpenAI"
    assert llm.extra_body == {"models": ["recursive/flint-v1.1:free", "openrouter/free"]}


@pytest.mark.parametrize("model,fallbacks", [
    ("openai/gpt-4o-mini", "openrouter/free"),                    # paid main model
    ("recursive/flint-v1.1:free", "openai/gpt-4o-mini"),          # paid model hiding in the fallbacks
])
def test_openrouter_refuses_paid_models(monkeypatch, model, fallbacks):
    _openrouter(monkeypatch, model, fallbacks)
    with pytest.raises(ValueError, match="not free"):
        get_llm()

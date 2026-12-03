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

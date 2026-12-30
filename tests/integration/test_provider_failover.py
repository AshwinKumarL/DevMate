import asyncio
import json
import os

import httpx
import pytest

from backend.llm import ConversationProvider
from backend.memory import MemoryStore
from backend.provider_settings import ProviderSettings, protect


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI")
def test_provider_credentials_are_protected(tmp_path):
    secret = b"test-credential-value"
    encrypted = protect(secret)
    assert encrypted != secret
    assert protect(encrypted, decrypt=True) == secret
    settings = ProviderSettings(MemoryStore(tmp_path / "settings.sqlite3"))
    settings.add("first", "groq", "test-model", secret.decode())
    assert "key" not in settings.list()[0]
    assert settings.list(secrets=True)[0]["key"] == secret.decode()


def test_fallback_preserves_context(monkeypatch, tmp_path):
    settings = ProviderSettings(MemoryStore(tmp_path / "settings.sqlite3"))
    monkeypatch.setattr(ProviderSettings, "list", lambda self, **kwargs: [
        {"provider": "groq", "model": "first", "key": "first-test"},
        {"provider": "groq", "model": "second", "key": "second-test"},
    ])
    requests = []

    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 1:
            return httpx.Response(429, json={"error": {"type": "rate_limit"}})
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop", "message": {"content": json.dumps({"reply": "Cedar", "actions": []})}
        }]})

    provider = ConversationProvider(transport=httpx.MockTransport(handle), memory=settings.store)
    provider.remember("thread", "My name is Cedar", "Hello")
    turn = asyncio.run(provider.interpret("What is my name?", "thread", {}))
    assert turn.reply == "Cedar"
    assert len(requests) == 2
    assert requests[0]["messages"] == requests[1]["messages"]
    assert requests[1]["messages"][1]["content"] == "My name is Cedar"

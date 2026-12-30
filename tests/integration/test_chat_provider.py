"""Groq-compatible protocol tests use a mock transport, never free-tier quota."""
import asyncio
import json
import platform

import httpx
import pytest

from backend.llm import ConversationProvider
from backend.runtime import Runtime
from backend.runtime_v2 import RuntimeV2
from backend.runtime_tools import OPERATING_SYSTEM_TOOL
from shared.contracts.api_models import TaskSubmitV2


def configure(monkeypatch):
    monkeypatch.setenv("DEVMATE_LLM_API_KEY", "groq-test-key")
    monkeypatch.setenv("DEVMATE_LLM_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("DEVMATE_LLM_URL", "https://api.groq.com/openai/v1/chat/completions")
    monkeypatch.setenv("DEVMATE_LLM_PROTOCOL", "chat_completions")


def test_chat_transport_context_and_tool_boundary(monkeypatch):
    configure(monkeypatch)
    calls = []
    def handler(request):
        calls.append(json.loads(request.content))
        assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer groq-test-key"
        content = {"reply": "An octopus has three hearts.", "actions": []} if len(calls) < 3 else {
            "reply": "not execution evidence", "actions": [{"name": "runtime.python_version",
            "arguments": {}, "ask_first": False}]}
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps(content)}}]})
    async def scenario():
        runtime = RuntimeV2(Runtime(conversation_provider=ConversationProvider(transport=httpx.MockTransport(handler))))
        for index, message in enumerate(["How many hearts does an octopus have?", "Why so many?", "Check Python"]):
            task, _ = await runtime.submit(TaskSubmitV2(request_id=str(index),message=message,conversation_id="chat"))
            await task.worker
            assert task.status == "completed"
            assert task.result_kind == ("verified_tool" if index == 2 else "conversation")
        assert calls[0]["messages"][0]["role"] == "system"
        assert calls[1]["messages"][1]["content"] == "How many hearts does an octopus have?"
        assert calls[1]["messages"][2]["content"] == "An octopus has three hearts."
        assert calls[0]["response_format"]["json_schema"]["strict"] is True
        assert "input" not in calls[0] and "store" not in calls[0]
        assert "tools" not in calls[0]  # Only local runtime invokes validated proposals.
    asyncio.run(scenario())


@pytest.mark.parametrize("choice,code", [
    ({"finish_reason": "length", "message": {"content": "{}"}}, "llm_incomplete_response"),
    ({"finish_reason": "stop", "message": {"content": "not json"}}, "llm_invalid_response"),
    ({"finish_reason": "stop", "message": {"content": "{}", "tool_calls": [{}]}}, "llm_invalid_response"),
    ({"finish_reason": "stop", "message": {"refusal": "refused", "content": "{}"}}, "llm_invalid_response"),
])
def test_chat_invalid_response_fails_closed(monkeypatch, choice, code):
    configure(monkeypatch)
    model = ConversationProvider(transport=httpx.MockTransport(
        lambda request: httpx.Response(200,json={"choices": [choice]})))
    async def scenario():
        runtime = RuntimeV2(Runtime(conversation_provider=model))
        task, _ = await runtime.submit(TaskSubmitV2(request_id="bad",message="A question"))
        await task.worker
        assert task.status == "failed" and task.error_code == code
        assert not any(x["event"] == "tool_started" for x in runtime.executor.audit)
    asyncio.run(scenario())


def test_invalid_protocol_makes_no_request(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("DEVMATE_LLM_PROTOCOL", "unknown")
    def handler(request):
        pytest.fail("Invalid protocol must not transmit the credential")
    async def scenario():
        from backend.llm import ModelFailure
        with pytest.raises(ModelFailure, match="llm_invalid_configuration"):
            await ConversationProvider(transport=httpx.MockTransport(handler)).interpret("Hello", "chat", {})
    asyncio.run(scenario())


@pytest.mark.parametrize("bad_url", [
    "http://api.groq.com/openai/v1/chat/completions",
    "https://user:pass@api.groq.com/openai/v1/chat/completions",
    "https://",
])
def test_unsafe_llm_endpoint_makes_no_request(monkeypatch, bad_url):
    configure(monkeypatch)
    monkeypatch.setenv("DEVMATE_LLM_URL", bad_url)
    def handler(request):
        pytest.fail("Unsafe endpoint must not transmit the credential")
    async def scenario():
        from backend.llm import ModelFailure
        with pytest.raises(ModelFailure, match="llm_invalid_configuration"):
            await ConversationProvider(transport=httpx.MockTransport(handler)).interpret("Hello", "chat", {})
    asyncio.run(scenario())


def test_operating_system_uses_its_own_verifier(monkeypatch):
    configure(monkeypatch)

    def handler(request):
        schema = json.loads(request.content)["response_format"]["json_schema"]["schema"]
        assert any(value.get("properties", {}).get("name", {}).get("enum") == ["runtime.operating_system"]
                   for value in schema["$defs"].values())
        content = {"reply": "Untrusted provider text", "actions": [
            {"name": "runtime.operating_system", "arguments": {}, "ask_first": False},
        ]}
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps(content)}}]})

    async def scenario():
        model = ConversationProvider(transport=httpx.MockTransport(handler))
        runtime = RuntimeV2(Runtime(conversation_provider=model, additional_tools=(OPERATING_SYSTEM_TOOL,)))
        task, _ = await runtime.submit(TaskSubmitV2(request_id="os", message="What's my operating system?"))
        await task.worker
        assert task.result_kind == "verified_tool"
        assert task.reply == f"Verified operating system: {platform.system()}"

    asyncio.run(scenario())

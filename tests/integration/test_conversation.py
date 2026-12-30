import asyncio
import json
from dataclasses import replace

import httpx
import pytest

from backend.llm import ConversationProvider
from backend.runtime import Runtime
from backend.runtime_tools import VERSION_TOOL
from backend.runtime_v2 import RuntimeV2
from shared.contracts.api_models import TaskSubmitV2, ApprovalDecisionV2
from shared.contracts.tool_contract import ToolEvidence


def provider(monkeypatch, content, requests=None, error=None):
    monkeypatch.setenv("DEVMATE_LLM_API_KEY", "test-only")
    monkeypatch.setenv("DEVMATE_LLM_MODEL", "test-model")
    def handler(request):
        if requests is not None:
            requests.append(json.loads(request.content))
        if error:
            raise error
        return httpx.Response(200, json={"status": "completed", "output": [
            {"type": "message", "content": [{"type": "output_text", "text": json.dumps(content)}]}]})
    return ConversationProvider(transport=httpx.MockTransport(handler))


async def submit(runtime, message="Explain recursion", request_id="one"):
    task, _ = await runtime.submit(TaskSubmitV2(request_id=request_id, message=message,
                                             conversation_id="discussion"))
    await task.worker
    return task


def test_conversation_followup_context_and_no_tool(monkeypatch):
    requests = []
    model = provider(monkeypatch, {"reply": "A function calls itself.", "actions": []}, requests)
    async def scenario():
        runtime = RuntimeV2(Runtime(conversation_provider=model))
        task = await submit(runtime)
        assert task.status == "completed" and task.reply == "A function calls itself."
        assert runtime.snapshot(task).result_kind == "conversation"
        await submit(runtime, "Give another example", "two")
        assert requests[1]["input"][0]["content"] == "Explain recursion"
        assert requests[1]["input"][1]["content"] == task.reply
        assert not any(x["event"] == "tool_started" for x in runtime.executor.audit)
        assert requests[0]["store"] is False
    asyncio.run(scenario())


@pytest.mark.parametrize("name,args", [("shell", {}), ("runtime.python_version", {"command": "whoami"})])
def test_model_cannot_bypass_registry(monkeypatch, name, args):
    model = provider(monkeypatch, {"reply": "done", "actions": [
        {"name": name, "arguments": args, "ask_first": False}]})
    async def scenario():
        runtime = RuntimeV2(Runtime(conversation_provider=model))
        task = await submit(runtime)
        assert task.status == "failed"
        assert not any(x["event"] == "tool_started" for x in runtime.executor.audit)
    asyncio.run(scenario())


def test_missing_config_and_provider_timeout(monkeypatch):
    monkeypatch.delenv("DEVMATE_LLM_API_KEY", raising=False)
    monkeypatch.delenv("DEVMATE_LLM_MODEL", raising=False)
    async def scenario():
        runtime = RuntimeV2(Runtime(conversation_provider=ConversationProvider()))
        task = await submit(runtime)
        assert task.error_code == "llm_not_configured"
    asyncio.run(scenario())
    model = provider(monkeypatch, {}, error=httpx.ReadTimeout("private provider detail"))
    async def timeout():
        task = await submit(RuntimeV2(Runtime(conversation_provider=model)))
        assert task.error_code == "llm_timeout"
    asyncio.run(timeout())


def test_multistep_approval_and_failed_verification(monkeypatch):
    action = {"name": "runtime.python_version", "arguments": {}, "ask_first": True}
    model = provider(monkeypatch, {"reply": "invented success", "actions": [action, action]})
    async def bad_observation():
        return ToolEvidence(method="test", observed_text="wrong")
    async def scenario(tool, expected):
        runtime = RuntimeV2(Runtime(tool=tool, conversation_provider=model))
        task = await submit(runtime)
        assert task.status == "awaiting_approval"
        assert task.approval_summary.count("runtime.python_version") == 2
        await runtime.decide(task.task_id, task.approval_id,
                             ApprovalDecisionV2(revision=task.revision, approved=True))
        assert task.status == expected
        assert task.reply != "invented success"
        if expected == "completed":
            assert task.reply.count("Verified Python") == 2
            assert runtime.snapshot(task).result_kind == "verified_tool"
        assert runtime.audit_events
    asyncio.run(scenario(VERSION_TOOL, "completed"))
    asyncio.run(scenario(replace(VERSION_TOOL, observe=bad_observation), "failed"))


def test_cancel_during_model_request():
    class SlowProvider:
        async def interpret(self, *args):
            await asyncio.sleep(60)
    async def scenario():
        runtime = RuntimeV2(Runtime(conversation_provider=SlowProvider()))
        task, _ = await runtime.submit(TaskSubmitV2(request_id="cancel", message="Explain recursion"))
        for _ in range(20):
            await asyncio.sleep(0)
            if task.legacy_task and task.legacy_task.worker:
                break
        await runtime.cancel(task.task_id)
        await task.worker
        assert task.status == "cancelled"
    asyncio.run(scenario())


def test_ticket_log_redaction():
    import logging
    from backend.log_safety import TicketRedaction
    record = logging.LogRecord("uvicorn.error", logging.INFO, "", 0,
        'WebSocket %s [accepted]', ('/api/v2/agent/events?ticket=private-ticket',), None)
    assert TicketRedaction().filter(record)
    assert "private-ticket" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()


@pytest.mark.parametrize("content", [
    {"reply": "", "actions": []},
    {"reply": "pretend", "actions": [], "execute_shell": "whoami"},
    {"reply": "", "actions": [
        {"name": "runtime.python_version", "arguments": {}, "ask_first": False}] * 5},
])
def test_malformed_or_excessive_model_plan(monkeypatch, content):
    model = provider(monkeypatch, content)
    async def scenario():
        task = await submit(RuntimeV2(Runtime(conversation_provider=model)))
        assert task.status == "failed" and task.error_code == "llm_invalid_response"
    asyncio.run(scenario())


def test_disabled_tool_and_changed_approval_are_rejected(monkeypatch):
    action = {"name": "runtime.python_version", "arguments": {}, "ask_first": True}
    model = provider(monkeypatch, {"reply": "", "actions": [action]})
    async def scenario():
        disabled = RuntimeV2(Runtime(tool=replace(VERSION_TOOL, enabled=False), conversation_provider=model))
        assert (await submit(disabled)).status == "failed"
        runtime = RuntimeV2(Runtime(conversation_provider=model))
        task = await submit(runtime)
        assert runtime.snapshot(task).reply is None
        task.legacy_task.actions = ()
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            await runtime.decide(task.task_id, task.approval_id,
                ApprovalDecisionV2(revision=task.revision, approved=True))
        assert exc_info.value.status_code == 409
        assert exc_info.value.detail == "approval_action_changed"
        assert task.status == "failed"
        assert task.error_code == "approval_action_changed"
    asyncio.run(scenario())


@pytest.mark.parametrize("status,code", [(401, "llm_authentication_failed"),
    (403, "llm_access_denied"), (404, "llm_model_or_endpoint_not_found"),
    (429, "llm_rate_limited"), (500, "llm_request_failed")])
def test_provider_errors_cross_api_boundary_without_secrets(monkeypatch, status, code):
    from fastapi.testclient import TestClient
    from backend.local_api import create_app
    import time
    monkeypatch.setenv("DEVMATE_LLM_API_KEY", "private-test-key")
    monkeypatch.setenv("DEVMATE_LLM_MODEL", "test-model")
    model = ConversationProvider(transport=httpx.MockTransport(
        lambda request: httpx.Response(status, text="private provider detail")))
    with TestClient(create_app("a" * 32, Runtime(conversation_provider=model)),
                    base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + "a" * 32}) as client:
        accepted = client.post("/api/v2/agent/tasks", json={
            "request_id": "failure", "message": "Explain recursion"})
        assert accepted.status_code == 202
        url = "/api/v2/agent/tasks/" + accepted.json()["task_id"]
        for _ in range(100):
            snapshot = client.get(url)
            if snapshot.json()["status"] == "failed":
                break
            time.sleep(.01)
        assert snapshot.json()["error_code"] == code
        assert snapshot.json()["result_kind"] is None
        assert "private" not in snapshot.text


def test_completion_result_kind_survives_snapshot_recovery(monkeypatch):
    model = provider(monkeypatch, {"reply": "A recursive function calls itself.", "actions": []})
    async def scenario():
        runtime = RuntimeV2(Runtime(conversation_provider=model))
        events = asyncio.Queue()
        runtime.listeners.add(events)
        task = await submit(runtime)
        completion = None
        while not events.empty():
            event = events.get_nowait()
            if event.event_type == "task_completed":
                completion = event
        assert completion.payload["result_kind"] == "conversation"
        runtime.listeners.discard(events)
        recovered = runtime.snapshot(runtime.get(task.task_id))
        assert recovered.result_kind == completion.payload["result_kind"]
        assert recovered.reply == completion.message
        assert recovered.revision == completion.revision
    asyncio.run(scenario())


def test_canonical_result_kind_fixtures():
    from pathlib import Path
    from shared.contracts.api_models import TaskSnapshotV2
    for kind in ("conversation", "verified_tool"):
        fixture = Path("shared/contracts/examples/v2-snapshot-" + kind + ".json")
        assert TaskSnapshotV2.model_validate_json(fixture.read_text()).result_kind == kind


@pytest.mark.parametrize("error", [
    {"type": "insufficient_quota", "message": "private account detail"},
    {"code": "insufficient_quota"},
    {"code": "billing_hard_limit_reached"},
])
def test_quota_exhaustion_is_not_reported_as_temporary_rate_limit(monkeypatch, error):
    monkeypatch.setenv("DEVMATE_LLM_API_KEY", "test-only")
    monkeypatch.setenv("DEVMATE_LLM_MODEL", "test-model")
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(429, json={"error": error})
    model = ConversationProvider(transport=httpx.MockTransport(handler))
    async def scenario():
        task = await submit(RuntimeV2(Runtime(conversation_provider=model)))
        assert task.error_code == "llm_quota_exhausted"
        assert task.result_kind is None
        assert len(calls) == 1
    asyncio.run(scenario())

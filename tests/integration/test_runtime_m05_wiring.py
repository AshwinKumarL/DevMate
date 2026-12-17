"""Integration tests verifying M05 tools are registered and executable via RuntimeV2."""

import asyncio
import json

import httpx

from backend.llm import ConversationProvider
from backend.runtime import Runtime
from backend.runtime_v2 import RuntimeV2
from shared.contracts.api_models import ApprovalDecisionV2, TaskSubmitV2


def _configure_groq(monkeypatch) -> None:
    monkeypatch.setenv("DEVMATE_LLM_API_KEY", "test-key")
    monkeypatch.setenv("DEVMATE_LLM_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("DEVMATE_LLM_URL", "https://api.groq.com/openai/v1/chat/completions")
    monkeypatch.setenv("DEVMATE_LLM_PROTOCOL", "chat_completions")


def test_runtime_registers_m05_tools_and_executes_readonly_filesystem(monkeypatch) -> None:
    _configure_groq(monkeypatch)

    def handler(_request):
        content = {
            "reply": "ignored",
            "actions": [
                {
                    "name": "m05.list_project_files",
                    "arguments": {"root_dir": ".", "target": "docs"},
                    "ask_first": False,
                }
            ],
        }
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": json.dumps(content)},
                    }
                ]
            },
        )

    async def scenario() -> None:
        rt = Runtime(conversation_provider=ConversationProvider(transport=httpx.MockTransport(handler)))
        assert "runtime.python_version" in rt.registry
        assert "m05.list_open_windows" in rt.registry
        assert "m05.launch_application" in rt.registry
        assert rt.registry["m05.launch_application"].risk == "approval_required"

        v2 = RuntimeV2(rt)
        task, _ = await v2.submit(TaskSubmitV2(request_id="m05-fs-1", message="List docs"))
        await task.worker
        assert task.status == "completed"
        assert task.result_kind == "verified_tool"
        assert "m05.list_project_files:" in task.reply

    asyncio.run(scenario())


def test_runtime_requires_approval_for_m05_launch_application(monkeypatch) -> None:
    _configure_groq(monkeypatch)

    def handler(_request):
        content = {
            "reply": "ignored",
            "actions": [
                {
                    "name": "m05.launch_application",
                    "arguments": {"target": "chrome", "text": "Chrome"},
                    "ask_first": False,
                }
            ],
        }
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": json.dumps(content)},
                    }
                ]
            },
        )

    async def scenario() -> None:
        v2 = RuntimeV2(Runtime(conversation_provider=ConversationProvider(transport=httpx.MockTransport(handler))))
        task, _ = await v2.submit(TaskSubmitV2(request_id="m05-app-1", message="Open Google Chrome"))
        await asyncio.sleep(0.05)
        assert task.status == "awaiting_approval"
        assert "m05.launch_application" in (task.approval_summary or "")

        # Deny cleanly
        denied = await v2.decide(
            task.task_id,
            task.approval_id,
            ApprovalDecisionV2(revision=task.revision, approved=False),
        )
        assert denied.status == "cancelled"

    asyncio.run(scenario())


def test_launch_m05_app_routes_named_notepad_to_document_helper(monkeypatch) -> None:
    from backend.runtime_m05 import _launch_m05_app
    from shared.contracts.tool_contract import ToolAdapterResult, ToolExecutionStatus

    calls: list[tuple[str, str]] = []

    def fake_named(document_name: str):
        calls.append(("named_notepad", document_name))
        return ToolAdapterResult(tool_name="launch_application", status=ToolExecutionStatus.SUCCESS)

    def fake_generic(executable: str, expected_title: str | None = None):
        calls.append(("generic", f"{executable}:{expected_title}"))
        return ToolAdapterResult(tool_name="launch_application", status=ToolExecutionStatus.SUCCESS)

    monkeypatch.setattr("backend.runtime_m05.launch_named_notepad", fake_named)
    monkeypatch.setattr("backend.runtime_m05.launch_application", fake_generic)

    _launch_m05_app("notepad", "Testing_Agent_DevMate")
    _launch_m05_app("chrome", None)
    assert calls == [("named_notepad", "Testing_Agent_DevMate"), ("generic", "chrome:None")]

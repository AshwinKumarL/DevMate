import asyncio
from dataclasses import replace
import json
from pathlib import Path
import platform
import secrets

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from backend.local_api import create_app
from backend.runtime import Runtime
from backend.runtime_tools import VERSION_TOOL
from shared.contracts.api_models import AgentMessageRequest, AgentMessageResponse, AgentEvent
from shared.contracts.tool_contract import ToolEvidence

EXAMPLE = json.loads((Path(__file__).resolve().parents[2] /
                      "shared/contracts/examples/p1-request.json").read_text())


def client_for(runtime=None):
    token = secrets.token_urlsafe(32)
    return TestClient(create_app(token, runtime), base_url="http://127.0.0.1",
                      headers={"Authorization": f"Bearer {token}"})


def submit(client, text, request_id="r1"):
    return client.post("/api/agent/message", json={**EXAMPLE, "message": text, "request_id": request_id})


def decision(challenge, approved):
    return {"task_id": challenge["task_id"], "approval_id": challenge["approval_id"], "approved": approved}


def test_authentication_and_verified_contract():
    with client_for() as client:
        assert client.get("/api/health", headers={"authorization": ""}).status_code == 401
        assert client.post("/api/agent/message", json=EXAMPLE, headers={"authorization": "Bearer wrong"}).status_code == 401
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("ws://127.0.0.1/api/agent/events", headers={"authorization": ""}):
                pass
        with client.websocket_connect("ws://127.0.0.1/api/agent/events") as ws:
            reply = AgentMessageResponse.model_validate(client.post("/api/agent/message", json=EXAMPLE).json())
            assert reply.status == "completed" and reply.reply == f"Verified Python {platform.python_version()}"
            for kind in ["task_started", "plan_created", "tool_started", "tool_completed", "task_completed"]:
                event = AgentEvent.model_validate(ws.receive_json())
                assert (event.event_type, event.task_id) == (kind, reply.task_id)
            assert event.payload["observed_version"] == platform.python_version()
            ws.close()
            assert client.post("/api/agent/message", json=EXAMPLE).json()["task_id"] == reply.task_id
            assert submit(client, "different", EXAMPLE["request_id"]).status_code == 409


@pytest.mark.parametrize(("operation", "expected"), [
    ("cancel", "cancelled"), ("deny", "cancelled"), ("approve", "completed"), ("expire", "failed"),
])
def test_approval_lifecycle(operation, expected):
    runtime = Runtime()
    with client_for(runtime) as client:
        challenge = submit(client, "confirm Python version").json()
        assert challenge["status"] == "awaiting_approval"
        assert submit(client, "Python version", "other").status_code == 409
        payload = decision(challenge, operation == "approve")
        assert client.post("/api/agent/confirm", json={**payload, "approved": "yes"}).status_code == 422
        for key in ("approval_id", "task_id"):
            assert client.post("/api/agent/confirm", json={**payload, key: "wrong"}).status_code == 409
        if operation == "cancel":
            assert client.post("/api/agent/cancel", json={"task_id": challenge["task_id"]}).status_code == 200
        elif operation == "expire":
            runtime.current.expires = 0
        else:
            assert client.post("/api/agent/confirm", json=payload).status_code == 200
        assert client.get("/api/agent/status").json()["status"] == expected
        assert client.post("/api/agent/confirm", json=payload).status_code == 409


async def broken(args):
    raise RuntimeError("unavailable")


async def mismatched():
    return ToolEvidence(method="test", observed_text="different")


async def slow(args):
    await asyncio.sleep(60)


@pytest.mark.parametrize(("tool", "code"), [
    (replace(VERSION_TOOL, execute=broken), "tool_failed"),
    (replace(VERSION_TOOL, observe=mismatched), "verification_failed"),
    (replace(VERSION_TOOL, execute=slow, timeout_seconds=.05), "tool_timeout"),
])
def test_execution_failures(tool, code):
    with client_for(Runtime(tool=tool)) as client:
        reply = submit(client, "Python version").json()
        assert (reply["status"], reply["reply"]) == ("failed", code)


def test_cancel_during_execution():
    async def scenario():
        started = asyncio.Event()

        async def waiting(args):
            started.set()
            await asyncio.sleep(60)

        runtime = Runtime(tool=replace(VERSION_TOOL, execute=waiting))
        pending = asyncio.create_task(runtime.submit(AgentMessageRequest.model_validate(EXAMPLE)))
        await asyncio.wait_for(started.wait(), 3)
        runtime.cancel(runtime.active(runtime.current.id))
        assert (await pending).status == "cancelled"

    asyncio.run(scenario())


@pytest.mark.parametrize("plan", [
    {"name": "unknown", "arguments": {}},
    {"name": VERSION_TOOL.name, "arguments": {"unexpected": True}},
])
def test_unregistered_or_invalid_plans(plan):
    class InvalidProvider:
        def plan(self, message):
            return plan

    with client_for(Runtime(provider=InvalidProvider())) as client:
        assert submit(client, "anything").json()["reply"] == "unsupported_plan"

import asyncio
import json
from pathlib import Path
import secrets
import time
from datetime import datetime, timedelta, timezone
from dataclasses import replace
import pytest

from fastapi.testclient import TestClient

from backend.local_api import create_app
from backend.runtime import Runtime
from backend.runtime_tools import VERSION_TOOL
from backend.runtime_v2 import RuntimeV2
from shared.contracts.tool_contract import ToolEvidence
from shared.contracts.api_models import (
    ApprovalDecisionV2, CancelResponseV2, CancelV2, RuntimeErrorV2,
    TaskAcceptanceV2, TaskEventV2, TaskSnapshotV2, TaskSubmitV2,
    WsTicketRequestV2, WsTicketResponseV2,
)

FIXTURE = json.loads((Path(__file__).resolve().parents[2] /
                      "shared/contracts/examples/v2-submit.json").read_text())


def test_v2_canonical_fixtures_validate_and_reject_non_contract_input():
    examples = Path(__file__).resolve().parents[2] / "shared/contracts/examples"
    models = {
        "v2-submit.json": TaskSubmitV2,
        "v2-acceptance.json": TaskAcceptanceV2,
        "v2-snapshot-awaiting-approval.json": TaskSnapshotV2,
        "v2-event.json": TaskEventV2,
        "v2-cancel-request.json": CancelV2,
        "v2-approval-decision.json": ApprovalDecisionV2,
        "v2-ws-ticket-request.json": WsTicketRequestV2,
        "v2-ws-ticket-response.json": WsTicketResponseV2,
        "v2-cancel-response.json": CancelResponseV2,
        "v2-error.json": RuntimeErrorV2,
    }
    for filename, model in models.items():
        model.model_validate_json((examples / filename).read_text())
    with pytest.raises(ValueError):
        TaskSubmitV2.model_validate({**FIXTURE, "unexpected": True})
    with pytest.raises(ValueError):
        TaskSubmitV2.model_validate({**FIXTURE, "request_id": 3})


def test_v2_acceptance_snapshot_cancel_and_session():
    token = secrets.token_urlsafe(32)
    with TestClient(create_app(token), base_url="http://127.0.0.1",
                    headers={"Authorization": f"Bearer {token}"}) as client:
        health = client.get("/api/health").json()
        assert health["runtime_session_id"]
        assert client.post("/api/v2/agent/tasks", json={**FIXTURE, "unknown": 1}).json()[
            "code"] == "validation_error"
        accepted = client.post("/api/v2/agent/tasks", json=FIXTURE)
        assert accepted.status_code == 202
        receipt = accepted.json()
        assert receipt["runtime_session_id"] == health["runtime_session_id"]
        assert receipt["task_id"] and receipt["revision"] == 0
        snapshot = client.get(f"/api/v2/agent/tasks/{receipt['task_id']}").json()
        assert snapshot["task_id"] == receipt["task_id"]
        assert snapshot["status"] in {"executing", "completed"}, snapshot
        completed = wait_snapshot(client, receipt["task_id"],
                                  lambda value: value["status"] == "completed")
        replay = client.post("/api/v2/agent/tasks", json=FIXTURE)
        assert replay.status_code == 202
        assert replay.json() == receipt
        assert client.get(f"/api/v2/agent/tasks/{receipt['task_id']}").json() == completed


def test_v2_request_conflict_and_ws_ticket_single_use():
    token = secrets.token_urlsafe(32)
    with TestClient(create_app(token), base_url="http://127.0.0.1",
                    headers={"Authorization": f"Bearer {token}"}) as client:
        client.post("/api/v2/agent/tasks", json=FIXTURE)
        conflict = {**FIXTURE, "message": "different"}
        assert client.post("/api/v2/agent/tasks", json=conflict).status_code == 409
        ticket = client.post("/api/v2/auth/ws-ticket", json={}).json()["ticket"]
        with client.websocket_connect(f"/api/v2/agent/events?ticket={ticket}",
                                     headers={"host": "127.0.0.1"}) as ws:
            ws.close()
        from starlette.websockets import WebSocketDisconnect
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"/api/v2/agent/events?ticket={ticket}",
                                          headers={"host": "127.0.0.1"}):
                pass


async def slow_tool(args):
    import asyncio
    await asyncio.sleep(5)
    return await VERSION_TOOL.execute(args)


async def broken_tool(args):
    raise RuntimeError("adapter unavailable")


async def mismatched_observation():
    return ToolEvidence(method="test", observed_text="not the tool output")


async def timed_out_tool(args):
    import asyncio
    await asyncio.sleep(1)
    return await VERSION_TOOL.execute(args)


async def recovery_tool(args):
    import asyncio
    await asyncio.sleep(.5)
    return await VERSION_TOOL.execute(args)


def client_for(runtime=None):
    token = secrets.token_urlsafe(32)
    return TestClient(create_app(token, runtime), base_url="http://127.0.0.1",
                      headers={"Authorization": f"Bearer {token}"})


def wait_snapshot(client, task_id, predicate, timeout=3):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        snapshot = client.get(f"/api/v2/agent/tasks/{task_id}").json()
        if predicate(snapshot):
            return snapshot
        time.sleep(.01)
    raise AssertionError(f"task did not reach expected state: {snapshot}")


def test_v2_cancel_through_api_waits_for_cooperative_worker_and_is_idempotent():
    runtime = Runtime(tool=replace(VERSION_TOOL, execute=slow_tool, timeout_seconds=10))
    with client_for(runtime) as client:
        accepted = client.post("/api/v2/agent/tasks", json=FIXTURE).json()
        task_id = accepted["task_id"]
        running = wait_snapshot(client, task_id,
                                lambda value: value["status"] == "executing")
        second = {**FIXTURE, "request_id": "different-active-task"}
        assert client.post("/api/v2/agent/tasks", json=second).status_code == 409
        first = client.post(f"/api/v2/agent/tasks/{task_id}/cancel", json={})
        assert first.status_code == 200
        cancelled = first.json()
        assert cancelled["status"] == "cancelled"
        assert cancelled["revision"] > running["revision"]
        repeated = client.post(f"/api/v2/agent/tasks/{task_id}/cancel", json={}).json()
        assert repeated["revision"] == cancelled["revision"]
        assert repeated["status"] == "cancelled"
        assert client.post("/api/v2/agent/tasks/unknown/cancel", json={}).status_code == 404


def test_v2_cancel_immediately_after_acceptance_and_share_v1_admission():
    runtime = Runtime(tool=replace(VERSION_TOOL, execute=slow_tool, timeout_seconds=10))
    with client_for(runtime) as client:
        accepted = client.post("/api/v2/agent/tasks", json=FIXTURE).json()
        task_id = accepted["task_id"]
        v1_conflict = client.post("/api/agent/message", json={
            "request_id": "v1-while-v2-active", "message": "Python version",
            "source": "main_chat",
        })
        assert v1_conflict.status_code == 409
        cancelled = client.post(f"/api/v2/agent/tasks/{task_id}/cancel", json={})
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        resumed_v1 = client.post("/api/agent/message", json={
            "request_id": "v1-after-v2-cancel", "message": "Python version",
            "source": "main_chat",
        })
        assert resumed_v1.status_code == 200
        assert resumed_v1.json()["status"] == "completed"


def test_v2_completion_wins_cancel_race_and_unknown_snapshot_is_404():
    with client_for() as client:
        assert client.get("/api/v2/agent/tasks/unknown").status_code == 404
        accepted = client.post("/api/v2/agent/tasks", json=FIXTURE).json()
        completed = wait_snapshot(client, accepted["task_id"],
                                  lambda value: value["status"] == "completed")
        cancelled = client.post(f"/api/v2/agent/tasks/{accepted['task_id']}/cancel", json={})
        assert cancelled.status_code == 409
        assert client.get(f"/api/v2/agent/tasks/{accepted['task_id']}").json() == completed


@pytest.mark.parametrize(("tool", "expected"), [
    (replace(VERSION_TOOL, execute=broken_tool), "tool_failed"),
    (replace(VERSION_TOOL, observe=mismatched_observation), "verification_failed"),
    (replace(VERSION_TOOL, execute=timed_out_tool, timeout_seconds=.02), "tool_timeout"),
])
def test_v2_tool_failure_timeout_and_verification_failure_are_not_success(tool, expected):
    with client_for(Runtime(tool=tool)) as client:
        accepted = client.post("/api/v2/agent/tasks", json=FIXTURE).json()
        failed = wait_snapshot(client, accepted["task_id"],
                               lambda value: value["status"] == "failed")
        assert failed["error_code"] == expected
        assert failed["status"] != "completed"


def test_v2_approval_is_revision_checked_action_bound_and_single_use():
    with client_for() as client:
        request = {**FIXTURE, "request_id": "approval-v2", "message": "confirm Python version"}
        accepted = client.post("/api/v2/agent/tasks", json=request).json()
        awaiting = wait_snapshot(client, accepted["task_id"],
                                  lambda value: value["status"] == "awaiting_approval")
        approval = awaiting["approval"]
        path = (f"/api/v2/agent/tasks/{accepted['task_id']}/approvals/"
                f"{approval['approval_id']}/decision")
        wrong_path = (f"/api/v2/agent/tasks/{accepted['task_id']}/approvals/wrong/decision")
        wrong = {"revision": awaiting["revision"], "approved": True}
        assert client.post(wrong_path, json=wrong).status_code == 409
        current = client.get(f"/api/v2/agent/tasks/{accepted['task_id']}").json()
        stale = {"revision": awaiting["revision"], "approved": True}
        assert client.post(path, json=stale).status_code == 409
        invalid_bool = {"revision": awaiting["revision"], "approved": "true"}
        assert client.post(path, json=invalid_bool).status_code == 422
        current = client.get(f"/api/v2/agent/tasks/{accepted['task_id']}").json()
        decision = {"revision": current["revision"], "approved": True}
        result = client.post(path, json=decision)
        assert result.status_code == 200
        assert result.json()["status"] == "completed"
        assert client.post(path, json=decision).status_code == 409
        terminal = client.get(f"/api/v2/agent/tasks/{accepted['task_id']}").json()
        assert terminal["revision"] == result.json()["revision"]
        audit_types = {event.event_type for event in client.app.state.runtime_v2.audit_events}
        assert {"audit_invalid_token_attempt", "audit_stale_decision_attempt",
                "audit_approved"}.issubset(audit_types)


def test_v2_approval_denial_and_expiry_are_terminal_and_audited():
    with client_for() as client:
        request = {**FIXTURE, "request_id": "denial-v2", "message": "confirm Python version"}
        accepted = client.post("/api/v2/agent/tasks", json=request).json()
        awaiting = wait_snapshot(client, accepted["task_id"],
                                  lambda value: value["status"] == "awaiting_approval")
        approval = awaiting["approval"]
        path = (f"/api/v2/agent/tasks/{accepted['task_id']}/approvals/"
                f"{approval['approval_id']}/decision")
        denied = client.post(path, json={"revision": awaiting["revision"], "approved": False})
        assert denied.status_code == 200
        assert denied.json()["status"] == "cancelled"

    with client_for() as client:
        request = {**FIXTURE, "request_id": "expiry-v2", "message": "confirm Python version"}
        accepted = client.post("/api/v2/agent/tasks", json=request).json()
        awaiting = wait_snapshot(client, accepted["task_id"],
                                  lambda value: value["status"] == "awaiting_approval")
        runtime = client.app.state.runtime_v2
        runtime.get(accepted["task_id"]).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        approval = awaiting["approval"]
        path = (f"/api/v2/agent/tasks/{accepted['task_id']}/approvals/"
                f"{approval['approval_id']}/decision")
        expired = client.post(path, json={"revision": awaiting["revision"], "approved": True})
        assert expired.status_code == 409
        snapshot = client.get(f"/api/v2/agent/tasks/{accepted['task_id']}").json()
        assert (snapshot["status"], snapshot["error_code"]) == ("failed", "approval_expired")
        assert any(event.event_type == "audit_approval_expired"
                   for event in client.app.state.runtime_v2.audit_events)


def test_v2_event_revisions_are_ordered_and_completion_is_terminal():
    with client_for() as client:
        ticket = client.post("/api/v2/auth/ws-ticket", json={}).json()["ticket"]
        with client.websocket_connect(f"/api/v2/agent/events?ticket={ticket}",
                                     headers={"host": "127.0.0.1"}) as ws:
            accepted = client.post("/api/v2/agent/tasks", json=FIXTURE).json()
            seen = []
            end = time.monotonic() + 3
            while time.monotonic() < end:
                event = ws.receive_json()
                if event["task_id"] == accepted["task_id"]:
                    seen.append(event)
                    if event["event_type"] == "task_completed":
                        break
            assert seen and seen[-1]["event_type"] == "task_completed"
            revisions = [event["revision"] for event in seen]
            assert revisions == sorted(set(revisions))


def test_v2_concurrent_cancellation_requests_commit_one_terminal_transition():
    async def scenario():
        runtime = RuntimeV2(Runtime(tool=replace(VERSION_TOOL, execute=slow_tool,
                                                timeout_seconds=10)))
        queue = asyncio.Queue()
        runtime.listeners.add(queue)
        request = TaskSubmitV2.model_validate(FIXTURE)
        task, _ = await runtime.submit(request)
        end = time.monotonic() + 3
        while task.status != "executing" and time.monotonic() < end:
            await asyncio.sleep(.005)
        results = await asyncio.gather(runtime.cancel(task.task_id),
                                       runtime.cancel(task.task_id),
                                       return_exceptions=True)
        assert all(not isinstance(result, Exception) for result in results)
        assert all(result.status == "cancelled" for result in results)
        events = []
        while not queue.empty():
            events.append(queue.get_nowait())
        assert sum(event.event_type == "task_cancelled" for event in events) == 1
        runtime.listeners.remove(queue)

    asyncio.run(scenario())


def test_v2_concurrent_approval_and_denial_have_one_winner():
    async def scenario():
        runtime = RuntimeV2()
        request = TaskSubmitV2.model_validate({**FIXTURE,
            "request_id": "concurrent-approval", "message": "confirm Python version"})
        task, _ = await runtime.submit(request)
        end = time.monotonic() + 3
        while task.status != "awaiting_approval" and time.monotonic() < end:
            await asyncio.sleep(.005)
        approval_id = task.approval_id
        revision = task.revision
        approved, denied = await asyncio.gather(
            runtime.decide(task.task_id, approval_id,
                           ApprovalDecisionV2(revision=revision, approved=True)),
            runtime.decide(task.task_id, approval_id,
                           ApprovalDecisionV2(revision=revision, approved=False)),
            return_exceptions=True)
        outcomes = [value for value in (approved, denied) if not isinstance(value, Exception)]
        failures = [value for value in (approved, denied) if isinstance(value, Exception)]
        assert len(outcomes) == 1 and len(failures) == 1
        assert outcomes[0].status in {"completed", "cancelled"}
        decisions = [event.event_type for event in runtime.audit_events
                     if event.event_type in {"audit_approved", "audit_denied"}]
        assert len(decisions) == 1

    asyncio.run(scenario())


def test_v2_websocket_disconnect_recovers_from_authoritative_snapshot():
    runtime = Runtime(tool=replace(VERSION_TOOL, execute=recovery_tool, timeout_seconds=2))
    with client_for(runtime) as client:
        ticket = client.post("/api/v2/auth/ws-ticket", json={}).json()["ticket"]
        with client.websocket_connect(f"/api/v2/agent/events?ticket={ticket}",
                                     headers={"host": "127.0.0.1"}) as ws:
            accepted = client.post("/api/v2/agent/tasks", json=FIXTURE).json()
            wait_snapshot(client, accepted["task_id"],
                          lambda value: value["status"] == "executing")
            ws.close()
        completed = wait_snapshot(client, accepted["task_id"],
                                  lambda value: value["status"] == "completed")
        reconnect_ticket = client.post("/api/v2/auth/ws-ticket", json={}).json()["ticket"]
        with client.websocket_connect(f"/api/v2/agent/events?ticket={reconnect_ticket}",
                                     headers={"host": "127.0.0.1"}) as reconnected:
            recovered = client.get(f"/api/v2/agent/tasks/{accepted['task_id']}").json()
            assert recovered == completed
            reconnected.close()

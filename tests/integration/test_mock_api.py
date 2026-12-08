"""Contract tests for the M02 mocked FastAPI endpoint."""

from fastapi.testclient import TestClient

from backend.mock_api import app


def test_mock_api_health_and_message_flow() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        res = client.post(
            "/api/agent/message",
            json={"request_id": "r1", "message": "Check Antigravity", "source": "main_chat"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "completed"
        assert data["requires_approval"] is False


def test_mock_api_approval_and_cancel_flow() -> None:
    with TestClient(app) as client:
        res = client.post(
            "/api/agent/message",
            json={"request_id": "r2", "message": "Send email to team", "source": "main_chat"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "awaiting_approval"
        assert data["requires_approval"] is True

        confirm = client.post(
            "/api/agent/confirm",
            json={
                "approval_id": data["approval_id"],
                "task_id": data["task_id"],
                "approved": True,
            },
        )
        assert confirm.status_code == 200
        assert confirm.json()["status"] == "completed"

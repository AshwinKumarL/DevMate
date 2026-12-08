"""Integration tests for the shared REST and WebSocket API contracts."""

from fastapi.testclient import TestClient

from backend.main import create_app


def test_health_endpoint() -> None:
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "devmate-backend"


def test_shared_agent_flow_between_main_and_mini_chat() -> None:
    app = create_app()
    with TestClient(app) as client:
        res_main = client.post(
            "/api/agent/message",
            json={"message": "Open VS Code", "source": "main_app"},
        )
        assert res_main.status_code == 200
        main_data = res_main.json()
        assert main_data["status"] == "completed"

        res_mini = client.post(
            "/api/agent/message",
            json={
                "message": "Check status",
                "conversation_id": main_data["conversation_id"],
                "source": "mini_chat",
            },
        )
        assert res_mini.status_code == 200

        history_res = client.get(
            f"/api/agent/history?conversation_id={main_data['conversation_id']}"
        )
        assert history_res.status_code == 200
        messages = history_res.json()["messages"]
        assert len(messages) == 4
        assert messages[0]["source"] == "main_app"
        assert messages[2]["source"] == "mini_chat"

        status_res = client.get("/api/agent/status")
        assert status_res.status_code == 200
        assert status_res.json()["active_conversation_id"] == main_data["conversation_id"]


def test_websocket_events_stream() -> None:
    app = create_app()
    with TestClient(app) as client:
        with client.websocket_connect("/api/agent/events") as ws:
            res = client.post(
                "/api/agent/message",
                json={"message": "Ping", "source": "main_app"},
            )
            assert res.status_code == 200

            event1 = ws.receive_json()
            event2 = ws.receive_json()
            assert event1["event_type"] == "task_started"
            assert event2["event_type"] == "task_completed"

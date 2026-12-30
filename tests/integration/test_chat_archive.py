from fastapi.testclient import TestClient

from backend.local_api import create_app
from backend.memory import MemoryStore


def test_chat_archive_survives_runtime_restart(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    token = "a" * 32
    headers = {"Authorization": "Bearer " + token}
    message = {
        "id": "message-1", "role": "user", "content": "My project is called Cedar",
        "createdAt": "2026-12-08T10:00:00Z",
    }
    with TestClient(create_app(token, memory=store), base_url="http://127.0.0.1", headers=headers) as client:
        assert client.post("/api/chats", json={"id": "chat-1", "messages": [message]}).status_code == 200
    with TestClient(create_app(token, memory=store), base_url="http://127.0.0.1", headers=headers) as client:
        assert client.get("/api/chats").json() == [{"id": "chat-1", "messages": [message]}]
        assert client.delete("/api/chats/chat-1").status_code == 200
        assert client.get("/api/chats").json() == []

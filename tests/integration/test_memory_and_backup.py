import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.local_api import create_app as local_app
from backend.memory import MemoryConflict, MemoryStore
from cloud.api import create_app as cloud_app
from shared.contracts.memory import Backup, MemoryEdit, MemoryValue, PET_ID


def edit(text, revision=0, *, portable=True):
    return MemoryEdit(expected_revision=revision, record=MemoryValue(
        category="preference", value=text, portable=portable, use_in_context=True))


def test_memory_reopen_context_search_tombstone_and_restore(tmp_path):
    owner = MemoryStore(tmp_path / "owner.sqlite3")
    record_id = str(uuid4())
    first = owner.edit(record_id, edit("Prefer Python"))
    owner.edit(str(uuid4()), edit("Python stays local", portable=False))
    restored = MemoryStore(tmp_path / "restored.sqlite3")
    assert restored.restore(owner.export()) == 1
    assert restored.restore(owner.export()) == 0
    assert restored.search("Python")[0] == first
    assert restored.context("Python") == {
        "memories": [{"category": "preference", "value": "Prefer Python"}],
    }
    assert len(MemoryStore(owner.path).search('"Python" OR *')) == 2
    with pytest.raises(MemoryConflict, match="stale_memory_revision"):
        owner.edit(record_id, edit("stale"))
    owner.edit(record_id, MemoryEdit(expected_revision=1))
    assert restored.restore(owner.export()) == 1
    assert restored.search("Python") == []


def test_divergent_restore_rolls_back_entire_batch(tmp_path):
    left = MemoryStore(tmp_path / "left.sqlite3")
    right = MemoryStore(tmp_path / "right.sqlite3")
    record_id, other = str(uuid4()), str(uuid4())
    left.edit(record_id, edit("Original"))
    right.restore(left.export())
    left.edit(other, edit("Independent"))
    left_version = left.edit(record_id, edit("Left", 1))
    right_version = right.edit(record_id, edit("Right", 1))
    with pytest.raises(MemoryConflict, match="restore_conflict"):
        right.restore(Backup(records=[item for item in left.export().records if item.id == other]
                                     + [left_version]))
    assert right.records() == [right_version]


def test_memory_local_api_auth_and_portability(tmp_path):
    token = "x" * 32
    store = MemoryStore(tmp_path / "memory.sqlite3")
    body = edit("Local preference", portable=False).model_dump(mode="json")
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(local_app(token, memory=store), base_url="http://127.0.0.1") as client:
        path = f"/api/v2/memory/records/{uuid4()}"
        assert client.put(path, json=body).status_code == 401
        created = client.put(path, json=body, headers=headers)
        assert created.status_code == 200
        assert client.put(path, json=body, headers=headers).status_code == 409
        assert client.get("/api/v2/memory/export", headers=headers).json()["records"] == []
        response = client.post("/api/v2/memory/restore", headers=headers,
                               json={"records": [created.json()]})
        assert response.status_code == 422


def test_cloud_api_filters_account_and_handles_backup_retries(tmp_path):
    users = {token: str(uuid4()) for token in ("alice", "bob")}
    rows = {}

    def upstream(request):
        token = request.headers["Authorization"].split()[1]
        owner = users.get(token)
        if not owner:
            return httpx.Response(401)
        if request.url.path == "/auth/v1/user":
            return httpx.Response(200, json={"id": owner, "is_anonymous": False})
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["owner"] == owner
            if owner in rows:
                return httpx.Response(409)
            rows[owner] = body
            return httpx.Response(201, json=[body])
        assert request.url.params["owner"] == f"eq.{owner}"
        if request.method == "PATCH":
            if request.url.params["revision"] != f"eq.{rows[owner]['revision']}":
                return httpx.Response(200, json=[])
            rows[owner].update(json.loads(request.content))
        return httpx.Response(200, json=[rows[owner]] if owner in rows else [])

    alice = {"Authorization": "Bearer alice"}
    bob = {"Authorization": "Bearer bob"}
    local = MemoryStore(tmp_path / "source.sqlite3")
    local.edit(str(uuid4()), edit("Portable preference"))
    body = {"expected_revision": 0, "backup": local.export().model_dump(mode="json")}
    app = cloud_app("https://supabase.example", "sb_publishable_test", transport=httpx.MockTransport(upstream))
    with TestClient(app) as client:
        assert client.get("/api/v1/backup").status_code == 401
        assert client.put("/api/v1/backup", headers=alice, json=body).json()["revision"] == 1
        assert client.put("/api/v1/backup", headers=alice, json=body).json()["revision"] == 1
        assert client.get("/api/v1/backup", headers=bob).json()["backup"]["records"] == []
        update = {"expected_revision": 1, "profile": {"name": "Finch",
                  "personality": "Curious", "tone": "Warm"}, "use_in_context": True}
        saved = client.put("/api/v1/profile", headers=alice, json=update)
        assert saved.status_code == 200, saved.text
        assert saved.json()["revision"] == 2
        assert client.put("/api/v1/profile", headers=alice, json=update).json()["revision"] == 2
        assert client.put("/api/v1/backup", headers=alice, json=body).status_code == 409
        target = MemoryStore(tmp_path / "target.sqlite3")
        assert target.restore(Backup.model_validate(saved.json()["backup"])) == 2
        assert target.context("Hello")["pet_style"]["name"] == "Finch"
        assert PET_ID in {record.id for record in target.records()}

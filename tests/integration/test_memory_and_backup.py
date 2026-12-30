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


def test_memory_profile_fts_bounds_dedup_and_category_validation(tmp_path):
    from pydantic import ValidationError
    from shared.contracts.memory import Pet

    store = MemoryStore(tmp_path / "m07.sqlite3")
    pet_edit = MemoryEdit(expected_revision=0, record=MemoryValue(
        category="pet", value=Pet(name="Pip", personality="Calm", tone="Concise"),
        portable=True, use_in_context=True,
    ))
    first = store.edit(PET_ID, pet_edit)
    assert first.provenance == "explicit_user"
    assert first.revision == 1
    # Idempotent edit does not bump revision.
    assert store.edit(PET_ID, MemoryEdit(expected_revision=1, record=pet_edit.record)).revision == 1
    assert store.context("anything")["pet_style"]["name"] == "Pip"

    # Non-pet ID cannot hold a pet record and PET_ID cannot hold a non-pet record.
    with pytest.raises(ValidationError):
        MemoryValue(category="pet", value="not a pet object")
    with pytest.raises(ValidationError):
        MemoryValue(category="preference", value=Pet(name="Pip", personality="Calm", tone="Concise"))

    # FTS query bounds: empty, punctuation-only, and oversized queries stay safe.
    assert store.search("") == []
    assert store.search("!!! ??? ---") == []
    long_query = " ".join(f"word{i}" for i in range(60))
    assert store.search(long_query) == []

    # Delete unknown record raises unknown_memory.
    with pytest.raises(MemoryConflict, match="unknown_memory"):
        store.edit(str(uuid4()), MemoryEdit(expected_revision=0))

    # Deleting pet removes pet_style from context and leaves a tombstone.
    deleted = store.edit(PET_ID, MemoryEdit(expected_revision=1))
    assert deleted.record is None and deleted.revision == 2
    assert "pet_style" not in store.context("anything")


def test_memory_restore_rejects_collision_with_local_only_record(tmp_path):
    local = MemoryStore(tmp_path / "local.sqlite3")
    remote = MemoryStore(tmp_path / "remote.sqlite3")
    shared_id = str(uuid4())
    local_only = local.edit(shared_id, edit("Local secret", portable=False))
    remote.edit(shared_id, edit("Remote portable", portable=True))
    with pytest.raises(MemoryConflict, match="restore_conflict"):
        local.restore(remote.export())
    assert local.records() == [local_only]


def test_conversation_ram_context_does_not_persist_to_sqlite(monkeypatch, tmp_path):
    import asyncio
    from backend.llm import ConversationProvider
    from backend.runtime import Runtime
    from backend.runtime_v2 import RuntimeV2
    from shared.contracts.api_models import TaskSubmitV2

    monkeypatch.setenv("DEVMATE_LLM_API_KEY", "test-only")
    monkeypatch.setenv("DEVMATE_LLM_MODEL", "test-model")
    store = MemoryStore(tmp_path / "ram_sep.sqlite3")
    store.edit(str(uuid4()), edit("Prefer concise Python"))
    captured = []

    def handler(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={"status": "completed", "output": [
            {"type": "message", "content": [{"type": "output_text",
                "text": json.dumps({"reply": "Here is a short Python tip.", "actions": []})}]}]})

    async def scenario():
        model = ConversationProvider(transport=httpx.MockTransport(handler), memory=store)
        rt = RuntimeV2(Runtime(conversation_provider=model))
        task, _ = await rt.submit(TaskSubmitV2(request_id="mem-1", message="Give a Python tip", conversation_id="c1"))
        await task.worker
        assert task.status == "completed"
        payload = json.loads(captured[0]["input"][-1]["content"])
        assert payload["current_request"] == "Give a Python tip"
        assert payload["optional_context"]["memories"] == [
            {"category": "preference", "value": "Prefer concise Python"}
        ]
        # Chat message itself must never be saved into SQLite memory.
        assert len(store.records()) == 1
        assert store.search("tip") == []
        assert store.search("short") == []

    asyncio.run(scenario())


def test_memory_api_get_search_delete_and_conflict(tmp_path):
    token = "y" * 32
    store = MemoryStore(tmp_path / "api.sqlite3")
    headers = {"Authorization": f"Bearer {token}"}
    record_id = str(uuid4())
    with TestClient(local_app(token, memory=store), base_url="http://127.0.0.1") as client:
        missing_del = client.put(f"/api/v2/memory/records/{uuid4()}",
                                 json={"expected_revision": 0, "record": None}, headers=headers)
        assert missing_del.status_code == 404
        created = client.put(f"/api/v2/memory/records/{record_id}",
                             json=edit("Use pytest fixtures").model_dump(mode="json"), headers=headers)
        assert created.status_code == 200
        assert len(client.get("/api/v2/memory/records?query=pytest", headers=headers).json()) == 1
        deleted = client.put(f"/api/v2/memory/records/{record_id}",
                             json={"expected_revision": 1, "record": None}, headers=headers)
        assert deleted.status_code == 200 and deleted.json()["record"] is None
        assert client.get("/api/v2/memory/records?query=pytest", headers=headers).json() == []


def test_cloud_api_security_and_error_handling():
    with pytest.raises(ValueError):
        cloud_app("http://insecure.example", "sb_publishable_test")
    with pytest.raises(ValueError):
        cloud_app("https://supabase.example", "service_role_secret")

    def upstream(request):
        token = request.headers["Authorization"].split()[1]
        if token == "anon":
            return httpx.Response(200, json={"id": str(uuid4()), "is_anonymous": True})
        if token == "down":
            return httpx.Response(503)
        return httpx.Response(401)

    app = cloud_app("https://supabase.example", "sb_publishable_test", transport=httpx.MockTransport(upstream))
    with TestClient(app) as client:
        r_anon = client.get("/api/v1/backup", headers={"Authorization": "Bearer anon"})
        assert r_anon.status_code == 403 and r_anon.json()["detail"] == "permanent_account_required"
        assert r_anon.headers.get("cache-control") == "no-store"

        r_bad = client.get("/api/v1/backup", headers={"Authorization": "Bearer bad"})
        assert r_bad.status_code == 401 and r_bad.json()["detail"] == "invalid_session"

        r_down = client.get("/api/v1/backup", headers={"Authorization": "Bearer down"})
        assert r_down.status_code == 503 and r_down.json()["detail"] == "cloud_unavailable"


def test_cloud_api_concurrent_patch_conflict_and_tombstone_profile(tmp_path):
    owner = str(uuid4())
    state = {"revision": 1, "backup": {"schema_version": "2.0", "records": []}}
    local = MemoryStore(tmp_path / "src.sqlite3")
    local.edit(str(uuid4()), edit("Portable item"))
    incoming = local.export().model_dump(mode="json")

    def upstream(request):
        if request.url.path == "/auth/v1/user":
            return httpx.Response(200, json={"id": owner, "is_anonymous": False})
        if request.method == "PATCH":
            # Simulate a concurrent writer advancing revision to 2 with different content.
            state["revision"] = 2
            state["backup"] = {"schema_version": "2.0", "records": []}
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[state])

    app = cloud_app("https://supabase.example", "sb_publishable_test", transport=httpx.MockTransport(upstream))
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer valid"}
        res = client.put("/api/v1/backup", headers=headers, json={"expected_revision": 1, "backup": incoming})
        assert res.status_code == 409 and res.json()["detail"] == "stale_backup_revision"


def test_cloud_api_rejects_non_portable_and_duplicate_backup_records(tmp_path):
    owner = str(uuid4())

    def upstream(request):
        if request.url.path == "/auth/v1/user":
            return httpx.Response(200, json={"id": owner, "is_anonymous": False})
        return httpx.Response(200, json=[])

    local = MemoryStore(tmp_path / "local.sqlite3")
    local_rec = local.edit(str(uuid4()), edit("Local only", portable=False)).model_dump(mode="json")
    port_rec = local.edit(str(uuid4()), edit("Portable", portable=True)).model_dump(mode="json")
    app = cloud_app("https://supabase.example", "sb_publishable_test", transport=httpx.MockTransport(upstream))
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer valid"}
        r_local = client.put("/api/v1/backup", headers=headers,
                             json={"expected_revision": 0, "backup": {"schema_version": "2.0", "records": [local_rec]}})
        assert r_local.status_code == 422
        r_dup = client.put("/api/v1/backup", headers=headers,
                           json={"expected_revision": 0, "backup": {"schema_version": "2.0", "records": [port_rec, port_rec]}})
        assert r_dup.status_code == 422

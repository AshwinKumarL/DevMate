"""Account-scoped backups using Supabase Auth and PostgreSQL RLS."""
import os
from datetime import datetime, timezone
from uuid import UUID

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field, ValidationError

from backend.memory import digest
from shared.contracts.memory import Backup, MemoryModel, MemoryRecord, MemoryValue, Pet, PET_ID

TABLE = "/rest/v1/devmate_backups"
MAX_REVISION = 2147483646


class BackupWrite(MemoryModel):
    expected_revision: int = Field(ge=0, le=MAX_REVISION)
    backup: Backup


class ProfileWrite(MemoryModel):
    expected_revision: int = Field(ge=0, le=MAX_REVISION)
    profile: Pet
    use_in_context: bool = False


class Snapshot(MemoryModel):
    revision: int = Field(ge=0)
    backup: Backup


def create_app(endpoint=None, public_key=None, *, transport=None):
    endpoint = endpoint or os.getenv("DEVMATE_SUPABASE_URL", "")
    public_key = public_key or os.getenv("DEVMATE_SUPABASE_PUBLIC_KEY", "")
    url = httpx.URL(endpoint)
    if (url.scheme != "https" or not url.host or url.userinfo or url.path != "/"
            or url.query or url.fragment or not public_key):
        raise ValueError("Configure the Supabase HTTPS origin and publishable key")
    if not public_key.startswith("sb_publishable_"):
        raise ValueError("Use a Supabase publishable key")
    app = FastAPI()
    bearer = HTTPBearer(auto_error=False)

    @app.middleware("http")
    async def disable_account_response_caching(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    async def request(token, method, route, **kwargs):
        try:
            async with httpx.AsyncClient(base_url=url, transport=transport, timeout=10,
                                         follow_redirects=False) as client:
                return await client.request(method, route, headers={
                    "apikey": public_key, "Authorization": f"Bearer {token}",
                    "Prefer": "return=representation",
                }, **kwargs)
        except httpx.HTTPError as exc:
            raise HTTPException(503, "cloud_unavailable") from exc

    async def identity(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if credentials is None or len(credentials.credentials) > 8192:
            raise HTTPException(401, "sign_in_required")
        token = credentials.credentials
        response = await request(token, "GET", "/auth/v1/user")
        if response.status_code >= 500:
            raise HTTPException(503, "cloud_unavailable")
        if response.status_code != 200:
            raise HTTPException(401, "invalid_session")
        try:
            user = response.json()
            if user.get("is_anonymous"):
                raise HTTPException(403, "permanent_account_required")
            return token, str(UUID(user["id"]))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise HTTPException(502, "invalid_auth_response") from exc

    def snapshot(response) -> Snapshot:
        if response.status_code in {401, 403}:
            raise HTTPException(401, "invalid_session")
        if not response.is_success:
            raise HTTPException(503, "backup_store_unavailable")
        try:
            rows = response.json()
            if not isinstance(rows, list) or len(rows) > 1:
                raise ValueError()
            if not rows:
                return Snapshot(revision=0, backup=Backup(records=[]))
            return Snapshot(revision=rows[0]["revision"], backup=rows[0]["backup"])
        except (ValueError, TypeError, KeyError) as exc:
            raise HTTPException(502, "invalid_backup_from_store") from exc

    async def read(token, owner):
        return snapshot(await request(token, "GET", TABLE, params={
            "owner": f"eq.{owner}", "select": "revision,backup",
        }))

    async def write(token, owner, current, desired, revision):
        if current.backup == desired and current.revision in {revision, revision + 1}:
            return current
        if current.revision != revision:
            raise HTTPException(409, "stale_backup_revision")
        serialized = desired.model_dump(mode="json")
        if len(desired.model_dump_json().encode("utf-8")) > 2_000_000:
            raise HTTPException(413, "backup_too_large")
        data = {"revision": revision + 1, "backup": serialized}
        if revision == 0:
            response = await request(token, "POST", TABLE, json={**data, "owner": owner})
        else:
            response = await request(token, "PATCH", TABLE, json=data, params={
                "owner": f"eq.{owner}", "revision": f"eq.{revision}",
            })
        if response.status_code != 409:
            saved = snapshot(response)
            if saved.revision:
                return saved
        # An identical retry can safely return the already committed state.
        latest = await read(token, owner)
        if latest.revision == revision + 1 and latest.backup == desired:
            return latest
        raise HTTPException(409, "stale_backup_revision")

    @app.get("/api/v1/backup")
    async def backup(account=Depends(identity)) -> Snapshot:
        return await read(*account)

    @app.put("/api/v1/backup")
    async def save(body: BackupWrite, account=Depends(identity)) -> Snapshot:
        return await write(*account, await read(*account), body.backup, body.expected_revision)

    @app.put("/api/v1/profile")
    async def profile(body: ProfileWrite, account=Depends(identity)) -> Snapshot:
        current = await read(*account)
        previous = next((item for item in current.backup.records if item.id == PET_ID), None)
        value = MemoryValue(category="pet", value=body.profile, portable=True,
                            use_in_context=body.use_in_context)
        if previous and previous.record == value:
            if current.revision in {body.expected_revision, body.expected_revision + 1}:
                return current
        if current.revision != body.expected_revision:
            raise HTTPException(409, "stale_backup_revision")
        try:
            record = MemoryRecord(id=PET_ID, revision=previous.revision + 1 if previous else 1,
                                  previous_digest=digest(previous) if previous else None,
                                  updated_at=datetime.now(timezone.utc).isoformat(),
                                  portable=True, record=value)
            records = [item for item in current.backup.records if item.id != PET_ID]
            desired = Backup(records=[*records, record])
        except ValidationError as exc:
            raise HTTPException(409, "profile_capacity") from exc
        return await write(*account, current, desired, body.expected_revision)

    return app

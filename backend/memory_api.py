from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import ValidationError

from backend.memory import MemoryConflict, MemoryStore
from shared.contracts.memory import Backup, MemoryEdit, MemoryRecord


def memory_router(store: MemoryStore, dependencies) -> APIRouter:
    router = APIRouter(prefix="/api/v2/memory", dependencies=dependencies)

    @router.get("/records")
    def records(query: str | None = Query(default=None, max_length=300)) -> list[MemoryRecord]:
        return store.records() if query is None else store.search(query)

    @router.put("/records/{record_id}")
    def save(record_id: UUID, edit: MemoryEdit) -> MemoryRecord:
        try:
            return store.edit(str(record_id), edit)
        except MemoryConflict as exc:
            raise HTTPException(404 if str(exc) == "unknown_memory" else 409, str(exc)) from exc
        except ValidationError as exc:
            raise HTTPException(422, "invalid_memory_record") from exc

    @router.get("/export")
    def export() -> Backup:
        return store.export()

    @router.post("/restore")
    def restore(backup: Backup):
        try:
            return {"applied": store.restore(backup)}
        except MemoryConflict as exc:
            raise HTTPException(409, str(exc)) from exc

    return router

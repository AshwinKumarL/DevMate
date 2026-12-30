"""Local SQLite storage. Writes only occur after an explicit user request."""
import hashlib
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from shared.contracts.memory import Backup, MemoryEdit, MemoryRecord, PET_ID

MAX_RECORDS = 256


class MemoryConflict(ValueError):
    pass


def digest(record: MemoryRecord) -> str:
    return hashlib.sha256(record.model_dump_json().encode()).hexdigest()


class MemoryStore:
    def __init__(self, path: Path | None = None):
        default = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DevMate" / "memory.sqlite3"
        self.path = Path(path or os.environ.get("DEVMATE_MEMORY_DB", default))

    @contextmanager
    def connect(self, *, write=False):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=3)
        try:
            schema = db.execute("PRAGMA user_version").fetchone()[0]
            if schema > 1:
                raise MemoryConflict("unsupported_database_version")
            if schema == 0:
                db.executescript("""
                    BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, body TEXT NOT NULL);
                    CREATE VIRTUAL TABLE IF NOT EXISTS memory_search USING fts5(id UNINDEXED, text);
                    PRAGMA user_version = 1;
                    COMMIT;
                """)
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _get(db, record_id):
        row = db.execute("SELECT body FROM records WHERE id = ?", (record_id,)).fetchone()
        return MemoryRecord.model_validate_json(row[0]) if row else None

    @staticmethod
    def _save(db, record):
        db.execute("INSERT OR REPLACE INTO records VALUES (?, ?)", (record.id, record.model_dump_json()))
        db.execute("DELETE FROM memory_search WHERE id = ?", (record.id,))
        if record.record and isinstance(record.record.value, str):
            db.execute("INSERT INTO memory_search VALUES (?, ?)", (record.id, record.record.value))

    def edit(self, record_id: str, edit: MemoryEdit) -> MemoryRecord:
        with self.connect(write=True) as db:
            current = self._get(db, record_id)
            if edit.expected_revision != (current.revision if current else 0):
                raise MemoryConflict("stale_memory_revision")
            if edit.record is None and current is None:
                raise MemoryConflict("unknown_memory")
            if current is None and db.execute("SELECT count(*) FROM records").fetchone()[0] >= MAX_RECORDS:
                raise MemoryConflict("memory_capacity")
            if current and current.record == edit.record:
                return current
            record = MemoryRecord(
                id=record_id, revision=edit.expected_revision + 1,
                updated_at=datetime.now(timezone.utc).isoformat(),
                previous_digest=digest(current) if current else None,
                portable=edit.record.portable if edit.record else current.portable,
                record=edit.record,
            )
            self._save(db, record)
            return record

    def records(self) -> list[MemoryRecord]:
        with self.connect() as db:
            rows = db.execute("SELECT body FROM records ORDER BY id").fetchall()
            return [MemoryRecord.model_validate_json(row[0]) for row in rows]

    def search(self, query: str, *, for_context=False, limit=20) -> list[MemoryRecord]:
        words = list(dict.fromkeys(re.findall(r"[^\W_]+", query[:4096].casefold())))[:24]
        if not words:
            return []
        term = " OR ".join(f'"{word}"' for word in words)
        with self.connect() as db:
            rows = db.execute("""
                SELECT records.body FROM memory_search JOIN records USING (id)
                WHERE memory_search MATCH ? ORDER BY rank, records.id LIMIT ?
            """, (term, MAX_RECORDS)).fetchall()
        records = [MemoryRecord.model_validate_json(row[0]) for row in rows]
        return [
            record for record in records
            if record.record is not None and (not for_context or record.record.use_in_context)
        ][:limit]

    def context(self, message: str) -> dict:
        if not self.path.exists():
            return {}
        with self.connect() as db:
            pet = self._get(db, PET_ID)
        data = {}
        if pet and pet.record and pet.record.use_in_context:
            data["pet_style"] = pet.record.value.model_dump(exclude={"schema_version"})
        matches = self.search(message, for_context=True, limit=4)
        if matches:
            data["memories"] = [
                {"category": match.record.category, "value": match.record.value[:500]}
                for match in matches
            ]
        return data

    def export(self) -> Backup:
        return Backup(records=[record for record in self.records() if record.portable])

    def restore(self, backup: Backup) -> int:
        with self.connect(write=True) as db:
            changes = []
            new_records = 0
            for incoming in backup.records:
                current = self._get(db, incoming.id)
                if current is None:
                    new_records += 1
                elif current == incoming or (current.portable and incoming.revision < current.revision):
                    continue
                elif (not current.portable or incoming.revision != current.revision + 1
                      or incoming.previous_digest != digest(current)):
                    raise MemoryConflict(f"restore_conflict:{incoming.id}")
                changes.append(incoming)
            if db.execute("SELECT count(*) FROM records").fetchone()[0] + new_records > MAX_RECORDS:
                raise MemoryConflict("memory_capacity")
            for record in changes:
                self._save(db, record)
            return len(changes)

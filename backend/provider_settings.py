"""Windows account-protected provider credentials."""
import ctypes
import json
from ctypes import wintypes
from pathlib import Path

from backend.memory import MemoryStore

PROVIDERS = {
    "openai": ("https://api.openai.com/v1/responses", "responses"),
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "chat_completions"),
}


def protect(data: bytes, *, decrypt=False) -> bytes:
    if not hasattr(ctypes, "windll"):
        raise RuntimeError("Windows credential protection is unavailable")

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_byte))]

    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    result = Blob()
    crypt = ctypes.windll.crypt32
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise RuntimeError("Windows credential protection failed")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(result.data)


class ProviderSettings:
    def __init__(self, store: MemoryStore):
        self.store = store

    def schema(self, db):
        db.execute("""CREATE TABLE IF NOT EXISTS llm_providers (
            id TEXT PRIMARY KEY, provider TEXT NOT NULL, model TEXT NOT NULL,
            secret BLOB NOT NULL, position INTEGER NOT NULL
        )""")

    def list(self, *, secrets=False):
        with self.store.connect() as db:
            self.schema(db)
            rows = db.execute(
                "SELECT id, provider, model, secret FROM llm_providers ORDER BY position, id"
            ).fetchall()
        return [
            {"id": id_, "provider": provider, "model": model,
             **({"key": protect(secret, decrypt=True).decode()} if secrets else {})}
            for id_, provider, model, secret in rows
        ]

    def add(self, id_, provider, model, key):
        if provider not in PROVIDERS:
            raise ValueError("unsupported_provider")
        encrypted = protect(key.encode())
        with self.store.connect(write=True) as db:
            self.schema(db)
            position = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM llm_providers").fetchone()[0]
            db.execute("INSERT INTO llm_providers VALUES (?, ?, ?, ?, ?)",
                       (id_, provider, model, encrypted, position))

    def delete(self, id_):
        with self.store.connect(write=True) as db:
            self.schema(db)
            return db.execute("DELETE FROM llm_providers WHERE id = ?", (id_,)).rowcount > 0

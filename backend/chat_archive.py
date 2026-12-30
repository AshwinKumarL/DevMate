"""Local archive of regular desktop conversations."""
from backend.memory import MemoryStore


class ChatArchive:
    def __init__(self, store: MemoryStore):
        self.store = store

    def _schema(self, db):
        db.execute("""CREATE TABLE IF NOT EXISTS desktop_chat_messages (
            thread_id TEXT NOT NULL, message_id TEXT NOT NULL, body TEXT NOT NULL,
            created_at TEXT NOT NULL, PRIMARY KEY (thread_id, message_id)
        )""")

    def save(self, thread_id, messages):
        with self.store.connect(write=True) as db:
            self._schema(db)
            db.executemany(
                "INSERT OR IGNORE INTO desktop_chat_messages VALUES (?, ?, ?, ?)",
                [(thread_id, message.id, message.model_dump_json(), message.createdAt)
                 for message in messages],
            )

    def threads(self):
        import json

        with self.store.connect() as db:
            self._schema(db)
            rows = db.execute(
                "SELECT thread_id, body FROM desktop_chat_messages ORDER BY created_at, rowid"
            ).fetchall()
        threads = {}
        for thread_id, body in rows:
            threads.setdefault(thread_id, []).append(json.loads(body))
        return [{"id": key, "messages": value} for key, value in reversed(threads.items())]

    def delete(self, thread_id):
        with self.store.connect(write=True) as db:
            self._schema(db)
            db.execute("DELETE FROM desktop_chat_messages WHERE thread_id = ?", (thread_id,))

    def relevant(self, query, exclude_thread):
        import json
        import re

        words = list(dict.fromkeys(re.findall(r"[a-zA-Z0-9]{4,}", query.lower())))[:8]
        if not words:
            return []
        with self.store.connect() as db:
            self._schema(db)
            conditions = " OR ".join("lower(body) LIKE ?" for _ in words)
            rows = db.execute(
                f"SELECT body FROM desktop_chat_messages WHERE ({conditions}) "
                "ORDER BY created_at DESC LIMIT 6",
                [f"%{word}%" for word in words],
            ).fetchall()
        return [{"role": item["role"], "content": item["content"][:1200]}
                for row in rows if (item := json.loads(row[0]))["role"] in {"user", "assistant"}]

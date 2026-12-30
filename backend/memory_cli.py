"""Manage local memory and move eligible records between installations."""
import argparse
import sys
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import ValidationError

from backend.memory import MemoryConflict, MemoryStore
from shared.contracts.memory import Backup, MemoryEdit, MemoryValue, PET_ID, Pet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("search").add_argument("query")
    commands.add_parser("export").add_argument("file", type=Path)
    commands.add_parser("restore").add_argument("file", type=Path)
    delete = commands.add_parser("delete")
    delete.add_argument("id", type=UUID)
    delete.add_argument("--revision", type=int, required=True)
    remember = commands.add_parser("remember")
    remember.add_argument("category", choices=("preference", "project", "workflow"))
    remember.add_argument("value")
    remember.add_argument("--id", type=UUID)
    remember.add_argument("--revision", type=int, default=0)
    pet = commands.add_parser("pet")
    for field in ("name", "personality", "tone"):
        pet.add_argument(field)
    pet.add_argument("--mood", default="neutral")
    pet.add_argument("--revision", type=int, default=0)
    for command in (remember, pet):
        command.add_argument("--portable", action="store_true")
        command.add_argument("--use-in-context", action="store_true")
    args = parser.parse_args()
    store = MemoryStore()
    try:
        if args.command in {"list", "search"}:
            records = store.records() if args.command == "list" else store.search(args.query)
            for record in records:
                print(record.model_dump_json())
        elif args.command == "export":
            data = store.export().model_dump_json(indent=2)
            with args.file.open("x", encoding="utf-8") as output:
                output.write(data)
        elif args.command == "restore":
            with args.file.open("rb") as source:
                data = source.read(2000001)
            if len(data) > 2000000:
                raise MemoryConflict("backup_too_large")
            print(f"Applied {store.restore(Backup.model_validate_json(data))} records.")
        elif args.command == "delete":
            print(store.edit(str(args.id), MemoryEdit(expected_revision=args.revision)).model_dump_json())
        else:
            if args.command == "pet":
                record_id = PET_ID
                value = Pet(name=args.name, personality=args.personality, tone=args.tone, mood=args.mood)
                category = "pet"
            else:
                record_id = str(args.id or uuid4())
                value, category = args.value, args.category
            record = MemoryValue(category=category, value=value, portable=args.portable,
                                 use_in_context=args.use_in_context)
            print(store.edit(record_id, MemoryEdit(expected_revision=args.revision,
                                                  record=record)).model_dump_json())
    except (MemoryConflict, OSError, ValidationError) as exc:
        print(str(exc) if isinstance(exc, (MemoryConflict, OSError)) else "Invalid memory record.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

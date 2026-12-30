"""Versioned local personalization and portable backup records."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Category = Literal["pet", "preference", "project", "workflow"]
PET_ID = "00000000-0000-4000-8000-000000000001"


class MemoryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["2.0"] = "2.0"


class Pet(MemoryModel):
    name: Annotated[Text, Field(max_length=60)]
    personality: Annotated[Text, Field(max_length=160)]
    tone: Annotated[Text, Field(max_length=100)]
    mood: Annotated[Text, Field(max_length=100)] = "neutral"


class MemoryValue(MemoryModel):
    category: Category
    value: Text | Pet
    portable: bool = False
    use_in_context: bool = False

    @model_validator(mode="after")
    def match_category(self):
        if (self.category == "pet") != isinstance(self.value, Pet):
            raise ValueError("pet records require a pet profile")
        return self


class MemoryEdit(MemoryModel):
    expected_revision: int = Field(ge=0, lt=2147483647)
    record: MemoryValue | None = None


class MemoryRecord(MemoryModel):
    id: str
    revision: int = Field(gt=0, le=2147483647)
    updated_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?\+00:00$")
    previous_digest: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    provenance: Literal["explicit_user"] = "explicit_user"
    portable: bool
    record: MemoryValue | None

    @model_validator(mode="after")
    def validate_record(self):
        if str(UUID(self.id)) != self.id:
            raise ValueError("record ID must be a canonical UUID")
        if (self.revision == 1) != (self.previous_digest is None):
            raise ValueError("invalid revision ancestry")
        if self.record is not None and (
            self.portable != self.record.portable
            or (self.id == PET_ID) != (self.record.category == "pet")
        ):
            raise ValueError("record metadata mismatch")
        return self


class Backup(MemoryModel):
    records: list[MemoryRecord] = Field(max_length=256)

    @model_validator(mode="after")
    def portable_unique_records(self):
        if any(not record.portable for record in self.records):
            raise ValueError("backup includes a local-only record")
        if len({record.id for record in self.records}) != len(self.records):
            raise ValueError("duplicate record ID")
        return self

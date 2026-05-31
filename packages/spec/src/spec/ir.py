from __future__ import annotations

import json
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class LoadMode(str, Enum):
    full = "full"
    incremental = "incremental"
    cdc = "cdc"


class Severity(str, Enum):
    warn = "warn"
    quarantine = "quarantine"
    fail = "fail"


class Classification(str, Enum):
    pii = "PII"
    phi = "PHI"
    cui = "CUI"
    public = "PUBLIC"
    internal = "INTERNAL"
    review_required = "REVIEW_REQUIRED"


class DQCheck(str, Enum):
    not_null = "not_null"
    unique = "unique"
    accepted_values = "accepted_values"
    min_value = "min_value"
    max_value = "max_value"
    row_count_gt = "row_count_gt"
    referential_integrity = "referential_integrity"


class FieldDef(BaseModel):
    name: str
    data_type: str
    nullable: bool = True
    classification: Classification = Classification.internal
    description: Optional[str] = None

    @field_validator("name")
    @classmethod
    def name_nonempty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("field name must not be empty")
        return v.strip()


class SourceDef(BaseModel):
    adapter: str
    connection_ref: str
    schema_name: str = "public"
    table: str
    load_mode: LoadMode = LoadMode.full
    primary_key: list[str] = Field(default_factory=list)
    watermark_column: Optional[str] = None

    @model_validator(mode="after")
    def incremental_needs_watermark(self) -> "SourceDef":
        if self.load_mode == LoadMode.incremental and not self.watermark_column:
            raise ValueError("incremental load mode requires watermark_column")
        return self


class BronzeDef(BaseModel):
    table: str
    schema_evolution: str = "additive"
    partition_by: list[str] = Field(default_factory=list)

    @field_validator("schema_evolution")
    @classmethod
    def valid_evolution(cls, v: str) -> str:
        allowed = {"additive", "strict", "none"}
        if v not in allowed:
            raise ValueError(f"schema_evolution must be one of {allowed}")
        return v


class ModelDef(BaseModel):
    name: str
    description: Optional[str] = None
    sql: str
    fields: list[FieldDef] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)

    @field_validator("sql")
    @classmethod
    def sql_nonempty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("model sql must not be empty")
        return v.strip()


class DQRule(BaseModel):
    name: str
    model: str
    field: Optional[str] = None
    check: DQCheck
    params: dict[str, Any] = Field(default_factory=dict)
    severity: Severity = Severity.warn

    @model_validator(mode="after")
    def field_checks_need_field(self) -> "DQRule":
        field_level = {DQCheck.not_null, DQCheck.unique, DQCheck.accepted_values,
                       DQCheck.min_value, DQCheck.max_value}
        if self.check in field_level and not self.field:
            raise ValueError(f"check '{self.check}' requires a field name")
        return self


class PipelineSpec(BaseModel):
    version: str = "0.1.0"
    name: str
    description: Optional[str] = None
    source: SourceDef
    bronze: BronzeDef
    models: list[ModelDef] = Field(default_factory=list)
    dq_rules: list[DQRule] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def name_nonempty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("pipeline name must not be empty")
        return v.strip()

    def json_schema(self) -> dict:
        return self.model_json_schema()

    @classmethod
    def from_json_file(cls, path: str) -> "PipelineSpec":
        with open(path) as f:
            return cls(**json.load(f))

    def to_json_file(self, path: str) -> None:
        with open(path, "w") as f:
            f.write(self.model_dump_json(indent=2))

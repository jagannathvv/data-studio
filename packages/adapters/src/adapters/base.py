from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Generator

from spec.ir import LoadMode


@dataclass
class SourceCapabilities:
    cdc: bool = False
    incremental: bool = False
    schema_evolution: bool = False
    streaming: bool = False


@dataclass
class FieldProfile:
    name: str
    data_type: str
    nullable: bool
    row_count: int
    null_count: int
    distinct_count: int
    sample_values: list[Any] = field(default_factory=list)
    candidate_pii: bool = False
    candidate_cui: bool = False


@dataclass
class SourceProfile:
    adapter: str
    schema_name: str
    table: str
    row_count: int
    fields: list[FieldProfile] = field(default_factory=list)


class BaseAdapter(ABC):
    @abstractmethod
    def capabilities(self) -> SourceCapabilities: ...

    @abstractmethod
    def discover(self, table: str, schema: str = "public") -> SourceProfile: ...

    @abstractmethod
    def extract(
        self, table: str, mode: LoadMode, schema: str = "public", **kwargs: Any
    ) -> Generator[dict[str, Any], None, None]: ...

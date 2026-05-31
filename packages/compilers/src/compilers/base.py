from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from spec.ir import PipelineSpec


@dataclass
class TargetCapabilities:
    streaming_ingest: bool = False
    incremental_transform: bool = False
    declarative_dq: bool = False
    column_masking: bool = False
    lineage: bool = False
    cdc: bool = False


@dataclass
class CompiledArtifacts:
    target: str
    ddl: list[str] = field(default_factory=list)
    transforms: list[str] = field(default_factory=list)
    dq_checks: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class BaseCompiler(ABC):
    @abstractmethod
    def capabilities(self) -> TargetCapabilities: ...

    @abstractmethod
    def compile(self, spec: PipelineSpec) -> CompiledArtifacts: ...

    @abstractmethod
    def deploy(self, artifacts: CompiledArtifacts, env: dict[str, str]) -> None: ...

    @abstractmethod
    def run(self) -> dict[str, Any]: ...

    @abstractmethod
    def status(self) -> dict[str, Any]: ...

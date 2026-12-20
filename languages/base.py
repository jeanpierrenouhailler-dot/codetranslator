"""Common contract for pluggable CodeTranslator language adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.ir.schema import IRModule
from engine.validation import ValidationReport


class AdapterStatus(str, Enum):
    """Explicit maturity level — never mark supported without passing conformance tests."""

    PLANNED = "planned"
    EXPERIMENTAL = "experimental"
    CONFORMANT = "conformant"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class AdapterCapabilities:
    """Explicit capability declaration for a language connector."""

    detection: bool = False
    syntax_analysis: bool = False
    semantic_analysis: bool = False
    to_ir: bool = False
    from_ir: bool = False
    validation: bool = False

    def to_dict(self) -> dict[str, bool]:
        return {
            "detection": self.detection,
            "syntax_analysis": self.syntax_analysis,
            "semantic_analysis": self.semantic_analysis,
            "to_ir": self.to_ir,
            "from_ir": self.from_ir,
            "validation": self.validation,
        }


@dataclass(frozen=True)
class AdapterDescriptor:
    """Serializable metadata describing a registered adapter."""

    language_id: str
    display_name: str
    version: str
    status: AdapterStatus
    file_extensions: tuple[str, ...]
    capabilities: AdapterCapabilities
    external_dependencies: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    conformance_verified: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "language_id": self.language_id,
            "display_name": self.display_name,
            "version": self.version,
            "status": self.status.value,
            "file_extensions": list(self.file_extensions),
            "capabilities": self.capabilities.to_dict(),
            "external_dependencies": list(self.external_dependencies),
            "limitations": list(self.limitations),
            "conformance_verified": self.conformance_verified,
            "metadata": dict(self.metadata),
        }


class LanguageAdapter(ABC):
    """Abstract base class every language connector must implement."""

    @property
    @abstractmethod
    def language_id(self) -> str:
        """Canonical lowercase identifier (e.g., 'python', 'typescript')."""

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human-readable language name."""

    @property
    @abstractmethod
    def version(self) -> str:
        """Connector semantic version."""

    @property
    @abstractmethod
    def status(self) -> AdapterStatus:
        """Maturity status (never 'conformant' without conformance suite proof)."""

    @property
    @abstractmethod
    def file_extensions(self) -> tuple[str, ...]:
        """Associated file extensions including leading dot."""

    @property
    @abstractmethod
    def capabilities(self) -> AdapterCapabilities:
        """Declared supported operations."""

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ()

    @property
    def limitations(self) -> tuple[str, ...]:
        return ()

    @property
    def conformance_verified(self) -> bool:
        return False

    def describe(self) -> AdapterDescriptor:
        return AdapterDescriptor(
            language_id=self.language_id,
            display_name=self.display_name,
            version=self.version,
            status=self.status,
            file_extensions=self.file_extensions,
            capabilities=self.capabilities,
            external_dependencies=self.external_dependencies,
            limitations=self.limitations,
            conformance_verified=self.conformance_verified,
        )

    @abstractmethod
    def detect(self, file_path: str, content: str) -> float:
        """Return confidence score in [0.0, 1.0] that the source belongs to this language."""

    @abstractmethod
    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        """Parse syntax without executing user code."""

    @abstractmethod
    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        """Enrich or validate semantic references on an IRModule."""

    @abstractmethod
    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        """Convert source code into a versioned IRModule."""

    def outline(self, file_path: str, content: str) -> ModuleOutline | None:
        """Extract imports and symbols, even from files that cannot be translated."""
        return None

    @abstractmethod
    def generate_from_ir(self, module: IRModule) -> str:
        """Generate target source code from a validated IRModule."""

    @abstractmethod
    def validate(self, file_path: str, content: str) -> ValidationReport:
        """Validate generated code syntax/structure."""

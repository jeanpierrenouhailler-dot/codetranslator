"""Language connector registry and source-to-target compatibility matrix."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from engine.diagnostics.errors import AdapterNotFoundError

from .base import AdapterDescriptor, AdapterStatus, LanguageAdapter


@dataclass(frozen=True)
class CompatibilityEntry:
    """Explicit compatibility status for a directed (source -> target) pair."""

    source: str
    target: str
    status: str  # unavailable | experimental | conformant
    conformance_tests_passed: bool
    notes: str = ""
    verification: dict[str, Any] | None = None  # recorded results of the conformance suite

    def to_dict(self) -> dict[str, Any]:
        data = {
            "source": self.source,
            "target": self.target,
            "status": self.status,
            "conformance_tests_passed": self.conformance_tests_passed,
            "notes": self.notes,
        }
        if self.verification is not None:
            data["verification"] = self.verification
        return data


# Directions with a translator. Any other pair is unavailable, even when both adapters exist:
# a generator is only trusted for the sources its conformance catalogue covers.
TRANSLATION_PAIRS = frozenset({
    ("python", "typescript"), ("typescript", "python"), ("python", "javascript"), ("python", "java"), ("python", "cpp"), ("javascript", "typescript"),
    ("c", "rust"), ("cpp", "rust"), ("ruby", "python"), ("perl", "python"), ("java", "kotlin"),
    ("php", "python"), ("r", "python"), ("matlab", "python"), ("csharp", "java"), ("python", "rust"),
    ("java", "python"), ("csharp", "python"),
})


class CompatibilityMatrix:
    """Directed compatibility matrix between registered source and target adapters."""

    def __init__(self, entries: list[CompatibilityEntry]) -> None:
        self._entries = {
            (entry.source, entry.target): entry for entry in entries
        }

    def get_entry(self, source: str, target: str) -> CompatibilityEntry | None:
        return self._entries.get((source, target))

    def to_list(self) -> list[dict[str, Any]]:
        return [entry.to_dict() for entry in self._entries.values()]


class LanguageRegistry:
    """Registry allowing adapters to plug in without editing engine core."""

    def __init__(self) -> None:
        self._adapters: dict[str, LanguageAdapter] = {}

    def register(self, adapter: LanguageAdapter) -> None:
        """Register an adapter, enforcing honest conformance status."""
        if adapter.status == AdapterStatus.CONFORMANT and not adapter.conformance_verified:
            raise ValueError(
                f"Adapter '{adapter.language_id}' cannot be declared 'conformant' "
                "without passing conformance tests."
            )
        self._adapters[adapter.language_id] = adapter

    def get(self, language_id: str) -> LanguageAdapter:
        adapter = self._adapters.get(language_id)
        if adapter is None:
            raise AdapterNotFoundError(language_id)
        return adapter

    def get_or_none(self, language_id: str) -> LanguageAdapter | None:
        return self._adapters.get(language_id)

    def list_adapters(self) -> list[AdapterDescriptor]:
        return [adapter.describe() for adapter in self._adapters.values()]

    def detect_language(self, file_path: str, content: str) -> tuple[str | None, float]:
        best_id: str | None = None
        best_score = 0.0
        for adapter in self._adapters.values():
            if not adapter.capabilities.detection:
                continue
            score = adapter.detect(file_path, content)
            if score > best_score:
                best_score = score
                best_id = adapter.language_id
        return best_id, best_score

    def compatibility_matrix(self, with_verification: bool = False) -> CompatibilityMatrix:
        """`with_verification` adds the recorded results of the conformance suite (reads and hashes files)."""
        entries: list[CompatibilityEntry] = []
        ids = list(self._adapters.keys())
        for src_id in ids:
            src = self._adapters[src_id]
            for dst_id in ids:
                if src_id == dst_id:
                    continue
                dst = self._adapters[dst_id]
                if src.conformance_verified and dst.conformance_verified and src.capabilities.to_ir and dst.capabilities.from_ir:
                    status = "conformant"
                    notes = "Paire validée par la suite de conformité."
                    passed = True
                elif src.capabilities.to_ir and dst.capabilities.from_ir and (src_id, dst_id) in TRANSLATION_PAIRS:
                    status = "experimental"
                    notes = (
                        "Sous-ensemble défini par le catalogue de conformité : voir « verification » pour l'état "
                        "de chaque construction. Ne couvre pas tout le langage."
                    )
                    passed = False
                else:
                    status = "unavailable"
                    notes = "Non implémenté — aucun connecteur de traduction opérationnel."
                    passed = False
                verified = None
                if with_verification and status == "experimental":
                    from engine.conformance.matrix import verification

                    verified = verification(src_id, dst_id)
                    if verified is not None:
                        # `conformance_tests_passed` keeps its meaning: the whole language pair. It stays
                        # false; what the suite verified for a subset is in `verification`.
                        notes = f"{verified['label']}. {notes}"
                entries.append(
                    CompatibilityEntry(
                        source=src_id,
                        target=dst_id,
                        status=status,
                        conformance_tests_passed=passed,
                        notes=notes,
                        verification=verified,
                    )
                )
        return CompatibilityMatrix(entries)


def create_default_registry() -> LanguageRegistry:
    """Create the default registry: Python, TypeScript, JavaScript, Java, C++ and Rust (targets), C (source) and demo-exp."""
    from languages.c.adapter import CAdapter
    from languages.cpp.adapter import CppAdapter
    from languages.csharp.adapter import CSharpAdapter
    from languages.experimental_demo.adapter import ExperimentalDemoAdapter
    from languages.java.adapter import JavaAdapter
    from languages.kotlin.adapter import KotlinAdapter
    from languages.perl.adapter import PerlAdapter
    from languages.php.adapter import PhpAdapter
    from languages.javascript.adapter import JavaScriptAdapter
    from languages.matlab.adapter import MatlabAdapter
    from languages.python.adapter import PythonAdapter
    from languages.r.adapter import RAdapter
    from languages.ruby.adapter import RubyAdapter
    from languages.rust.adapter import RustAdapter
    from languages.typescript.adapter import TypeScriptAdapter

    registry = LanguageRegistry()
    registry.register(PythonAdapter())
    registry.register(TypeScriptAdapter())
    registry.register(JavaScriptAdapter())
    registry.register(JavaAdapter())
    registry.register(CppAdapter())
    registry.register(CAdapter())
    registry.register(RustAdapter())
    registry.register(RubyAdapter())
    registry.register(PerlAdapter())
    registry.register(PhpAdapter())
    registry.register(RAdapter())
    registry.register(MatlabAdapter())
    registry.register(KotlinAdapter())
    registry.register(CSharpAdapter())
    registry.register(ExperimentalDemoAdapter())
    return registry

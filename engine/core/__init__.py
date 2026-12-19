"""Core engine orchestrator with zero dependency on frontend or AI providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from engine.analysis import AnalysisRequest, AnalysisResult
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import CURRENT_IR_VERSION
from engine.translation import TranslationRequest, TranslationResult
from languages.registry import LanguageRegistry

ENGINE_VERSION = "0.1.0-phase0"


@dataclass(frozen=True)
class EngineCapabilities:
    """Explicitly reports what the engine currently supports."""

    engine_version: str
    ir_schema_version: str
    phase: str
    supports_syntax_analysis: bool
    supports_semantic_analysis: bool
    supports_translation_preview: bool
    supports_full_project_translation: bool
    supports_sandbox_execution: bool
    ai_required: bool
    registered_languages: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine_version": self.engine_version,
            "ir_schema_version": self.ir_schema_version,
            "phase": self.phase,
            "supports_syntax_analysis": self.supports_syntax_analysis,
            "supports_semantic_analysis": self.supports_semantic_analysis,
            "supports_translation_preview": self.supports_translation_preview,
            "supports_full_project_translation": self.supports_full_project_translation,
            "supports_sandbox_execution": self.supports_sandbox_execution,
            "ai_required": self.ai_required,
            "registered_languages": self.registered_languages,
        }


class TranslationEngine:
    """Orchestrates language adapters and IR contracts without requiring AI."""

    def __init__(self, registry: LanguageRegistry) -> None:
        self._registry = registry

    @property
    def registry(self) -> LanguageRegistry:
        return self._registry

    def get_capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(
            engine_version=ENGINE_VERSION,
            ir_schema_version=CURRENT_IR_VERSION,
            phase="Phase 0 — Architectural Foundations",
            supports_syntax_analysis=False,
            supports_semantic_analysis=False,
            supports_translation_preview=False,
            supports_full_project_translation=False,
            supports_sandbox_execution=False,
            ai_required=False,
            registered_languages=len(self._registry.list_adapters()),
        )

    def analyze(self, request: AnalysisRequest) -> AnalysisResult:
        adapter = self._registry.get_or_none(request.source_language)
        if adapter is None:
            return AnalysisResult(
                status="unavailable",
                source_language=request.source_language,
                file_path=request.file_path,
                message=f"Aucun connecteur enregistré pour le langage '{request.source_language}'.",
                diagnostics=(
                    Diagnostic(
                        code="ADAPTER_NOT_FOUND",
                        message=f"Connecteur introuvable : {request.source_language}",
                        severity=DiagnosticSeverity.WARNING,
                        source="engine",
                    ),
                ),
            )
        if not adapter.capabilities.syntax_analysis:
            return AnalysisResult(
                status="unavailable",
                source_language=request.source_language,
                file_path=request.file_path,
                message=(
                    f"L'analyse syntaxique n'est pas encore opérationnelle pour '{adapter.display_name}' "
                    "(statut : Phase 0)."
                ),
                diagnostics=(
                    Diagnostic(
                        code="CAPABILITY_UNAVAILABLE",
                        message=f"syntax_analysis indisponible sur {adapter.language_id}",
                        severity=DiagnosticSeverity.INFO,
                        source=adapter.language_id,
                    ),
                ),
            )
        return adapter.parse_to_ir(request.file_path, request.content)

    def preview_translation(self, request: TranslationRequest) -> TranslationResult:
        compat = self._registry.compatibility_matrix().get_entry(
            request.source_language, request.target_language
        )
        if compat is None or compat.status == "unavailable":
            return TranslationResult(
                status="unavailable",
                source_language=request.source_language,
                target_language=request.target_language,
                message=(
                    "La traduction entre "
                    f"'{request.source_language}' et '{request.target_language}' "
                    "n'est pas implémentée en Phase 0. Aucune traduction factice n'est générée."
                ),
                translated_code=None,
                ai_used=False,
                diagnostics=(
                    Diagnostic(
                        code="TRANSLATION_UNAVAILABLE",
                        message="Paire de langages non validée par les tests de conformité.",
                        severity=DiagnosticSeverity.INFO,
                        source="engine",
                    ),
                ),
            )
        return TranslationResult(
            status="not_implemented",
            source_language=request.source_language,
            target_language=request.target_language,
            message=compat.notes or "Connecteur expérimental uniquement.",
            translated_code=None,
            ai_used=False,
        )

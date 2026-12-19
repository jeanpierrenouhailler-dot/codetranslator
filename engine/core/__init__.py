"""Core engine orchestrator with zero dependency on frontend or AI providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from engine.analysis import AnalysisRequest, AnalysisResult
from engine.analysis.treesitter import get_tree_sitter_status
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import CURRENT_IR_VERSION
from engine.ir.validation import validate_module
from engine.translation import TranslationRequest, TranslationResult
from languages.registry import LanguageRegistry

ENGINE_VERSION = "0.2.0-phase1"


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
    tree_sitter: dict[str, Any]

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
            "tree_sitter": self.tree_sitter,
        }


class TranslationEngine:
    """Orchestrates language adapters and IR contracts without requiring AI."""

    def __init__(self, registry: LanguageRegistry) -> None:
        self._registry = registry

    @property
    def registry(self) -> LanguageRegistry:
        return self._registry

    def get_capabilities(self) -> EngineCapabilities:
        adapters = self._registry.list_adapters()
        has_to_ir = any(a.capabilities.to_ir for a in adapters)
        has_from_ir = any(a.capabilities.from_ir for a in adapters)
        return EngineCapabilities(
            engine_version=ENGINE_VERSION,
            ir_schema_version=CURRENT_IR_VERSION,
            phase="Phase 1 — Python ↔ TypeScript (sous-ensemble déterministe)",
            supports_syntax_analysis=has_to_ir,
            supports_semantic_analysis=False,
            supports_translation_preview=has_to_ir and has_from_ir,
            supports_full_project_translation=False,
            supports_sandbox_execution=False,
            ai_required=False,
            registered_languages=len(adapters),
            tree_sitter=get_tree_sitter_status().to_dict(),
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
                    f"L'analyse syntaxique n'est pas encore opérationnelle pour '{adapter.display_name}'."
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
        if request.source_language == request.target_language:
            return TranslationResult(
                status="error",
                source_language=request.source_language,
                target_language=request.target_language,
                message="Les langages source et cible doivent être différents.",
                blocked=True,
                diagnostics=(
                    Diagnostic(
                        code="SAME_LANGUAGE",
                        message="Source et cible identiques.",
                        severity=DiagnosticSeverity.ERROR,
                        source="engine",
                    ),
                ),
            )

        src = self._registry.get_or_none(request.source_language)
        dst = self._registry.get_or_none(request.target_language)
        compat = self._registry.compatibility_matrix().get_entry(
            request.source_language, request.target_language
        )

        if src is None or dst is None or compat is None or compat.status == "unavailable":
            return TranslationResult(
                status="unavailable",
                source_language=request.source_language,
                target_language=request.target_language,
                message=(
                    f"La traduction entre '{request.source_language}' et '{request.target_language}' "
                    "n'est pas disponible. Seul le couple Python ↔ TypeScript (sous-ensemble Phase 1) "
                    "est implémenté."
                ),
                translated_code=None,
                ai_used=False,
                diagnostics=(
                    Diagnostic(
                        code="TRANSLATION_UNAVAILABLE",
                        message="Paire de langages non prise en charge.",
                        severity=DiagnosticSeverity.INFO,
                        source="engine",
                    ),
                ),
            )

        # Step 1: Parse source -> IR
        analysis = src.parse_to_ir(request.file_path, request.content)
        parser_backend = str(analysis.metadata.get("parser_backend", "")) or None
        all_diags: list[Diagnostic] = list(analysis.diagnostics)

        if analysis.status == "error" or analysis.ir_module is None or analysis.metadata.get("blocked"):
            return TranslationResult(
                status="blocked",
                source_language=request.source_language,
                target_language=request.target_language,
                message=analysis.message,
                translated_code=None,
                diagnostics=tuple(all_diags),
                ai_used=False,
                blocked=True,
                parser_backend=parser_backend,
                ir_module=analysis.ir_module.to_dict() if analysis.ir_module else None,
            )

        # Step 2: Validate IR integrity
        ir_bag = validate_module(analysis.ir_module)
        all_diags.extend(ir_bag.items)
        if ir_bag.has_errors:
            return TranslationResult(
                status="blocked",
                source_language=request.source_language,
                target_language=request.target_language,
                message="La représentation intermédiaire IR générée est invalide.",
                translated_code=None,
                diagnostics=tuple(all_diags),
                ai_used=False,
                blocked=True,
                parser_backend=parser_backend,
                ir_module=analysis.ir_module.to_dict(),
            )

        # Step 3: Generate target code from IR
        gen_with_diags = getattr(dst, "generate_from_ir_with_diagnostics", None)
        if callable(gen_with_diags):
            translated_code, gen_diags = gen_with_diags(analysis.ir_module)
            all_diags.extend(gen_diags)
        else:
            translated_code = dst.generate_from_ir(analysis.ir_module)

        gen_errors = [d for d in all_diags if d.severity in (DiagnosticSeverity.ERROR, DiagnosticSeverity.FATAL)]
        if gen_errors:
            return TranslationResult(
                status="blocked",
                source_language=request.source_language,
                target_language=request.target_language,
                message="La génération de code cible a rencontré des constructions non prises en charge.",
                translated_code=None,
                diagnostics=tuple(all_diags),
                ai_used=False,
                blocked=True,
                parser_backend=parser_backend,
                ir_module=analysis.ir_module.to_dict(),
            )

        # Step 4: Validate generated target syntax / strict types (never executing code!)
        target_ext = dst.file_extensions[0] if dst.file_extensions else ".out"
        target_path = request.file_path.rsplit(".", 1)[0] + target_ext
        validation_report = dst.validate(target_path, translated_code)
        all_diags.extend(validation_report.diagnostics)

        warnings = tuple(d.message for d in all_diags if d.severity == DiagnosticSeverity.WARNING)
        final_status = "completed" if validation_report.syntax_valid is not False else "error"
        message = (
            f"Traduction {request.source_language} → {request.target_language} effectuée via IR v{CURRENT_IR_VERSION} "
            f"(validation cible : {validation_report.status})."
        )
        return TranslationResult(
            status=final_status,
            source_language=request.source_language,
            target_language=request.target_language,
            message=message,
            translated_code=translated_code,
            diagnostics=tuple(all_diags),
            ai_used=False,
            warnings=warnings,
            blocked=False,
            parser_backend=parser_backend,
            ir_module=analysis.ir_module.to_dict(),
            validation=validation_report.to_dict(),
        )

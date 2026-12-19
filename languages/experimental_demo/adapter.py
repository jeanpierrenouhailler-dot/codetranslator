"""Experimental Phase 0 demonstration connector (NOT a real translator)."""

from __future__ import annotations

from engine.analysis import AnalysisResult
from engine.diagnostics.errors import AdapterUnavailableError
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter


class ExperimentalDemoAdapter(LanguageAdapter):
    """Minimal experimental connector used solely to test the registry contract.

    IMPORTANT: This adapter does NOT translate code and is NOT conformant for any
    production language. It only implements file extension detection and explicit
    unavailability responses.
    """

    @property
    def language_id(self) -> str:
        return "demo-exp"

    @property
    def display_name(self) -> str:
        return "Connecteur de démonstration (expérimental)"

    @property
    def version(self) -> str:
        return "0.1.0-exp"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".ctdemo",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            detection=True,
            syntax_analysis=False,
            semantic_analysis=False,
            to_ir=False,
            from_ir=False,
            validation=False,
        )

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("tree-sitter (prévu en Phase 1)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Connecteur strictement expérimental destiné à vérifier le contrat de registre.",
            "Aucune analyse syntaxique, conversion IR ou génération de code n'est implémentée.",
            "Ne doit jamais être présenté comme un traducteur opérationnel.",
        )

    @property
    def conformance_verified(self) -> bool:
        return False

    def detect(self, file_path: str, content: str) -> float:
        if file_path.lower().endswith(".ctdemo"):
            return 0.9
        if content.startswith("# ctdemo"):
            return 0.5
        return 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return AnalysisResult(
            status="unavailable",
            source_language=self.language_id,
            file_path=file_path,
            message="Analyse syntaxique non implémentée sur le connecteur expérimental Phase 0.",
            diagnostics=(
                Diagnostic(
                    code="EXPERIMENTAL_ONLY",
                    message="Ce connecteur sert uniquement à valider le contrat LanguageAdapter.",
                    severity=DiagnosticSeverity.INFO,
                    source=self.language_id,
                ),
            ),
        )

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="unavailable",
            source_language=self.language_id,
            file_path=module.path,
            message="Analyse sémantique non implémentée en Phase 0.",
        )

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return AnalysisResult(
            status="unavailable",
            source_language=self.language_id,
            file_path=file_path,
            message="Conversion vers IR non implémentée sur le connecteur expérimental.",
        )

    def generate_from_ir(self, module: IRModule) -> str:
        raise AdapterUnavailableError(self.language_id, "from_ir")

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return ValidationReport(
            status="unavailable",
            language_id=self.language_id,
            message="Validation non disponible en Phase 0 pour ce connecteur expérimental.",
        )

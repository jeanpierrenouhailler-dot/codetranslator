"""JavaScript LanguageAdapter: a translation target only, from Python."""

from __future__ import annotations

from engine.analysis import AnalysisResult
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter
from languages.typescript.validator import validate_typescript_code

from .generator import JavaScriptGenerator

_NOT_A_SOURCE = "JavaScript n'est pas encore un langage source : seule la traduction vers JavaScript existe."


class JavaScriptAdapter(LanguageAdapter):
    """Generates ES2022 modules; the types of the source become JSDoc comments, checked by tsc."""

    @property
    def language_id(self) -> str:
        return "javascript"

    @property
    def display_name(self) -> str:
        return "JavaScript (sous-ensemble)"

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".js",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(validation=True, from_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("tsc --noEmit --checkJs --strict (validation)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Langage cible seulement : la traduction depuis JavaScript n'existe pas encore.",
            "Modules ES2022 (import/export) ; les types de la source deviennent des commentaires JSDoc.",
            "Mêmes constructions et mêmes règles d'équivalence que vers TypeScript : voir la matrice de compatibilité.",
            "La validation appelle tsc --checkJs --strict dans la sandbox, ou hors sandbox avec l'avertissement correspondant.",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith((".js", ".mjs")) else 0.0

    def _refuse(self, file_path: str) -> AnalysisResult:
        return AnalysisResult(
            status="unavailable", source_language=self.language_id, file_path=file_path, message=_NOT_A_SOURCE,
            diagnostics=(Diagnostic("CAPABILITY_UNAVAILABLE", _NOT_A_SOURCE, DiagnosticSeverity.INFO, self.language_id),),
        )

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return self._refuse(file_path)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return self._refuse(file_path)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return self._refuse(module.path)

    def generate_from_ir(self, module: IRModule) -> str:
        code, _ = JavaScriptGenerator().generate(module)
        return code

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        return JavaScriptGenerator().generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_typescript_code(file_path, content, "javascript")

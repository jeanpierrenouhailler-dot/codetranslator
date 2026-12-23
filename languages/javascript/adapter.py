"""JavaScript LanguageAdapter: a source towards TypeScript, and a target from Python."""

from __future__ import annotations

from collections.abc import Callable

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter
from languages.typescript.outline import outline_typescript
from languages.typescript.validator import validate_typescript_code

from .generator import JavaScriptGenerator
from .parser import parse_javascript_project, parse_javascript_to_ir


class JavaScriptAdapter(LanguageAdapter):
    """Reads ES2022 modules (types from JSDoc or inferred); writes them from Python with JSDoc types."""

    @property
    def language_id(self) -> str:
        return "javascript"

    @property
    def display_name(self) -> str:
        return "JavaScript (sous-ensemble)"

    @property
    def version(self) -> str:
        return "0.2.0"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".js",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True, from_ir=True, validation=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("tsc --noEmit --checkJs --strict (validation)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Source vers TypeScript : modules ES2022 ; mêmes constructions que le sous-ensemble TypeScript "
            "(pas de classes, objets, fonctions fléchées, template literals, async).",
            "Les types viennent des commentaires JSDoc, sinon des valeurs par défaut, des usages et des appels du module ; "
            "un type qui ne peut pas être établi bloque la traduction (TYPE_REQUIRED).",
            "Cible depuis Python : les types de la source deviennent des commentaires JSDoc, vérifiés par tsc --checkJs --strict.",
            "L'état de chaque construction vient de la suite de conformité : voir la matrice de compatibilité.",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith((".js", ".mjs")) else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_javascript_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_javascript_to_ir(file_path, content)

    def parse_project_to_ir(self, sources: dict[str, str], resolve: Callable[[str, str], str | None]) -> dict[str, AnalysisResult]:
        """The modules of one project, typed together: calls from other modules count."""
        return parse_javascript_project(sources, resolve)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Types établis pendant l'analyse ; tsc --strict vérifie le TypeScript produit.", ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_typescript(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        code, _ = JavaScriptGenerator().generate(module)
        return code

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        return JavaScriptGenerator().generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_typescript_code(file_path, content, "javascript")

"""C LanguageAdapter: a translation source only, towards Rust."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .frontend import outline_c, parse_c_project, parse_c_to_ir
from .lower import ADAPTER_VERSION

_NOT_A_TARGET = "C n'est pas un langage cible : seule la traduction de C vers Rust existe."


class CAdapter(LanguageAdapter):
    """Reads a subset of C17 (functions, integers, floats, arrays, printf) into the IR, with every implicit rule made explicit."""

    @property
    def language_id(self) -> str:
        return "c"

    @property
    def display_name(self) -> str:
        return "C (sous-ensemble)"

    @property
    def version(self) -> str:
        return ADAPTER_VERSION

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".c", ".h")

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("gcc avec -fsanitize=address,undefined (exécution des tests de conformité)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Langage source seulement, vers Rust ; C17 de Linux x86-64 (int sur 32 bits, long sur 64 bits, char signé).",
            "Fonctions, entiers, flottants, booléens, tableaux (paramètres : tranches), boucles, switch, opérateur ternaire, "
            "printf/puts/putchar, math.h, constantes #define, en-têtes de prototypes.",
            "Refusés : pointeurs, struct, union, enum, typedef, goto, macros à paramètres, #if, tableaux de taille variable, "
            "variables static locales, chaînes hors de printf, fonctions variadiques.",
            "Chaque conversion implicite du C (promotions, conversions arithmétiques, tests de vérité) devient explicite dans l'IR.",
            "Un comportement indéfini du C (dépassement d'un entier signé, accès hors d'un tableau) arrête le programme Rust.",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith((".c", ".h")) else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_c_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_c_to_ir(file_path, content)

    def parse_project_to_ir(
        self, sources: Mapping[str, str], resolve: Callable[[str, str], str | None], headers: Mapping[str, str] | None = None,
    ) -> dict[str, AnalysisResult]:
        """The .c files of one project, with their headers: a function may be defined in another file."""
        return parse_c_project(sources, headers or {})

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Types et conversions établis pendant l'analyse ; rustc vérifie le Rust produit.", ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_c(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        raise NotImplementedError(_NOT_A_TARGET)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return ValidationReport("skipped", "c", _NOT_A_TARGET, diagnostics=(
            Diagnostic("CAPABILITY_UNAVAILABLE", _NOT_A_TARGET, DiagnosticSeverity.INFO, "c"),
        ))

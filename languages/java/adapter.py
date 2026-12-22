"""Java LanguageAdapter: a translation target only, from Python."""

from __future__ import annotations

from engine.analysis import AnalysisResult
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .generator import JavaGenerator
from .validator import validate_java_code

_NOT_A_SOURCE = "Java n'est pas encore un langage source : seule la traduction de Python vers Java existe."


class JavaAdapter(LanguageAdapter):
    """Generates one Java 21 class per Python module, checked by javac."""

    @property
    def language_id(self) -> str:
        return "java"

    @property
    def display_name(self) -> str:
        return "Java (sous-ensemble)"

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".java",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(validation=True, from_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("javac 21 ou plus récent (validation)", "java 21 ou plus récent (exécution)")

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Langage cible seulement : la traduction depuis Java n'existe pas encore.",
            "Un module Python devient une classe finale de méthodes statiques, dans le paquet par défaut.",
            "Les types viennent des annotations Python (int -> long, float -> double, str -> String, bool -> boolean, "
            "list[T] -> List<T>) : un paramètre sans annotation est refusé.",
            "Un int Python n'a pas de limite ; un long Java déborde au-delà de 2^63.",
            "Les constructions traduites sont celles de la matrice de compatibilité ; javac vérifie le résultat.",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith(".java") else 0.0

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
        code, _ = JavaGenerator().generate(module)
        return code

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        return JavaGenerator().generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_java_code(file_path, content)

"""C++ LanguageAdapter: a translation target only, from Python."""

from __future__ import annotations

from engine.analysis import AnalysisResult
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .generator import CppGenerator
from .validator import validate_cpp_code

_NOT_A_SOURCE = "C++ n'est pas encore un langage source : seule la traduction de Python vers C++ existe."


class CppAdapter(LanguageAdapter):
    """Generates one C++20 header per Python module, checked by g++."""

    @property
    def language_id(self) -> str:
        return "cpp"

    @property
    def display_name(self) -> str:
        return "C++ (sous-ensemble)"

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".cpp", ".hpp")

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(validation=True, from_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("g++ 11 ou plus récent, en C++20 (validation et exécution)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Langage cible seulement : la traduction depuis C++ n'existe pas encore.",
            "Un module Python devient un en-tête (.hpp) dont le contenu est dans un espace de noms tiré du chemin du module.",
            "Les types viennent des annotations Python (int -> std::int64_t, float -> double, str -> std::string, bool -> bool, "
            "list[T] -> pyrt::list<T>, une référence partagée comme en Python) : un paramètre sans annotation est refusé.",
            "Un int Python n'a pas de limite ; un std::int64_t déborde au-delà de 2^63 (compilez avec -fwrapv).",
            "Une récursion trop profonde arrête le programme au lieu de lever RecursionError.",
            "Les constructions traduites sont celles de la matrice de compatibilité ; g++ vérifie le résultat.",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith((".cpp", ".hpp", ".cc", ".cxx")) else 0.0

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
        code, _ = CppGenerator(program=True).generate(module)
        return code

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        return CppGenerator(program=True).generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_cpp_code(file_path, content)

"""C++ LanguageAdapter: a translation target from Python, and a translation source towards Rust."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .generator import CppGenerator
from .source.frontend import outline_cpp, parse_cpp_project, parse_cpp_to_ir
from .validator import validate_cpp_code


class CppAdapter(LanguageAdapter):
    """Generates one C++20 header per Python module, checked by g++; reads a subset of C++17 into the IR, towards Rust."""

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
        return (".cpp", ".hpp", ".cc", ".cxx", ".hh")

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True, validation=True, from_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return (
            "g++ 11 ou plus récent, en C++20 (validation et exécution du C++ produit depuis Python)",
            "g++ avec -fsanitize=address,undefined, en C++17 (exécution des tests de conformité du C++ source)",
        )

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Source, vers Rust : un sous-ensemble de C++17 de Linux x86-64 — fonctions, entiers, flottants, booléens, tableaux, "
            "références (T&, const T&) en paramètre, auto, std::vector, structures avec champs, méthodes et un constructeur, "
            "boucles for sur un conteneur, std::cout et std::cerr, std::sort, std::reverse, std::swap, std::min, std::max, <cmath>.",
            "Refusés depuis C++ : pointeurs, new/delete, std::string, les autres conteneurs, templates, héritage, méthodes virtuelles, "
            "surcharge de fonctions et d'opérateurs, exceptions, lambdas, espaces de noms autres que std, itérateurs hors de "
            "v.begin(), v.end(), mise en forme des flux (setprecision...), références locales et retournées.",
            "Rust refuse ce que ses règles d'emprunt interdisent : une variable passée deux fois dont une par référence modifiable, "
            "un conteneur modifié pendant qu'une boucle for le parcourt ; ces programmes sont refusés.",
            "std::sort de nombres décimaux devient un tri stable en Rust : l'ordre de -0.0 et 0.0, égaux, peut différer.",
            "Cible depuis Python :",
            "Un module Python devient un en-tête (.hpp) dont le contenu est dans un espace de noms tiré du chemin du module.",
            "Les types viennent des annotations Python (int -> std::int64_t, float -> double, str -> std::string, bool -> bool, "
            "list[T] -> pyrt::list<T>, une référence partagée comme en Python) : un paramètre sans annotation est refusé.",
            "Un int Python n'a pas de limite ; un std::int64_t déborde au-delà de 2^63 (compilez avec -fwrapv).",
            "Une récursion trop profonde arrête le programme au lieu de lever RecursionError.",
            "Les constructions traduites sont celles de la matrice de compatibilité ; g++ vérifie le résultat.",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith((".cpp", ".hpp", ".cc", ".cxx", ".hh")) else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_cpp_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_cpp_to_ir(file_path, content)

    def parse_project_to_ir(
        self, sources: Mapping[str, str], resolve: Callable[[str, str], str | None], headers: Mapping[str, str] | None = None,
    ) -> dict[str, AnalysisResult]:
        """The .cpp files of one project, with their headers: a function or a structure may come from another file."""
        return parse_cpp_project(sources, headers or {})

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Types, références et copies établis pendant l'analyse ; rustc vérifie le Rust produit.", ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_cpp(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        code, _ = CppGenerator(program=True).generate(module)
        return code

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        return CppGenerator(program=True).generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_cpp_code(file_path, content)

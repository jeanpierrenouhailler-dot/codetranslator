"""Java LanguageAdapter: a translation target from Python, and a source towards Kotlin."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .generator import JavaGenerator
from .source.frontend import outline_java, parse_java_project, parse_java_to_ir
from .validator import validate_java_code


class JavaAdapter(LanguageAdapter):
    """Generates one Java 21 class per Python module, checked by javac; reads a subset of Java 21 towards Kotlin."""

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
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True, validation=True, from_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("javac 21 ou plus récent (validation)", "java 21 ou plus récent (exécution)")

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Cible depuis Python : un module Python devient une classe finale de méthodes statiques, dans le paquet par défaut.",
            "Les types viennent des annotations Python (int -> long, float -> double, str -> String, bool -> boolean, "
            "list[T] -> List<T>) : un paramètre sans annotation est refusé.",
            "Un int Python n'a pas de limite ; un long Java déborde au-delà de 2^63.",
            "Les constructions traduites sont celles de la matrice de compatibilité ; javac vérifie le résultat.",
            "Source vers Kotlin : classes (méthodes et champs static ou d'instance, constructeurs, toString), exceptions dérivées "
            "de RuntimeException ou Exception, types primitifs, String, StringBuilder, tableaux, List/ArrayList, boucles, "
            "switch, try/catch/finally, Math, Integer, Character, Arrays, Collections.",
            "Refusés depuis Java : null, génériques déclarés, interfaces, héritage (hors exceptions), enum, record, lambdas, "
            "classes imbriquées, surcharge de même arité, Map/Set, Scanner, threads, annotations autres que @Override.",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith(".java") else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_java_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_java_to_ir(file_path, content)

    def parse_project_to_ir(self, sources: Mapping[str, str], resolve: Callable[[str, str], str | None]) -> dict[str, AnalysisResult]:
        """The .java files of one project, typed together: a class may use the classes of the other files."""
        return parse_java_project(sources, resolve)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Types et conversions établis pendant l'analyse ; kotlinc vérifie le Kotlin produit.", ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_java(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        code, _ = self.generate_from_ir_with_diagnostics(module)
        return str(code)

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        if module.provenance.source_language == "csharp":  # a C# file: one Java file of its namespace's package
            from .from_csharp import CSharpToJava

            return CSharpToJava().generate(module)
        return JavaGenerator().generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_java_code(file_path, content)

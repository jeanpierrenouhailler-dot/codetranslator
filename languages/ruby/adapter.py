"""Ruby LanguageAdapter: a translation source only, towards Python."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .frontend import outline_ruby, parse_ruby_project, parse_ruby_to_ir
from .lower import ADAPTER_VERSION

_NOT_A_TARGET = "Ruby n'est pas un langage cible : seule la traduction de Ruby vers Python existe."


class RubyAdapter(LanguageAdapter):
    """Reads a subset of Ruby 3.3 (methods, numbers, strings, arrays, blocks, exceptions) into the IR, with Ruby's rules made explicit."""

    @property
    def language_id(self) -> str:
        return "ruby"

    @property
    def display_name(self) -> str:
        return "Ruby (sous-ensemble)"

    @property
    def version(self) -> str:
        return ADAPTER_VERSION

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".rb",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("ruby 3.3 (exécution des tests de conformité du Ruby source)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Source, vers Python : un sous-ensemble de Ruby 3.3 — méthodes au niveau du fichier (paramètres, valeurs par défaut "
            "littérales, valeur implicite de la dernière expression), entiers, flottants, chaînes et interpolation, tableaux, "
            "intervalles, if/elsif/else, unless, modificateurs, case/when, while, until, for, loop, break, next, "
            "times/each/each_with_index/upto/downto, map/select/reject/count/any?/all?/find/sum/sort_by/inject avec un bloc "
            "d'une expression, begin/rescue/ensure, raise, puts/print/p, require_relative.",
            "Le Python produit garde la sémantique de Ruby : seuls nil et false sont faux, la division entière arrondit vers le bas, "
            "a[i] hors des limites vaut nil, l'affichage des nombres et des tableaux et les messages d'erreur sont ceux de Ruby 3.3, "
            "grâce à des fonctions copiées dans chaque module (préfixe _rb_), là où les types ne prouvent pas l'équivalence.",
            "Refusés depuis Ruby : classes, modules, hachages, symboles, procs et lambdas, yield, méthodes à bloc définies par "
            "l'utilisateur, chaînes modifiées sur place (<<), formats (%d, format), expressions régulières, variables globales "
            "et d'instance, gems et require, métaprogrammation (send, define_method, method_missing), heredocs.",
            "Un entier élevé à une puissance négative (Rational) ou un négatif à une puissance non entière (Complex) lève une "
            "exception dans la traduction au lieu de donner le nombre de Ruby.",
            "sort et sort_by sont stables en Python et ne le sont pas en Ruby : l'ordre des éléments égaux (0 et 0.0, même clé) "
            "peut différer, de même que les deux valeurs nommées par l'erreur d'un tri de valeurs incomparables.",
            "Un intervalle sans fin (1..nil) se parcourt comme en Ruby ; un intervalle de chaînes ('a'..'e') n'est pas parcouru.",
            "Une exception de Python sans équivalent dans Ruby (RecursionError, MemoryError) est attrapée par rescue => e, "
            "alors que SystemStackError et NoMemoryError de Ruby ne le sont pas.",
            "L'état de chaque construction vient de la suite de conformité : voir la matrice de compatibilité.",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith(".rb") else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_ruby_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_ruby_to_ir(file_path, content)

    def parse_project_to_ir(self, sources: Mapping[str, str], resolve: Callable[[str, str], str | None]) -> dict[str, AnalysisResult]:
        """The files of one project: a method may come from a file loaded with require_relative."""
        return parse_ruby_project(sources, resolve)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Portées, valeurs implicites et types établis pendant l'analyse ; le Python produit garde la sémantique de Ruby.",
            ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_ruby(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        raise NotImplementedError(_NOT_A_TARGET)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return ValidationReport("skipped", "ruby", _NOT_A_TARGET, diagnostics=(
            Diagnostic("CAPABILITY_UNAVAILABLE", _NOT_A_TARGET, DiagnosticSeverity.INFO, "ruby"),
        ))

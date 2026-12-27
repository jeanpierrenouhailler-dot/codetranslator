"""C# LanguageAdapter: a translation source only, towards Java."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .frontend import outline_csharp, parse_csharp_project, parse_csharp_to_ir
from .lower import ADAPTER_VERSION

_NOT_A_TARGET = "C# n'est pas un langage cible : seule la traduction de C# vers Java existe."


class CSharpAdapter(LanguageAdapter):
    """Reads a subset of C# 12 (classes, static and instance members, properties, exceptions) into the IR of the Java
    front end, with the behaviours of .NET made explicit."""

    @property
    def language_id(self) -> str:
        return "csharp"

    @property
    def display_name(self) -> str:
        return "C# 12 (sous-ensemble)"

    @property
    def version(self) -> str:
        return ADAPTER_VERSION

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".cs",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("SDK .NET 8 ou plus récent, paquet dotnet-sdk (exécution des tests de conformité du C# source)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Source, vers Java 21 : un sous-ensemble de C# 12 — espaces de noms (bloc ou fichier) et using, classes "
            "(statiques ou non) avec champs, constantes, constructeurs (: this(…), : base(…)), méthodes static et "
            "d'instance, propriétés automatiques et calculées, ToString(), instructions de premier niveau, exceptions "
            "dérivées de Exception et des exceptions de System, types int, long, short, sbyte, double, float, bool, "
            "char, string, tableaux, List<T>, StringBuilder, if, while, do, for, foreach, switch (instruction et "
            "expression, motifs constants), try/catch/finally, throw, chaînes interpolées et formats ({x:F2}, {x,8}), "
            "string.Format, Console, Math, Convert, Array, int.Parse, double.Parse.",
            "Le Java produit garde la sémantique de .NET grâce à la classe dotnet.DotNet écrite dans le projet : texte "
            "des nombres (1E+20, 0.1, True), formats standard (F, N, E, D, X, P), analyse des nombres, débordement de "
            "int.MinValue / -1, comparaisons de NaN, noms et messages des exceptions, contrôles des chaînes et des listes.",
            "Les méthodes et champs prennent la casse de Java (Add devient add) ; les noms qui heurteraient une méthode "
            "de java.lang.Object gardent leur nom C#.",
            "Les comparaisons de chaînes de .NET dépendent de la culture : la traduction suit la culture invariante "
            "(IndexOf, StartsWith, EndsWith avertissent) ; string.Compare, CompareTo et le tri de chaînes sont refusés.",
            "Sin, Cos, Exp, Log, Pow… peuvent différer de .NET sur le dernier bit (avertissement FLOAT_PRECISION_DIFFERENCE) ; "
            "Math.Cbrt et Math.Log2 sont refusés.",
            "Refusés depuis C# : héritage entre classes du projet (hors exceptions), virtual/override/abstract, interfaces, "
            "struct, record, enum, génériques déclarés, null et types nullables, ref/out/in, paramètres par défaut, "
            "lambdas et délégués, LINQ, Dictionary et autres collections, async, yield, goto, unsafe, checked, "
            "surcharge d'opérateurs, indexeurs, événements, attributs, decimal, uint/ulong/byte, object, dynamic.",
            "Une exception non rattrapée affiche « Unhandled exception. System.X: message » et termine le programme "
            "avec le code 134 comme .NET (sans la pile d'appels).",
            "L'état de chaque construction vient de la suite de conformité : voir la matrice de compatibilité.",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith(".cs") else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_csharp_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_csharp_to_ir(file_path, content)

    def parse_project_to_ir(self, sources: Mapping[str, str], resolve: Callable[[str, str], str | None],
                            target: str = "java") -> dict[str, AnalysisResult]:
        """The .cs files of one project, typed together: a class may use the classes of the other files (`target`: the
        language of the translation, whose rules decide which classes another namespace can use)."""
        return parse_csharp_project(sources, resolve, target)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Types et conversions de C# établis pendant l'analyse ; javac vérifie le Java produit.",
            ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_csharp(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        raise NotImplementedError(_NOT_A_TARGET)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return ValidationReport("skipped", "csharp", _NOT_A_TARGET, diagnostics=(
            Diagnostic("CAPABILITY_UNAVAILABLE", _NOT_A_TARGET, DiagnosticSeverity.INFO, "csharp"),
        ))

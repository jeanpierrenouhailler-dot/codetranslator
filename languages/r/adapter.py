"""R LanguageAdapter: a translation source only, towards Python."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .frontend import outline_r, parse_r_project, parse_r_to_ir
from .lower import ADAPTER_VERSION

_NOT_A_TARGET = "R n'est pas un langage cible : seule la traduction de R vers Python existe."


class RAdapter(LanguageAdapter):
    """Reads a subset of R 4.5 (vectors, lists, functions, conditions) into the IR, with R's rules made explicit."""

    @property
    def language_id(self) -> str:
        return "r"

    @property
    def display_name(self) -> str:
        return "R 4.5 (sous-ensemble)"

    @property
    def version(self) -> str:
        return ADAPTER_VERSION

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".R", ".r")

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("Rscript 4.5, paquet r-base-core (exécution des tests de conformité du R source)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Source, vers Python : un sous-ensemble de R 4.5 en script — vecteurs (logiques, entiers, doubles, chaînes) avec leurs "
            "noms, NA, NULL, listes, indexation [ ], [[ ]], $ et leurs affectations (copiées comme en R), opérateurs vectorisés et "
            "recyclage, fonctions (valeurs par défaut simples, ..., arguments nommés et partiels, fermetures, fonctions anonymes et "
            "\\(x)), if/else, for, while, repeat, break/next, switch, tryCatch (error, warning, finally), try, stop, warning, "
            "stopifnot, source() de fichiers du projet, plus de 150 fonctions de base (c, seq, rep, paste, sprintf, format, "
            "formatC, sapply, lapply, vapply, Map, Filter, Reduce, sort, order, unique, %in%, strsplit, gsub…).",
            "Le Python produit garde la sémantique de R 4.5 : tout est vecteur (indices à partir de 1, recyclage, NA typés), entiers "
            "de 32 bits qui deviennent NA en débordant, 5 est un double et 5L un entier, %% et %/% du signe du diviseur, round() "
            "de R 4, affichage de print() (7 chiffres significatifs, [1], largeur 80, vecteurs nommés, listes) et de cat(), "
            "messages d'erreur de R (en anglais, comme Rscript avec LANGUAGE=en), grâce à des fonctions copiées dans chaque module "
            "(préfixe _r_).",
            "Les chaînes sont comparées et triées par point de code (comme R avec LC_COLLATE=C) : dans une autre locale, R trierait "
            "\"a\" \"A\" \"b\" \"B\".",
            "R évalue un argument au moment où la fonction l'utilise ; Python avant l'appel. La traduction refuse les appels où "
            "cette différence se verrait (argument qui affiche ou s'arrête, non utilisé dès la première instruction).",
            "Refusés depuis R : matrices, data.frame, facteurs, tables, environnements, <<-, objets S3/S4/R5, métaprogrammation "
            "(quote, eval, substitute), hasard, fichiers et entrée standard, date et heure, paquets autres que ceux de base, "
            "expressions régulières avec alternative | sans perl = TRUE, regmatches/regexpr, mapply, apply, sapply rendant une matrice.",
            "Une erreur non rattrapée affiche « Error: message » puis « Execution halted » et termine le programme avec le code 1, "
            "comme Rscript.",
            "L'état de chaque construction vient de la suite de conformité : voir la matrice de compatibilité.",
        )

    def detect(self, file_path: str, content: str) -> float:
        if file_path.endswith((".R", ".r")):
            return 0.95
        return 0.3 if "<- function(" in content else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_r_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_r_to_ir(file_path, content)

    def parse_project_to_ir(self, sources: Mapping[str, str], resolve: Callable[[str, str], str | None]) -> dict[str, AnalysisResult]:
        """The files of one project: a function may come from a file loaded with source()."""
        return parse_r_project(sources)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Portées, affectations, visibilité des valeurs et effets des fonctions établis pendant l'analyse ; le Python "
                    "produit garde la sémantique de R.",
            ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_r(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        raise NotImplementedError(_NOT_A_TARGET)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return ValidationReport("skipped", "r", _NOT_A_TARGET, diagnostics=(
            Diagnostic("CAPABILITY_UNAVAILABLE", _NOT_A_TARGET, DiagnosticSeverity.INFO, "r"),
        ))

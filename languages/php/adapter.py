"""PHP LanguageAdapter: a translation source only, towards Python."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .frontend import outline_php, parse_php_project, parse_php_to_ir
from .lower import ADAPTER_VERSION

_NOT_A_TARGET = "PHP n'est pas un langage cible : seule la traduction de PHP vers Python existe."


class PhpAdapter(LanguageAdapter):
    """Reads a subset of PHP 8 (functions, arrays, strings, exceptions) into the IR, with PHP's rules made explicit."""

    @property
    def language_id(self) -> str:
        return "php"

    @property
    def display_name(self) -> str:
        return "PHP 8 (sous-ensemble)"

    @property
    def version(self) -> str:
        return ADAPTER_VERSION

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".php",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("php 8.4 en ligne de commande, paquet php-cli (exécution des tests de conformité du PHP source)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Source, vers Python : un sous-ensemble de PHP 8 en script (<?php, sans HTML autour) — fonctions (paramètres typés, "
            "valeurs par défaut, ...$variadiques, types de retour, declare(strict_types=1)), variables, tableaux (listes et "
            "tableaux associatifs ordonnés, copiés à l'affectation comme en PHP), chaînes et interpolation, if/elseif/else, "
            "while, do-while, for, foreach, switch, match, break/continue, try/catch/finally, throw, classes d'exception "
            "sans membres, fonctions anonymes fn() => … et function () use (…) { return …; }, constantes (const, define), "
            "require_once de fichiers du projet, une centaine de fonctions de chaînes, de tableaux et de mathématiques.",
            "Le Python produit garde la sémantique de PHP 8.4 : chaînes d'octets (strlen(\"é\") vaut 2), conversions entre "
            "nombres et chaînes (\"12abc\" + 1, TypeError de \"abc\" * 2), entiers de 64 bits qui deviennent flottants, / qui "
            "rend un entier ou un flottant, comparaisons souples (==, <, <=>) et strictes (===), clés de tableau normalisées "
            "(\"5\" devient 5), affichage des flottants (14 chiffres pour echo, var_dump, print_r, var_export, printf), "
            "vérification des types déclarés, messages d'erreur de PHP, grâce à des fonctions copiées dans chaque module "
            "(préfixe _php_).",
            "Refusés depuis PHP : classes et objets (hors exceptions), interfaces, traits, enums, espaces de noms, références "
            "(&), variables globales et statiques, variables variables, arguments nommés, HTML hors de <?php, heredoc, "
            "include, eval, générateurs (yield), fichiers, entrée standard, superglobales, date et heure, hasard, "
            "expressions régulières (preg_*), mb_*, json_*, opérateurs bit à bit, fonctions déclarées dans un bloc.",
            "Les avertissements et notices de PHP (« Undefined variable », « Undefined array key »…) ne sont pas reproduits : "
            "la valeur rendue (null) est la même.",
            "Une exception non rattrapée affiche « PHP Fatal error:  Uncaught Classe: message » sans la pile d'appels, et "
            "termine le programme avec le code 255 comme PHP.",
            "Avec declare(strict_types=1), les paramètres et retours des fonctions du programme sont vérifiés en mode strict ; "
            "les fonctions de PHP (strlen…) restent vérifiées en mode souple.",
            "L'état de chaque construction vient de la suite de conformité : voir la matrice de compatibilité.",
        )

    def detect(self, file_path: str, content: str) -> float:
        if file_path.lower().endswith(".php"):
            return 0.95
        return 0.6 if content.lstrip().startswith("<?php") else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_php_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_php_to_ir(file_path, content)

    def parse_project_to_ir(self, sources: Mapping[str, str], resolve: Callable[[str, str], str | None]) -> dict[str, AnalysisResult]:
        """The files of one project: a function may come from a file loaded with require_once."""
        return parse_php_project(sources)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Portées, types des variables, copies des tableaux établis pendant l'analyse ; "
                    "le Python produit garde la sémantique de PHP.",
            ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_php(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        raise NotImplementedError(_NOT_A_TARGET)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return ValidationReport("skipped", "php", _NOT_A_TARGET, diagnostics=(
            Diagnostic("CAPABILITY_UNAVAILABLE", _NOT_A_TARGET, DiagnosticSeverity.INFO, "php"),
        ))

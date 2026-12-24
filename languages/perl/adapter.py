"""Perl LanguageAdapter: a translation source only, towards Python."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .frontend import outline_perl, parse_perl_project, parse_perl_to_ir
from .lower import ADAPTER_VERSION

_NOT_A_TARGET = "Perl n'est pas un langage cible : seule la traduction de Perl vers Python existe."


class PerlAdapter(LanguageAdapter):
    """Reads a subset of Perl 5 (subs, scalars, arrays, regular expressions, die/eval) into the IR, with Perl's rules made explicit."""

    @property
    def language_id(self) -> str:
        return "perl"

    @property
    def display_name(self) -> str:
        return "Perl 5 (sous-ensemble)"

    @property
    def version(self) -> str:
        return ADAPTER_VERSION

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".pl", ".pm")

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("perl 5.36 ou plus récent (exécution des tests de conformité du Perl source)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Source, vers Python : un sous-ensemble de Perl 5 (use strict) — subs (paramètres par my (...) = @_, shift ou "
            "signatures de use v5.36), valeur implicite de la dernière instruction, scalaires (nombres, chaînes, undef, "
            "booléens), tableaux, interpolation, if/elsif/else, unless, modificateurs, while, until, for C et foreach, "
            "last/next, sort/map/grep à un bloc d'une expression, expressions régulières (m//, s///, split), die/eval, "
            "sprintf/printf, List::Util (sum, max, min, first, any, all, reduce…), POSIX (floor, ceil), use constant, "
            "modules .pm d'un projet (package, Exporter, use lib).",
            "Le Python produit garde la sémantique de Perl : conversions entre nombres et chaînes (\"12abc\" vaut 12), "
            "entiers de 64 bits qui deviennent flottants, affichage des nombres (%.15g), vérité de Perl (\"0\" et \"\" sont faux), "
            "incrément magique des chaînes, messages de die (« at main.pl line 3. ») et d'erreur de Perl, grâce à des "
            "fonctions copiées dans chaque module (préfixe _pl_).",
            "Refusés depuis Perl : hachages, références et objets (bless), fichiers et entrée standard, local, our (sauf "
            "@EXPORT), wantarray, eval d'une chaîne, subs anonymes, opérateurs bit à bit, tr///, formats, heredocs, "
            "étiquettes, goto, variables spéciales ($_ hors for/map/grep, $!, $0, $,), modules hors de la liste ci-dessus.",
            "Une sub est appelée en contexte de liste ou scalaire selon ce qu'elle rend : une sub qui rend une liste n'est pas "
            "acceptée en contexte scalaire, une sub qui finit par return; seulement dans print en contexte de liste.",
            "Les avertissements de use warnings (« Use of uninitialized value… ») ne sont pas reproduits.",
            "Un die non attrapé termine la traduction avec le code 255 ; Perl prend la valeur de $! (souvent 2 après use lib).",
            "L'état de chaque construction vient de la suite de conformité : voir la matrice de compatibilité.",
        )

    def detect(self, file_path: str, content: str) -> float:
        lowered = file_path.lower()
        return 0.95 if lowered.endswith((".pl", ".pm")) else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_perl_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_perl_to_ir(file_path, content)

    def parse_project_to_ir(self, sources: Mapping[str, str], resolve: Callable[[str, str], str | None]) -> dict[str, AnalysisResult]:
        """The files of one project: a module (.pm) is found through use lib and use."""
        return parse_perl_project(sources, resolve)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Portées, contextes (scalaire ou liste), valeurs implicites établis pendant l'analyse ; "
                    "le Python produit garde la sémantique de Perl.",
            ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_perl(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        raise NotImplementedError(_NOT_A_TARGET)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return ValidationReport("skipped", "perl", _NOT_A_TARGET, diagnostics=(
            Diagnostic("CAPABILITY_UNAVAILABLE", _NOT_A_TARGET, DiagnosticSeverity.INFO, "perl"),
        ))

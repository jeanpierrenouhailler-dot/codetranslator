"""MATLAB LanguageAdapter: a translation source only, towards Python (MATLAB as GNU Octave 9 runs it)."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .frontend import outline_matlab, parse_matlab_project, parse_matlab_to_ir
from .lower import ADAPTER_VERSION

_NOT_A_TARGET = "MATLAB n'est pas un langage cible : seule la traduction de MATLAB vers Python existe."


class MatlabAdapter(LanguageAdapter):
    """Reads a subset of MATLAB (matrices, cells, structures, functions) into the IR, with Octave 9's rules made explicit."""

    @property
    def language_id(self) -> str:
        return "matlab"

    @property
    def display_name(self) -> str:
        return "MATLAB (sous-ensemble, comme GNU Octave 9)"

    @property
    def version(self) -> str:
        return ADAPTER_VERSION

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".m",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(detection=True, syntax_analysis=True, to_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("GNU Octave 9, paquet octave (exécution des tests de conformité du MATLAB source)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Source, vers Python : un sous-ensemble de MATLAB tel que GNU Octave 9 l'exécute — scripts et fichiers de fonctions "
            "(sous-fonctions, plusieurs sorties, nargin/nargout, varargin/varargout, ~ pour une sortie ignorée), matrices de "
            "doubles, logiques et caractères à deux dimensions, intervalles a:b:c, cellules, structures, poignées @f et fonctions "
            "anonymes, indexation ( ), { }, . et .( ), end, :, croissance et suppression x(i) = [], if/elseif/else, for, while, "
            "break/continue, switch, try/catch, error, rethrow, warning, et environ 200 fonctions de base (zeros, ones, eye, "
            "size, numel, sum, max, sort, find, any, all, cumsum, mod, sprintf, fprintf, disp, num2str, mat2str, strsplit, "
            "strjoin, strrep, regexprep, cellfun, arrayfun, struct, fieldnames, isfield…).",
            "Le Python produit garde la sémantique d'Octave 9 : tout est matrice rangée par colonnes, indices à partir de 1, "
            "affichage de « x = … » et de disp (format short, colonnes coupées à 80 caractères, matrices diagonales), messages "
            "d'erreur d'Octave, limite de 256 appels imbriqués, grâce à des fonctions copiées dans chaque module (préfixe _m_).",
            "Les fichiers de fonctions du dossier racine du projet s'appellent par leur nom ; deux fichiers qui s'appellent l'un "
            "l'autre sont refusés (Python ne peut pas importer deux modules l'un dans l'autre).",
            "Refusés depuis MATLAB : nombres complexes, entiers (int8…uint64), single, tableaux à plus de deux dimensions, classes "
            "(classdef), containers.Map, objets string \"…\", eval et str2func, hasard, fichiers, entrée, graphiques, date et "
            "heure, algèbre linéaire (inv, det, eig, \\ entre matrices), fonctions propres à Octave (printf, puts…), textes "
            "non ASCII.",
            "Une erreur non rattrapée affiche « error: message » sur la sortie d'erreur et termine le programme avec le code 1, "
            "comme octave-cli.",
            "L'état de chaque construction vient de la suite de conformité : voir la matrice de compatibilité.",
        )

    def detect(self, file_path: str, content: str) -> float:
        if file_path.endswith(".m"):
            return 0.9  # Objective-C also uses .m
        return 0.3 if content.lstrip().startswith("function ") and "end" in content else 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_matlab_to_ir(file_path, content)

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_matlab_to_ir(file_path, content)

    def parse_project_to_ir(self, sources: Mapping[str, str], resolve: Callable[[str, str], str | None]) -> dict[str, AnalysisResult]:
        """The files of one project: a function file of the root folder is called by its name from the others."""
        return parse_matlab_project(sources)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed", source_language=self.language_id, file_path=module.path,
            message="Variables, fonctions, affectations certaines et affichage des valeurs établis pendant l'analyse ; le Python "
                    "produit garde la sémantique d'Octave 9.",
            ir_module=module,
        )

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_matlab(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        raise NotImplementedError(_NOT_A_TARGET)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return ValidationReport("skipped", "matlab", _NOT_A_TARGET, diagnostics=(
            Diagnostic("CAPABILITY_UNAVAILABLE", _NOT_A_TARGET, DiagnosticSeverity.INFO, "matlab"),
        ))

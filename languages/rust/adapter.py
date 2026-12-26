"""Rust LanguageAdapter: a translation target only, from C, C++ and Python."""

from __future__ import annotations

from engine.analysis import AnalysisResult
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .generator import RustGenerator
from .validator import validate_rust_code

_NOT_A_SOURCE = "Rust n'est pas encore un langage source : seules les traductions de C, de C++ et de Python vers Rust existent."


class RustAdapter(LanguageAdapter):
    """Generates one Rust module per C, C++ or Python file, in a Cargo library; rustc checks it."""

    @property
    def language_id(self) -> str:
        return "rust"

    @property
    def display_name(self) -> str:
        return "Rust (sous-ensemble)"

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".rs",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(validation=True, from_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("rustc 1.73 ou plus récent (1.77 depuis Python), édition 2021 (validation et exécution)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Langage cible seulement, depuis le C, le C++ et Python : la traduction depuis Rust n'existe pas encore.",
            "Un fichier C, C++ ou Python devient un module d'une bibliothèque Cargo ; chaque main() (depuis Python : chaque bloc "
            "__main__) devient un programme de src/bin/.",
            "Les entiers gardent leur taille (int -> i32, long -> i64, unsigned -> u32 avec arithmétique modulaire).",
            "Un dépassement d'entier signé, une division par zéro ou un indice hors limites arrête le programme (panic), "
            "là où le C a un comportement indéfini.",
            "Une variable globale modifiée devient un Cell local au thread ; un tableau en paramètre devient une tranche (&[T] ou &mut [T]).",
            "Depuis C++ : une référence T& devient &mut T, const T& d'un vecteur ou d'une structure &T ; std::vector<T> devient Vec<T> ; "
            "une structure devient une struct avec un impl (constructeur new, méthodes &self ou &mut self) ; une copie devient .clone().",
            "Depuis Python : le module pyrt reproduit la sémantique de Python ; une exception devient une valeur pyrt::Result "
            "propagée par ?, un bloc try une fermeture appelée sur place ; une liste devient pyrt::List<T> (partagée comme en Python) ; "
            "un int devient un i64 dont le dépassement arrête le programme (avertissement INTEGER_PRECISION).",
            "Depuis Python : aucune instruction ne s'exécute au chargement d'un module ; seule une variable de module littérale "
            "devient une constante ; une valeur par défaut est donnée par l'appel (un appel entre modules doit les donner toutes).",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith(".rs") else 0.0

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
        code, _ = RustGenerator().generate(module)
        return code

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        return RustGenerator().generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_rust_code(file_path, content)

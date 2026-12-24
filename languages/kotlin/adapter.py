"""Kotlin LanguageAdapter: a translation target only, from Java."""

from __future__ import annotations

from engine.analysis import AnalysisResult
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterStatus, LanguageAdapter

from .generator import KotlinGenerator
from .validator import validate_kotlin_code

_NOT_A_SOURCE = "Kotlin n'est pas encore un langage source : seule la traduction de Java vers Kotlin existe."


class KotlinAdapter(LanguageAdapter):
    """Generates one Kotlin file per Java file, for the JVM; kotlinc checks it."""

    @property
    def language_id(self) -> str:
        return "kotlin"

    @property
    def display_name(self) -> str:
        return "Kotlin (sous-ensemble)"

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".kt",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(validation=True, from_ir=True)

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return ("kotlinc 2.0 ou plus récent, sur une JVM 21 (validation et exécution)",)

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Langage cible seulement, depuis Java : la traduction depuis Kotlin n'existe pas encore.",
            "Un fichier Java devient un fichier Kotlin du même paquet ; une classe dont tous les membres sont static devient "
            "un object, les autres une class dont les membres static vont dans le companion object (@JvmStatic).",
            "Les conversions implicites de Java deviennent explicites (toLong(), code, toChar()) ; == entre objets devient ===.",
            "Une boucle for à compteur devient un intervalle (until, .., downTo, step) quand le corps ne change ni le compteur "
            "ni la borne ; sinon une boucle while.",
            "Kotlin vérifie les valeurs null à l'entrée des fonctions : le sous-ensemble refuse null côté Java.",
            "Les appels de bibliothèque gardent le comportement de Java : la fonction Java est conservée quand celle de "
            "Kotlin diffère (Character.isWhitespace, Pattern.split, Collections.max, Math.round).",
        )

    def detect(self, file_path: str, content: str) -> float:
        return 0.95 if file_path.lower().endswith((".kt", ".kts")) else 0.0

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
        code, _ = KotlinGenerator().generate(module)
        return code

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        return KotlinGenerator().generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_kotlin_code(file_path, content)

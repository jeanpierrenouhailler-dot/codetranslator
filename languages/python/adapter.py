"""Python LanguageAdapter: the subset described by the conformance catalogue."""

from __future__ import annotations

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.analysis.treesitter import GRAMMAR_VERSIONS, get_tree_sitter_status
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterDescriptor, AdapterStatus, LanguageAdapter

from .generator import PythonGenerator
from .outline import outline_python
from .parser import parse_python_to_ir
from .validator import validate_python_syntax


class PythonAdapter(LanguageAdapter):
    """Python adapter covering the subset of the conformance catalogue."""

    @property
    def language_id(self) -> str:
        return "python"

    @property
    def display_name(self) -> str:
        return "Python (sous-ensemble)"

    @property
    def version(self) -> str:
        return "0.3.0"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".py",)

    @property
    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            detection=True,
            syntax_analysis=True,
            semantic_analysis=False,
            to_ir=True,
            from_ir=True,
            validation=True,
        )

    @property
    def external_dependencies(self) -> tuple[str, ...]:
        return (GRAMMAR_VERSIONS["python"], "stdlib ast (validation syntaxique)")

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Classes, héritage, décorateurs, async, générateurs, lambdas, compréhensions, dictionnaires, tuples et ensembles : refusés.",
            "Seul le module math a des équivalences démontrées (sqrt, floor, ceil) ; les autres imports externes sont refusés.",
            "L'état de chaque construction, dans chaque sens, vient de la suite de conformité : voir la matrice de compatibilité.",
            "La validation de la cible Python vérifie la syntaxe (ast.parse) et les imports internes, pas les types.",
        )

    @property
    def conformance_verified(self) -> bool:
        return False

    def describe(self) -> AdapterDescriptor:
        ts = get_tree_sitter_status()
        base = super().describe()
        return AdapterDescriptor(
            language_id=base.language_id,
            display_name=base.display_name,
            version=base.version,
            status=base.status,
            file_extensions=base.file_extensions,
            capabilities=base.capabilities,
            external_dependencies=base.external_dependencies,
            limitations=base.limitations,
            conformance_verified=base.conformance_verified,
            metadata={
                "parser_backend": "tree-sitter-python" if ts.python_grammar_installed else "python-stdlib-ast (fallback)",
                "tree_sitter_installed": ts.python_grammar_installed,
            },
        )

    def detect(self, file_path: str, content: str) -> float:
        if file_path.lower().endswith(".py"):
            return 0.95
        if "def " in content and ":" in content:
            return 0.65
        return 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_python_to_ir(file_path, content)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed",
            source_language=self.language_id,
            file_path=module.path,
            message="Validation structurelle IR effectuée (les règles d'équivalence s'appliquent pendant la génération).",
            ir_module=module,
        )

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_python_to_ir(file_path, content)

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_python(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        code, _ = self.generate_from_ir_with_diagnostics(module)
        return str(code)

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        if module.provenance.source_language == "ruby":  # Ruby's semantics, reproduced by the helpers of rbrt.py
            from .from_ruby import RubyPythonGenerator

            return RubyPythonGenerator().generate(module)
        if module.provenance.source_language == "perl":  # Perl's semantics, reproduced by the helpers of plrt.py
            from .from_perl import PerlPythonGenerator

            return PerlPythonGenerator().generate(module)
        if module.provenance.source_language == "php":  # PHP's semantics, reproduced by the helpers of phprt.py
            from .from_php import PhpPythonGenerator

            return PhpPythonGenerator().generate(module)
        if module.provenance.source_language == "r":  # R's semantics, reproduced by the helpers of rrt.py
            from .from_r import RPythonGenerator

            return RPythonGenerator().generate(module)
        if module.provenance.source_language == "java":  # Java 21's semantics, reproduced by the helpers of jrt.py
            from .from_java import JavaPythonGenerator

            return JavaPythonGenerator().generate(module)
        if module.provenance.source_language == "csharp":  # .NET 10's semantics: jrt.py and dnrt.py
            from .from_csharp import CSharpPythonGenerator

            return CSharpPythonGenerator().generate(module)
        if module.provenance.source_language == "matlab":  # Octave 9's semantics, reproduced by the helpers of mrt.py
            from .from_matlab import MatlabPythonGenerator

            return MatlabPythonGenerator().generate(module)
        return PythonGenerator().generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_python_syntax(file_path, content)

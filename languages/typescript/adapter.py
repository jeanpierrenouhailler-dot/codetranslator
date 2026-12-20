"""TypeScript LanguageAdapter implementation for Phase 1."""

from __future__ import annotations

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.analysis.treesitter import GRAMMAR_VERSIONS, get_tree_sitter_status
from engine.ir.schema import IRModule
from engine.validation import ValidationReport
from languages.base import AdapterCapabilities, AdapterDescriptor, AdapterStatus, LanguageAdapter

from .generator import TypeScriptGenerator
from .outline import outline_typescript
from .parser import parse_typescript_to_ir
from .validator import validate_typescript_code


class TypeScriptAdapter(LanguageAdapter):
    """Real Phase 1 TypeScript adapter covering the documented common subset."""

    @property
    def language_id(self) -> str:
        return "typescript"

    @property
    def display_name(self) -> str:
        return "TypeScript (sous-ensemble Phase 1)"

    @property
    def version(self) -> str:
        return "0.2.0-phase1"

    @property
    def status(self) -> AdapterStatus:
        return AdapterStatus.EXPERIMENTAL

    @property
    def file_extensions(self) -> tuple[str, ...]:
        return (".ts",)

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
        return (GRAMMAR_VERSIONS["typescript"], "tsc --noEmit --strict (validation)")

    @property
    def limitations(self) -> tuple[str, ...]:
        return (
            "Classes, interfaces, type aliases, enums, async/await, arrow functions, JSX et template literals non pris en charge en Phase 1.",
            "Le type TypeScript 'number' est mappé vers 'float' en Python avec avertissement TYPE_MAPPING_UNCERTAIN.",
            "La validation appelle tsc --noEmit --strict sans jamais exécuter le code généré.",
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
                "parser_backend": "tree-sitter-typescript" if ts.typescript_grammar_installed else "ts-recursive-descent (fallback)",
                "tree_sitter_installed": ts.typescript_grammar_installed,
            },
        )

    def detect(self, file_path: str, content: str) -> float:
        if file_path.lower().endswith(".ts"):
            return 0.95
        if "function " in content and ("{" in content and ":" in content):
            return 0.65
        return 0.0

    def parse_syntax(self, file_path: str, content: str) -> AnalysisResult:
        return parse_typescript_to_ir(file_path, content)

    def analyze_semantics(self, module: IRModule) -> AnalysisResult:
        return AnalysisResult(
            status="completed",
            source_language=self.language_id,
            file_path=module.path,
            message="Validation structurelle IR effectuée (pas d'analyse sémantique inter-modules en Phase 1).",
            ir_module=module,
        )

    def parse_to_ir(self, file_path: str, content: str) -> AnalysisResult:
        return parse_typescript_to_ir(file_path, content)

    def outline(self, file_path: str, content: str) -> ModuleOutline:
        return outline_typescript(file_path, content)

    def generate_from_ir(self, module: IRModule) -> str:
        code, _ = TypeScriptGenerator().generate(module)
        return code

    def generate_from_ir_with_diagnostics(self, module: IRModule):
        return TypeScriptGenerator().generate(module)

    def validate(self, file_path: str, content: str) -> ValidationReport:
        return validate_typescript_code(file_path, content)

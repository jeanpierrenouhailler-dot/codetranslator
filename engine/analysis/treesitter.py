"""Tree-sitter grammar registry and runtime availability hook.

When `tree_sitter`, `tree_sitter_python`, and `tree_sitter_typescript` are installed
in the Python environment, adapters use the genuine Tree-sitter CST parsers.
When unavailable in minimal sandboxes, adapters transparently report the active
fallback AST parser backend in IR provenance and diagnostics.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

GRAMMAR_VERSIONS: dict[str, str] = {
    "python": "tree-sitter-python>=0.23.6,<0.24",
    "typescript": "tree-sitter-typescript>=0.23.2,<0.24",
}


@dataclass(frozen=True)
class TreeSitterStatus:
    """Explicit runtime availability of Tree-sitter bindings."""

    core_installed: bool
    python_grammar_installed: bool
    typescript_grammar_installed: bool
    python_grammar_spec: str
    typescript_grammar_spec: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "core_installed": self.core_installed,
            "python_grammar_installed": self.python_grammar_installed,
            "typescript_grammar_installed": self.typescript_grammar_installed,
            "python_grammar_spec": self.python_grammar_spec,
            "typescript_grammar_spec": self.typescript_grammar_spec,
        }


def get_tree_sitter_status() -> TreeSitterStatus:
    core_ok = False
    py_ok = False
    ts_ok = False
    try:
        import tree_sitter  # type: ignore[import-not-found]  # noqa: F401

        core_ok = True
    except ImportError:
        core_ok = False

    if core_ok:
        try:
            import tree_sitter_python  # type: ignore[import-not-found]  # noqa: F401

            py_ok = True
        except ImportError:
            py_ok = False
        try:
            import tree_sitter_typescript  # type: ignore[import-not-found]  # noqa: F401

            ts_ok = True
        except ImportError:
            ts_ok = False

    return TreeSitterStatus(
        core_installed=core_ok,
        python_grammar_installed=py_ok,
        typescript_grammar_installed=ts_ok,
        python_grammar_spec=GRAMMAR_VERSIONS["python"],
        typescript_grammar_spec=GRAMMAR_VERSIONS["typescript"],
    )


def create_python_parser() -> Any | None:
    """Return a configured Tree-sitter Python Parser if installed, else None."""
    try:
        import tree_sitter  # type: ignore[import-not-found]
        import tree_sitter_python  # type: ignore[import-not-found]

        lang = tree_sitter.Language(tree_sitter_python.language())
        return tree_sitter.Parser(lang)
    except Exception:
        return None


def create_typescript_parser() -> Any | None:
    """Return a configured Tree-sitter TypeScript Parser if installed, else None."""
    try:
        import tree_sitter  # type: ignore[import-not-found]
        import tree_sitter_typescript  # type: ignore[import-not-found]

        lang = tree_sitter.Language(tree_sitter_typescript.language_typescript())
        return tree_sitter.Parser(lang)
    except Exception:
        return None

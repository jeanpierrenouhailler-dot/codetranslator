"""Languages that share a runtime, and therefore the same equivalence rules.

JavaScript and TypeScript run on the same engine: a TypeScript program without its types is a
JavaScript program. The rules of `engine.validation.semantics` and the sandbox policies are
written once for this runtime, under the name "typescript".
"""

from __future__ import annotations

ECMASCRIPT = frozenset({"typescript", "javascript"})


def runtime(language: str) -> str:
    """The language whose rules apply to `language` at run time."""
    return "typescript" if language in ECMASCRIPT else language

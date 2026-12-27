"""Map source module paths to target paths, keeping the project layout."""

from __future__ import annotations

import keyword
import posixpath
import re
import sys
from dataclasses import dataclass, field

from .graph import _ancestors


@dataclass
class TargetLayout:
    paths: dict[str, str] = field(default_factory=dict)
    renamed: dict[str, str] = field(default_factory=dict)  # source path -> reason
    collisions: dict[str, str] = field(default_factory=dict)  # source path -> conflicting target

    def unique(self, wanted: str, taken: set[str]) -> str:
        """Find a free path for a generated file next to project files."""
        stem, ext = posixpath.splitext(wanted)
        candidate, n = wanted, 2
        lowered = {t.lower() for t in taken}
        while candidate.lower() in lowered:
            candidate, n = f"{stem}_{n}{ext}", n + 1
        return candidate


def _python_identifier(segment: str) -> str:
    name = re.sub(r"\W", "_", segment)
    if not name or name[0].isdigit():
        name = f"m_{name}"
    return f"{name}_" if keyword.iskeyword(name) else name


def plan_layout(
    paths: list[str], source: str, occupied: set[str], target_language: str = "", names: dict[str, str] | None = None,
) -> TargetLayout:
    """`occupied` holds non-module files that keep their path in the target; `names`, the module names the front end
    gave (C#: the namespace and the primary class, which name the Java file)."""
    layout = TargetLayout()
    taken = {p.lower(): p for p in occupied}
    if source == "python" and target_language == "java":
        from .java_layout import java_paths

        targets, layout.renamed = java_paths(paths)
        for path, target in targets.items():
            _claim(layout, taken, path, target)
        return layout
    if source == "python" and target_language == "cpp":
        for path in sorted(paths):  # same folders; the namespace comes from the path
            _claim(layout, taken, path, path.removesuffix(".py") + ".hpp")
        return layout
    if source == "python" and target_language != "rust":
        extension = ".js" if target_language == "javascript" else ".ts"
        for path in sorted(paths):
            stem = path.removesuffix(".py")
            target = (posixpath.join(posixpath.dirname(stem), "index") if stem.endswith("__init__") else stem) + extension
            _claim(layout, taken, path, target)
        return layout

    if source in ("c", "cpp", "python") and target_language == "rust":
        from languages.rust.naming import rust_paths

        targets, layout.renamed = rust_paths(paths, python=source == "python")
        for path, target in targets.items():
            _claim(layout, taken, path, target)
        return layout

    if source == "csharp" and target_language == "java":  # the folders of the namespace, the file of the primary class
        from languages.csharp.frontend import java_path

        for path in sorted(paths):
            name = (names or {}).get(path) or posixpath.splitext(posixpath.basename(path))[0]
            _claim(layout, taken, path, java_path(name, path))
        return layout

    if source == "java" and target_language == "kotlin":  # same folders (the package) and names: Kotlin's convention
        for path in sorted(paths):
            _claim(layout, taken, path, path.removesuffix(".java") + ".kt")
        return layout

    if source == "javascript":  # same folders and names; only the extension changes
        for path in sorted(paths):
            _claim(layout, taken, path, re.sub(r"\.m?js$", ".ts", path))
        return layout

    directories = {d for p in paths for d in _ancestors(p) if d}
    for path in sorted(paths):
        stem = re.sub(r"\.(ts|rb|pl|pm|php|R|r|m|java|cs)$", "", path)  # TypeScript, Ruby, Perl, PHP, R, MATLAB, Java or C#, towards Python
        original = stem.split("/")
        segments = [_python_identifier(s) for s in original]
        if segments[0] in sys.stdlib_module_names:
            segments[0] += "_mod"
        if stem in directories:
            segments[-1] += "_mod"  # foo.py next to a package foo/ would be unreachable
        if segments != original:
            layout.renamed[path] = "Nom de module Python invalide, ou masquant un module standard ou un paquet"
        _claim(layout, taken, path, "/".join(segments) + ".py")
    return layout


def _claim(layout: TargetLayout, taken: dict[str, str], path: str, target: str) -> None:
    previous = taken.get(target.lower())
    if previous is not None:
        layout.collisions[path] = previous
        return
    taken[target.lower()] = path
    layout.paths[path] = target

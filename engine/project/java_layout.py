"""Java targets: one class per module, every class in the default package, so names must be unique."""

from __future__ import annotations

import posixpath

from languages.java.naming import class_name, module_class

# The conformance harness and the classes the generated code relies on cannot be redefined.
_TAKEN_CLASSES = {"harness", "runtests"}


def java_paths(paths: list[str]) -> tuple[dict[str, str], dict[str, str]]:
    """Map each Python module to `dir/Class.java`. Returns (paths, renamed with their reason)."""
    targets: dict[str, str] = {}
    renamed: dict[str, str] = {}
    used: set[str] = set(_TAKEN_CLASSES)
    for path in sorted(paths, key=lambda p: (p.count("/"), p)):  # modules nearest the root keep their name
        name = module_class(path)
        folder = posixpath.dirname(path)  # a package's __init__ stays in its folder, as pkg/Pkg.java
        if name.lower() in used:
            parents = [s for s in posixpath.dirname(path).split("/") if s]
            candidate = class_name("_".join([*parents[-1:], name])) if parents else name
            n = 2
            while candidate.lower() in used:
                candidate, n = f"{name}{n}", n + 1
            renamed[path] = f"Classe {name} déjà prise : les classes Java du paquet par défaut doivent avoir des noms uniques."
            name = candidate
        used.add(name.lower())
        targets[path] = posixpath.join(folder, f"{name}.java")
    return targets, renamed

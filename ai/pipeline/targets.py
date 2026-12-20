"""Steps 1 to 3: find what the deterministic engine cannot translate, and only that."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from engine.diagnostics.models import Diagnostic
from engine.project.elements import Element, Supplement
from engine.project.model import ProjectModel, is_blocking

Build = Callable[[dict[str, Supplement]], ProjectModel]

# Problems that no proposal can solve: the source itself must change.
_SOURCE_PROBLEMS = {"FILE_TOO_LARGE", "ENCODING_UNSUPPORTED", "TARGET_PATH_COLLISION", "SYNTAX_ERROR"}


@dataclass
class Isolation:
    """The elements to replace, or the reason why the module cannot be helped."""

    path: str
    elements: list[Element] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    reason: str | None = None
    rest: str = ""  # target code the engine produces without these elements
    model: ProjectModel | None = None

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(e.name for e in self.elements)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path, "eligible": self.reason is None, "reason": self.reason,
            "elements": [{"name": e.name, "kind": e.kind, "start": e.start, "end": e.end} for e in self.elements],
            "diagnostics": [d.to_dict() for d in self.diagnostics],
        }


def isolate(build: Build, accepted: dict[str, Supplement], path: str, initial: tuple[str, ...] = ()) -> Isolation:
    """Hide the blocking elements one after the other until the engine translates the rest."""
    others = {p: s for p, s in accepted.items() if p != path}
    result = Isolation(path)
    names = list(dict.fromkeys(initial))
    for _ in range(200):
        model = build({**others, path: Supplement(tuple(names), "")} if names else others)
        result.model = model
        elements = model.elements.get(path, [])
        if not elements:
            result.reason = "Le fichier source ne peut pas être découpé en éléments."
            result.diagnostics += model.diagnostics.get(path, [])
            return result
        code, diagnostics = model.generate(path)
        blocking = [d for d in diagnostics if is_blocking(d)]
        result.elements = [e for e in elements if e.name in names]
        if code is not None:
            result.rest = code
            break
        known = {(d.code, d.message) for d in result.diagnostics}
        result.diagnostics += [d for d in blocking if (d.code, d.message) not in known]
        if stuck := next((d for d in blocking if d.code in _SOURCE_PROBLEMS), None):
            result.reason = f"Le problème vient du fichier source : {stuck.message}"
            return result
        added = _concerned(blocking, elements, names, model, path)
        if not added:
            detail = blocking[0].message if blocking else "cause inconnue"
            result.reason = f"Le blocage ne se rattache à aucune fonction ni classe : {detail}"
            return result
        names += added
    if any(e.kind == "code" for e in result.elements):
        result.reason = "Le blocage se trouve dans du code de premier niveau, hors de toute fonction ou classe."
    elif not result.elements:
        result.reason = "Le moteur traduit déjà ce module."
    return result


def _concerned(blocking: list[Diagnostic], elements: list[Element], names: list[str], model: ProjectModel, path: str) -> list[str]:
    added: list[str] = []
    for diagnostic in blocking:
        line = diagnostic.location.start.line if diagnostic.location else None
        if line is None:
            continue
        element = next((e for e in elements if e.start <= line <= e.end), None)
        if element and element.name not in names and element.name not in added:
            added.append(element.name)
    for name in list(added):  # hiding an import also hides the elements that use it
        if name.startswith("import "):
            added += [e.name for e in _users(model, path, name, elements) if e.name not in names and e.name not in added]
    return added


def _users(model: ProjectModel, path: str, import_name: str, elements: list[Element]) -> list[Element]:
    import re

    item = next(e for e in elements if e.name == import_name)
    lines = model.texts[path].split("\n")
    words = set(re.findall(r"[A-Za-z_]\w*", "\n".join(lines[item.start - 1:item.end]))) - {"import", "from", "as", "type"}
    return [
        e for e in elements
        if e.kind != "import" and words & set(re.findall(r"[A-Za-z_]\w*", "\n".join(lines[e.start - 1:e.end])))
    ]

"""Source → target correspondences, observed while the real generator writes the target code.

No generator, IR or rule is changed. The module is translated as usual first; that result is the
reference. The same IR is then generated a second time while the methods of the generator classes
are wrapped: every call that receives an IR node records the text it produced (its return value, or
the lines it appended to a buffer it was given). A node corresponds to a part of the target code only
when that text is found, unchanged apart from indentation, in the final code, inside the part already
found for the node that called it. Nothing is inferred from line numbers.

The traced code must be identical to the reference translation; otherwise no correspondence is given.
Contract: ``translation-mapping`` 1.0.0 (``shared/schemas/translation-mapping.v1.0.0.schema.json``).
"""

from __future__ import annotations

import functools
import importlib
import inspect
import pkgutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from engine.core import TranslationEngine
from engine.ir.schema import CURRENT_IR_VERSION
from engine.translation import TranslationRequest
from languages.registry import LanguageRegistry

CONTRACT = "translation-mapping"
CONTRACT_VERSION = "1.0.0"
METHOD = (
    "Texte écrit par le générateur pour chaque nœud de l'IR, retrouvé tel quel (à l'indentation près) "
    "dans le code cible, à l'intérieur de la partie trouvée pour le nœud qui l'englobe."
)

# Nodes whose text is a whole part of the program (a line or several).
_BLOCK_NODES = {
    "IRFunction": "function",
    "IRMethod": "method",
    "IRClass": "class",
    "IRStatement": "statement",
    "IRVariable": "variable",
    "IRConstant": "constant",
    "IRImport": "import",
    "IRCondition": "condition",
    "IRLoop": "loop",
    "IRReturn": "return",
    "IRException": "exception",
}
# Nodes whose text is a fragment of a line: kept only when found exactly once.
_FRAGMENT_NODES = {"IRExpression": "expression", "IRParameter": "parameter"}


@dataclass
class _Call:
    node: Any
    parent: _Call | None
    text: str | None = None
    found: tuple[str, int, int, int | None, int | None] | None = None  # state, first, last (0-based, exclusive), columns
    done: bool = False
    children: list[_Call] = field(default_factory=list)


def _generator_classes() -> list[type]:
    import languages

    classes: list[type] = []
    for info in pkgutil.walk_packages(languages.__path__, "languages."):
        try:
            module = importlib.import_module(info.name)
        except Exception:  # noqa: BLE001 - a module that does not import is not a generator in use
            continue
        for value in vars(module).values():
            if inspect.isclass(value) and value.__module__ == module.__name__ and callable(getattr(value, "generate", None)):
                classes.append(value)
    return classes


def _is_node(value: Any) -> bool:
    return (
        type(value).__module__ == "engine.ir.schema"
        and hasattr(value, "id")
        and hasattr(value, "location")
        and type(value).__name__ in (_BLOCK_NODES.keys() | _FRAGMENT_NODES.keys())
    )


def _text_of(value: Any, nested: bool = False) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value and all(isinstance(item, str) for item in value):
        return "\n".join(value)
    if isinstance(value, tuple) and value and not nested:
        return _text_of(value[0], True)
    code = getattr(value, "code", None)
    return code if isinstance(code, str) else None


@contextmanager
def _traced(calls: list[_Call]) -> Iterator[None]:
    stack: list[_Call] = []

    def wrap(function: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(function)
        def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
            node = next((a for a in args if _is_node(a)), None)
            if node is None:
                return function(self, *args, **kwargs)
            buffers = [a for a in args if isinstance(a, list) and all(isinstance(x, str) for x in a)]
            sizes = [len(b) for b in buffers]
            call = _Call(node, stack[-1] if stack else None)
            if call.parent is not None:
                call.parent.children.append(call)
            calls.append(call)
            stack.append(call)
            try:
                result = function(self, *args, **kwargs)
            finally:
                stack.pop()
            text = _text_of(result)
            if text is None:
                added = [line for buffer, size in zip(buffers, sizes, strict=True) for line in buffer[size:]]
                text = "\n".join(added) if added else None
            call.text = text
            call.done = True
            return result

        return wrapper

    originals: list[tuple[type, str, Any]] = []
    try:
        for cls in _generator_classes():
            for name, value in list(vars(cls).items()):
                if inspect.isfunction(value) and name not in ("__init__", "generate"):
                    originals.append((cls, name, value))
                    setattr(cls, name, wrap(value))
        yield
    finally:
        for cls, name, value in originals:
            setattr(cls, name, value)


class _Locator:
    def __init__(self, code: str) -> None:
        self.lines = code.split("\n")
        self.stripped = [line.strip() for line in self.lines]

    def locate(self, call: _Call) -> tuple[str, int, int, int | None, int | None] | None:
        """Where the text of `call` is: ('exact', …) or ('partial', …) for the enclosing part, or None."""
        if call.found is not None or not call.done:
            return call.found
        low, high = 0, len(self.lines)
        enclosing: tuple[str, int, int, int | None, int | None] | None = None
        if call.parent is not None:
            parent = self.locate(call.parent)
            if parent is None:
                return None
            low, high = parent[1], parent[2]
            enclosing = ("partial", low, high, None, None)
        text = call.text or ""
        block = [line.strip() for line in text.split("\n") if line.strip()]
        fragment = type(call.node).__name__ in _FRAGMENT_NODES
        hits: list[tuple[int, int, int | None, int | None]] = []
        if block and not fragment:
            rows = [i for i in range(low, high) if self.stripped[i]]
            size = len(block)
            for start in range(len(rows) - size + 1):
                if all(self.stripped[rows[start + k]] == block[k] for k in range(size)):
                    hits.append((rows[start], rows[start + size - 1] + 1, None, None))
        if not hits and len(block) == 1:
            piece = text.strip()
            places = [(i, col) for i in range(low, high) for col in _occurrences(self.lines[i], piece)]
            if len(places) == 1:
                row, col = places[0]
                hits = [(row, row + 1, col + 1, col + 1 + len(piece))]
            elif places:
                hits = [(-1, -1, None, None)] * 2  # several places: not pinned
        if len(hits) == 1:
            call.found = ("exact", *hits[0])
        else:
            call.found = None if fragment else enclosing
        return call.found


def _occurrences(line: str, piece: str) -> list[int]:
    found: list[int] = []
    start = line.find(piece)
    while piece and start != -1:
        found.append(start)
        start = line.find(piece, start + 1)
    return found


def _source(node: Any) -> dict[str, Any] | None:
    loc = node.location
    if loc is None:
        return None
    return {
        "start": {"line": loc.start.line, "column": loc.start.column},
        "end": {"line": loc.end.line, "column": loc.end.column},
    }


def _entries(calls: list[_Call], code: str) -> list[dict[str, Any]]:
    locator = _Locator(code)
    by_node: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for call in calls:
        node = call.node
        if node.location is None:
            continue
        found = locator.locate(call)
        kind_name = type(node).__name__
        fragment = kind_name in _FRAGMENT_NODES
        if fragment and (found is None or found[0] != "exact"):
            continue
        entry = by_node.get(node.id)
        if entry is None:
            parent = call.parent
            while parent is not None and parent.node.location is None:
                parent = parent.parent
            entry = {
                "ir_id": node.id,
                "node_type": _BLOCK_NODES.get(kind_name) or _FRAGMENT_NODES[kind_name],
                "kind": getattr(node, "kind", None) or getattr(node, "loop_kind", None),
                "name": getattr(node, "name", None) if isinstance(getattr(node, "name", None), str) else None,
                "source": _source(node),
                "parent": parent.node.id if parent is not None else None,
                "_exact": [],
                "_partial": [],
            }
            by_node[node.id] = entry
            order.append(node.id)
        if found is not None:
            target = {"start_line": found[1] + 1, "end_line": found[2]}
            if found[3] is not None and found[4] is not None:
                target["start_column"] = found[3]
                target["end_column"] = found[4]
            bucket = entry["_exact"] if found[0] == "exact" else entry["_partial"]
            if target not in bucket:
                bucket.append(target)
    result: list[dict[str, Any]] = []
    for node_id in order:
        entry = by_node[node_id]
        exact, partial = _merge(entry.pop("_exact")), entry.pop("_partial")
        if len(exact) > 1:
            entry["state"], entry["targets"] = "multiple", sorted(exact, key=lambda t: (t["start_line"], t.get("start_column", 0)))
        elif exact:
            entry["state"], entry["targets"] = "exact", exact
        elif partial:
            entry["state"], entry["targets"] = "partial", partial[:1]
        else:
            entry["state"], entry["targets"] = "unavailable", []
        if entry["node_type"] in _FRAGMENT_NODES.values() and entry["state"] != "exact":
            # A fragment is shown only where it is pinned to one place.
            continue
        result.append(entry)
    return result


def _ids(value: Any, out: list[str]) -> list[str]:
    if isinstance(value, dict):
        if isinstance(value.get("id"), str):
            out.append(value["id"])
        for item in value.values():
            _ids(item, out)
    elif isinstance(value, list):
        for item in value:
            _ids(item, out)
    return out


def _renamed(value: Any, names: dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: _renamed(item, names) for key, item in value.items()}
    if isinstance(value, list):
        return [_renamed(item, names) for item in value]
    if isinstance(value, str):
        return names.get(value, value)
    return value


def _id_map(reference: dict[str, Any], traced: dict[str, Any]) -> dict[str, str] | None:
    """Ids of the traced analysis → ids of the reference one, when both IRs are the same but for their ids.

    Some parsers number their nodes with a counter that runs on between two analyses in one process: the
    second analysis then has other ids. Nodes are paired in document order, and the pairing is kept only if
    renaming the traced IR gives back the reference IR exactly.
    """
    ours, theirs = _ids(traced, []), _ids(reference, [])
    if len(ours) != len(theirs):
        return None
    names: dict[str, str] = {}
    for mine, other in zip(ours, theirs):
        if names.setdefault(mine, other) != other:
            return None
    return names if _renamed(traced, names) == reference else None


def _merge(targets: list[dict[str, int]]) -> list[dict[str, int]]:
    """One target per place: a part of a line found by one call and the whole line by another are the same place."""
    whole = {(t["start_line"], t["end_line"]) for t in targets if "start_column" not in t}
    kept = [t for t in targets if "start_column" not in t or (t["start_line"], t["end_line"]) not in whole]
    return kept


def _summary(entries: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"exact": 0, "partial": 0, "multiple": 0, "unavailable": 0}
    for entry in entries:
        if entry["node_type"] not in _FRAGMENT_NODES.values():
            counts[entry["state"]] += 1
    return counts


def translation_mapping(registry: LanguageRegistry, request: TranslationRequest) -> tuple[int, dict[str, Any]]:
    engine = TranslationEngine(registry)
    reference = engine.preview_translation(request)
    base: dict[str, Any] = {
        "contract": CONTRACT,
        "version": CONTRACT_VERSION,
        "ir_version": CURRENT_IR_VERSION,
        "method": METHOD,
        "source_language": request.source_language,
        "target_language": request.target_language,
        "translation_status": reference.status,
        "translated_code": reference.translated_code,
        "entries": [],
        "summary": {"exact": 0, "partial": 0, "multiple": 0, "unavailable": 0},
    }
    if reference.status == "unavailable":
        return 501, {**base, "status": "not_translated", "reason": "Sens de traduction indisponible."}
    if reference.translated_code is None:
        return 200, {**base, "status": "not_translated", "reason": "Le moteur n'a pas produit de code cible : il n'y a rien à faire correspondre."}

    source = registry.get(request.source_language)
    analysis = source.parse_to_ir(request.file_path, request.content)
    if analysis.ir_module is None:
        return 200, {**base, "status": "unavailable", "reason": "La seconde analyse n'a pas produit d'IR."}
    calls: list[_Call] = []
    try:
        with _traced(calls):
            traced, _ = engine.generate_module(analysis.ir_module, request.target_language)
    except Exception as exc:  # noqa: BLE001 - the reference translation stands; only the correspondences are lost
        return 200, {**base, "status": "unavailable", "reason": f"Le suivi du générateur a échoué ({type(exc).__name__})."}
    if traced != reference.translated_code:
        return 200, {**base, "status": "unavailable", "reason": "Le code produit pendant le suivi diffère de la traduction : aucune correspondance n'est donnée."}
    names = _id_map(reference.ir_module or {}, analysis.ir_module.to_dict())
    if names is None:
        return 200, {**base, "status": "unavailable", "reason": "La seconde analyse n'a pas donné la même IR que la traduction : aucune correspondance n'est donnée."}
    try:
        entries = _entries(calls, traced)
        for entry in entries:
            entry["ir_id"] = names[entry["ir_id"]]
            if entry["parent"] is not None:
                entry["parent"] = names[entry["parent"]]
    except Exception as exc:  # noqa: BLE001 - same as above
        return 200, {**base, "status": "unavailable", "reason": f"Le calcul des correspondances a échoué ({type(exc).__name__})."}
    return 200, {**base, "status": "available", "reason": None, "entries": entries, "summary": _summary(entries)}

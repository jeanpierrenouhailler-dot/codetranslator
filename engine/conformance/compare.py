"""Compare observations of the source and the target.

A normalization is applied only when both languages express the same thing
differently. Every rule that was needed is named in the result: an outcome that
needed one is reported as "normalized", never as "identical".
"""

from __future__ import annotations

import math
import re
from typing import Any

RULES = {
    "INTEGRAL_FLOAT": (
        "Python distingue 5.0 et 5, pas la cible : TypeScript n'a qu'un type number, Java convertit en double un entier "
        "passé là où Python annonce un float. Les deux valeurs sont numériquement égales."
    ),
    "NEGATIVE_ZERO": "JavaScript produit -0 là où un entier Python vaut 0 ; les deux sont égaux pour la comparaison numérique.",
    "UNDEFINED_VALUE": "JavaScript distingue undefined et null ; Python n'a que None, notamment quand une fonction ne retourne rien.",
    "BOOLEAN_TEXT": "print affiche True/False en Python, console.log affiche true/false.",
    "NULL_TEXT": "print affiche None en Python, console.log affiche null ou undefined.",
    "INTEGRAL_FLOAT_TEXT": "Le même nombre entier s'écrit 5 d'un côté et 5.0 de l'autre (console.log écrit 5 ; Java écrit 5.0 pour un double).",
    "EXCEPTION_TYPE": "Les types d'exception n'ont pas de correspondance exacte ; seul le message est comparé.",
    "PERL_NUMBER": (
        "Perl n'a qu'une sorte de nombre : il range 5 tantôt comme entier, tantôt comme flottant, sans différence visible "
        "pour le programme (5 s'affiche 5 dans les deux cas). Python distingue 5 et 5.0 : les deux valeurs sont égales."
    ),
    "DIE_EXIT_STATUS": (
        "Un die non attrapé termine Perl avec le code $! (le dernier errno, souvent 2 après le chargement d'un module) "
        "ou 255 ; la traduction termine avec 255. Le message d'erreur, identique des deux côtés, est comparé à la place."
    ),
    "OCTAVE_USAGE_TEXT": (
        "Octave ajoute à l'erreur « Invalid call to f » le texte d'aide de f (« Correct usage is: … »), tiré de sa "
        "documentation ; la traduction s'arrête à cette première phrase, seule comparée."
    ),
    "UNDEFINED_BEHAVIOUR": (
        "Le C a un comportement indéfini (arrêté par les sanitizers de gcc) là où Rust s'arrête par un panic : "
        "la nature de l'erreur (dépassement, division par zéro, indice hors limites) est comparée."
    ),
}


def _number(value: dict[str, Any]) -> int | float:
    text = value["v"]
    return int(text, 16) if "0x" in text else float(text)


def same_value(a: dict[str, Any], b: dict[str, Any], rules: set[str]) -> bool | None:
    """True, False, or None when a value cannot be observed."""
    if "opaque" in (a["t"], b["t"]):
        return None
    if {a["t"], b["t"]} <= {"int", "float"}:
        x, y = _number(a), _number(b)
        if isinstance(x, float) and isinstance(y, float) and math.isnan(x) and math.isnan(y):
            return True
        if x != y:
            return False
        if "-0.0" in (a["v"], b["v"]) and a["v"] != b["v"]:
            rules.add("NEGATIVE_ZERO")
        elif a.get("integral") != b.get("integral"):
            rules.add("INTEGRAL_FLOAT")
        return True
    if a["t"] != b["t"]:
        return False
    if a["t"] == "null":
        if a.get("undefined") != b.get("undefined"):
            rules.add("UNDEFINED_VALUE")
        return True
    if a["t"] == "array":
        if len(a["v"]) != len(b["v"]):
            return False
        pairs = list(zip(a["v"], b["v"], strict=True))
    elif a["t"] == "map":  # PHP: an array whose keys are not 0, 1, 2…: ordered (key, value) pairs
        if len(a["v"]) != len(b["v"]):
            return False
        pairs = [pair for x, y in zip(a["v"], b["v"], strict=True) for pair in ((x[0], y[0]), (x[1], y[1]))]
    elif a["t"] == "rlist":  # R: a list, its items and its names
        if len(a["v"]) != len(b["v"]) or a.get("names") != b.get("names"):
            return False
        pairs = list(zip(a["v"], b["v"], strict=True))
    elif a["t"] == "mval":  # MATLAB: class, size, fields, then the items (values themselves in a cell or a structure)
        x, y = a["v"], b["v"]
        if {k: v for k, v in x.items() if k != "items"} != {k: v for k, v in y.items() if k != "items"}:
            return False
        if x["class"] not in ("cell", "struct"):
            return bool(x.get("items") == y.get("items"))
        if len(x["items"]) != len(y["items"]):
            return False
        pairs = list(zip(x["items"], y["items"], strict=True))
    elif a["t"] == "object":
        if set(a["v"]) != set(b["v"]):
            return False
        pairs = [(a["v"][k], b["v"][k]) for k in a["v"]]
    else:
        return bool(a["v"] == b["v"])
    results = [same_value(x, y, rules) for x, y in pairs]
    return False if False in results else None if None in results else True


_TEXT_RULES = (
    ("BOOLEAN_TEXT", re.compile(r"\b(True|False)\b"), lambda m: m[0].lower()),
    ("NULL_TEXT", re.compile(r"\b(None|undefined)\b"), lambda _: "null"),
    ("INTEGRAL_FLOAT_TEXT", re.compile(r"(?<![\w.])(-?\d+)\.0(?![\d.])"), lambda m: m[1]),
)


def same_text(a: str, b: str, rules: set[str]) -> bool:
    """Compare raw texts first; then apply the rules one by one, and keep those that were needed."""
    if a == b:
        return True
    used = set()
    for name, pattern, replacement in _TEXT_RULES:
        x, y = pattern.sub(replacement, a), pattern.sub(replacement, b)
        if (x, y) != (a, b):
            used.add(name)
        a, b = x, y
        if a == b:
            rules |= used
            return True
    return False


class _Rules(set[str]):
    """The rules a comparison needed. Strict (Ruby or Perl to Python: two languages with the same values), only the
    rules of `allowed` are: another rule that would be needed makes the part different.

    `renamed`: the name a rule takes for this pair of languages (Perl: an integral float is PERL_NUMBER)."""

    def __init__(self, strict: bool, allowed: frozenset[str] = frozenset(), renamed: dict[str, str] | None = None) -> None:
        super().__init__()
        self.strict, self.allowed, self.renamed = strict, allowed, renamed or {}

    def keep(self, needed: set[str], differences: list[str], part: str) -> None:
        needed = {self.renamed.get(rule, rule) for rule in needed}
        if self.strict and needed - self.allowed:
            if part not in differences:
                differences.append(part)
        else:
            self.update(needed)


def _rules(strict: bool | str) -> _Rules:
    """strict: False, True, or "perl" (strict, except that 5 and 5.0 are the same Perl number)."""
    if strict == "perl":
        return _Rules(True, frozenset({"PERL_NUMBER", "DIE_EXIT_STATUS"}), {"INTEGRAL_FLOAT": "PERL_NUMBER"})
    if strict == "matlab":
        return _Rules(True, frozenset({"OCTAVE_USAGE_TEXT"}))
    return _Rules(bool(strict))


def compare_calls(source: dict[str, Any], target: dict[str, Any], strict: bool | str = False) -> dict[str, Any]:
    """Compare one call: result or exception, printed text, and mutated arguments."""
    rules = _rules(strict)
    differences: list[str] = []
    unknown: list[str] = []
    if ("error" in source) != ("error" in target):
        differences.append("exception")
    elif "error" in source:
        if source["error"]["message"] != target["error"]["message"]:
            differences.append("exception_message")
        elif source["error"].get("usage"):  # MATLAB: Octave's help text after « Invalid call to f », left out
            rules.keep({"OCTAVE_USAGE_TEXT"}, differences, "exception_message")
        elif (source["error"]["name"], target["error"]["name"]) == ("UndefinedBehaviour", "Panic"):
            rules.keep({"UNDEFINED_BEHAVIOUR"}, differences, "exception_type")
        elif source["error"]["name"] != target["error"]["name"]:
            rules.keep({"EXCEPTION_TYPE"}, differences, "exception_type")
    else:
        needed: set[str] = set()
        same = same_value(source["value"], target["value"], needed)
        if same is None:
            unknown.append("valeur retournée non observable")
        elif not same:
            differences.append("value")
        else:
            rules.keep(needed, differences, "value")
    needed = set()
    if not same_text(source["stdout"], target["stdout"], needed):
        differences.append("stdout")
    rules.keep(needed, differences, "stdout")
    for before, after in zip(source["args_after"], target["args_after"], strict=True):
        needed = set()
        if before["t"] in ("array", "object", "map", "rlist", "rvec", "mval") and same_value(before, after, needed) is False and "arguments" not in differences:
            differences.append("arguments")
        elif before["t"] == "ref" and "arguments" not in differences:  # C++: a variable passed by reference, after the call
            if after.get("t") != "ref" or same_value(before["v"], after["v"], needed) is False:
                differences.append("arguments")
        rules.keep(needed, differences, "arguments")
    return _outcome(differences, unknown, rules)


def compare_runs(source: dict[str, Any], target: dict[str, Any], strict: bool | str = False) -> dict[str, Any]:
    """Compare two program runs: exit code, standard output and file changes."""
    rules = _rules(strict)
    differences: list[str] = []
    if source["status"] != target["status"]:
        differences.append("status")
    if source["exit_code"] != target["exit_code"]:
        died = source["exit_code"] not in (0, None) and target["exit_code"] == 255 and bool(source.get("stderr"))
        if "DIE_EXIT_STATUS" in rules.allowed and died and source.get("stderr") == target.get("stderr"):
            rules.keep({"DIE_EXIT_STATUS"}, differences, "exit_code")
        else:
            differences.append("exit_code")
    needed: set[str] = set()
    if not same_text(source["stdout"], target["stdout"], needed):
        differences.append("stdout")
    rules.keep(needed, differences, "stdout")
    if source["file_changes"] != target["file_changes"]:
        differences.append("files")
    return _outcome(differences, [], rules)


def _outcome(differences: list[str], unknown: list[str], rules: set[str]) -> dict[str, Any]:
    if differences:
        outcome = "different"
    elif unknown:
        outcome = "not_comparable"
    else:
        outcome = "normalized" if rules else "identical"
    return {"outcome": outcome, "differences": differences, "rules": sorted(rules), "reason": "; ".join(unknown)}

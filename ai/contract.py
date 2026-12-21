"""Versioned contract of the answers. An answer that does not match exactly is rejected."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

CONTRACT_VERSION = "1.0.0"
_SCHEMAS = Path(__file__).resolve().parents[1] / "shared" / "schemas"
_NAMES = {"proposal": "ai-proposal", "explanation": "ai-explanation"}


class ContractError(ValueError):
    """The answer is malformed or incomplete."""


def schema_for(kind: str, request: dict[str, Any]) -> dict[str, Any]:
    """The published schema, narrowed to one request."""
    schema: dict[str, Any] = copy.deepcopy(json.loads((_SCHEMAS / f"{_NAMES[kind]}.v{CONTRACT_VERSION}.schema.json").read_text(encoding="utf-8")))
    for key in ("$schema", "title"):
        schema.pop(key, None)
    for key in ("request_id", "source_language", "target_language"):
        if key in schema["properties"]:
            schema["properties"][key] = {"type": "string", "enum": [request[key]]}
    if "source_elements" in schema["properties"]:
        schema["properties"]["source_elements"]["items"] = {"type": "string", "enum": list(request["source_elements"])}
    return schema


def parse_answer(text: str, schema: dict[str, Any]) -> dict[str, Any]:
    """Parse and check an answer. No repair and no guess: a wrong answer is an error."""
    try:
        value: dict[str, Any] = json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ContractError(f"La réponse n'est pas un JSON valide : {exc}") from exc
    problems: list[str] = []
    _check(value, schema, "réponse", problems)
    if problems:
        raise ContractError(" ; ".join(problems[:5]))
    return value


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("clé répétée")
    return dict(pairs)


def _check(value: Any, schema: dict[str, Any], where: str, problems: list[str]) -> None:
    kind = schema["type"]
    if kind == "object":
        if not isinstance(value, dict):
            problems.append(f"{where} : objet attendu")
            return
        missing = [k for k in schema["required"] if k not in value]
        unknown = [k for k in value if k not in schema["properties"]]
        if missing:
            problems.append(f"{where} incomplète, champs manquants : {', '.join(missing)}")
        if unknown:
            problems.append(f"{where}, champs inconnus : {', '.join(unknown)[:200]}")
        for key, part in schema["properties"].items():
            if key in value:
                _check(value[key], part, key, problems)
    elif kind == "array":
        if not isinstance(value, list):
            problems.append(f"{where} : liste attendue")
        elif not schema["minItems"] <= len(value) <= schema["maxItems"]:
            problems.append(f"{where} : {len(value)} élément(s), attendu entre {schema['minItems']} et {schema['maxItems']}")
        else:
            for item in value:
                _check(item, schema["items"], where, problems)
    elif not isinstance(value, str):
        problems.append(f"{where} : texte attendu")
    elif "enum" in schema:
        if value not in schema["enum"]:
            problems.append(f"{where} : valeur inattendue « {value[:80]} »")
    elif len(value.strip()) < schema["minLength"] or len(value) > schema["maxLength"]:
        problems.append(f"{where} : texte vide ou trop long")

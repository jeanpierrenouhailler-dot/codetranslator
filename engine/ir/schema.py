"""Typed, versioned Intermediate Representation (IR) schema v0.3.0.

v0.2.0 added structured assignment targets, loop initializers/updates/bindings,
literal types, array/index expressions and comment preservation.
v0.3.0 adds what multi-file translation needs: import bindings with aliases,
resolved inter-module references, exported variables and guarded entry points.
Every new field is optional, so v0.1.0 and v0.2.0 documents migrate losslessly.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from engine.diagnostics.models import Diagnostic, SourceLocation

CURRENT_IR_VERSION = "0.3.0"


def generate_stable_id(kind: str, qualified_name: str, file_path: str = "") -> str:
    """Create a deterministic, stable element identifier."""
    digest = hashlib.sha256(f"{kind}:{file_path}:{qualified_name}".encode("utf-8")).hexdigest()
    return f"{kind}_{digest[:16]}"


@dataclass(frozen=True)
class ProvenanceMetadata:
    """Tracks the origin, parser version, and AI involvement of an IR element."""

    source_language: str
    adapter_id: str
    adapter_version: str
    parser: str = "unspecified"
    generated_at: str = ""
    ai_assisted: bool = False
    ai_provider_id: str | None = None
    confidence: float = 1.0
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_language": self.source_language,
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "parser": self.parser,
            "generated_at": self.generated_at,
            "ai_assisted": self.ai_assisted,
            "ai_provider_id": self.ai_provider_id,
            "confidence": self.confidence,
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProvenanceMetadata:
        return cls(
            source_language=str(data["source_language"]),
            adapter_id=str(data["adapter_id"]),
            adapter_version=str(data["adapter_version"]),
            parser=str(data.get("parser", "unspecified")),
            generated_at=str(data.get("generated_at", "")),
            ai_assisted=bool(data.get("ai_assisted", False)),
            ai_provider_id=data.get("ai_provider_id"),
            confidence=float(data.get("confidence", 1.0)),
            notes=tuple(str(n) for n in data.get("notes", [])),
        )


@dataclass(frozen=True)
class IRType:
    """Language-independent type descriptor."""

    id: str
    name: str
    kind: str = "named"  # primitive | named | generic | union | optional | callable | unknown
    type_args: tuple[IRType, ...] = ()
    nullable: bool = False
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "type_args": [arg.to_dict() for arg in self.type_args],
            "nullable": self.nullable,
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRType:
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            kind=str(data.get("kind", "named")),
            type_args=tuple(IRType.from_dict(a) for a in data.get("type_args", [])),
            nullable=bool(data.get("nullable", False)),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRDependency:
    """External package or module dependency required by an IR module."""

    id: str
    name: str
    version_constraint: str | None = None
    scope: str = "runtime"  # runtime | dev | optional | stdlib
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version_constraint": self.version_constraint,
            "scope": self.scope,
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRDependency:
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            version_constraint=data.get("version_constraint"),
            scope=str(data.get("scope", "runtime")),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRImportBinding:
    """One imported symbol, its local name, and the symbol id it resolves to."""

    name: str
    local_name: str
    symbol_ref: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "local_name": self.local_name, "symbol_ref": self.symbol_ref}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRImportBinding:
        return cls(
            name=str(data["name"]),
            local_name=str(data.get("local_name") or data["name"]),
            symbol_ref=data.get("symbol_ref"),
        )


@dataclass(frozen=True)
class IRImport:
    """Import directive referencing a module, symbol, or wildcard."""

    id: str
    source: str
    symbols: tuple[str, ...] = ()
    alias: str | None = None
    is_relative: bool = False
    dependency_ref: str | None = None
    location: SourceLocation | None = None
    import_kind: str = "symbols"  # symbols | namespace | default | side_effect
    level: int = 0  # number of leading dots of a Python relative import
    bindings: tuple[IRImportBinding, ...] = ()
    resolved_path: str | None = None  # source-project path of the imported module
    target_specifier: str | None = None  # specifier to emit in the target language
    deferred: bool = False  # emitted after definitions to survive an import cycle

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "symbols": list(self.symbols),
            "alias": self.alias,
            "is_relative": self.is_relative,
            "dependency_ref": self.dependency_ref,
            "location": self.location.to_dict() if self.location else None,
            "import_kind": self.import_kind,
            "level": self.level,
            "bindings": [b.to_dict() for b in self.bindings],
            "resolved_path": self.resolved_path,
            "target_specifier": self.target_specifier,
            "deferred": self.deferred,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRImport:
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            source=str(data["source"]),
            symbols=tuple(str(s) for s in data.get("symbols", [])),
            alias=data.get("alias"),
            is_relative=bool(data.get("is_relative", False)),
            dependency_ref=data.get("dependency_ref"),
            location=SourceLocation.from_dict(loc) if loc else None,
            import_kind=str(data.get("import_kind", "symbols")),
            level=int(data.get("level", 0)),
            bindings=tuple(IRImportBinding.from_dict(b) for b in data.get("bindings", [])),
            resolved_path=data.get("resolved_path"),
            target_specifier=data.get("target_specifier"),
            deferred=bool(data.get("deferred", False)),
        )


@dataclass(frozen=True)
class IRExpression:
    """Typed expression node."""

    id: str
    kind: str  # literal | identifier | call | binary | unary | member | array | index | raw
    raw: str = ""
    value_type: IRType | None = None
    operator: str | None = None
    operands: tuple[IRExpression, ...] = ()
    target_ref: str | None = None
    callee: str | None = None
    literal_type: str | None = None  # int | float | string | bool | null
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "raw": self.raw,
            "value_type": self.value_type.to_dict() if self.value_type else None,
            "operator": self.operator,
            "operands": [op.to_dict() for op in self.operands],
            "target_ref": self.target_ref,
            "callee": self.callee,
            "literal_type": self.literal_type,
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRExpression:
        vt = data.get("value_type")
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            kind=str(data["kind"]),
            raw=str(data.get("raw", "")),
            value_type=IRType.from_dict(vt) if vt else None,
            operator=data.get("operator"),
            operands=tuple(IRExpression.from_dict(op) for op in data.get("operands", [])),
            target_ref=data.get("target_ref"),
            callee=data.get("callee"),
            literal_type=data.get("literal_type"),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRParameter:
    """Function or method parameter."""

    id: str
    name: str
    type_ref: IRType | None = None
    default_value: IRExpression | None = None
    is_variadic: bool = False
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "type_ref": self.type_ref.to_dict() if self.type_ref else None,
            "default_value": self.default_value.to_dict() if self.default_value else None,
            "is_variadic": self.is_variadic,
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRParameter:
        tr = data.get("type_ref")
        dv = data.get("default_value")
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            type_ref=IRType.from_dict(tr) if tr else None,
            default_value=IRExpression.from_dict(dv) if dv else None,
            is_variadic=bool(data.get("is_variadic", False)),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRVariable:
    """Mutable variable declaration."""

    id: str
    name: str
    type_ref: IRType | None = None
    initializer: IRExpression | None = None
    mutable: bool = True
    scope: str = "local"  # module | local | field
    location: SourceLocation | None = None
    exported: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "type_ref": self.type_ref.to_dict() if self.type_ref else None,
            "initializer": self.initializer.to_dict() if self.initializer else None,
            "mutable": self.mutable,
            "scope": self.scope,
            "location": self.location.to_dict() if self.location else None,
            "exported": self.exported,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRVariable:
        tr = data.get("type_ref")
        init = data.get("initializer")
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            type_ref=IRType.from_dict(tr) if tr else None,
            initializer=IRExpression.from_dict(init) if init else None,
            mutable=bool(data.get("mutable", True)),
            scope=str(data.get("scope", "local")),
            location=SourceLocation.from_dict(loc) if loc else None,
            exported=bool(data.get("exported", False)),
        )


@dataclass(frozen=True)
class IRConstant:
    """Immutable constant declaration."""

    id: str
    name: str
    value: IRExpression
    type_ref: IRType | None = None
    exported: bool = False
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "value": self.value.to_dict(),
            "type_ref": self.type_ref.to_dict() if self.type_ref else None,
            "exported": self.exported,
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRConstant:
        tr = data.get("type_ref")
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            value=IRExpression.from_dict(data["value"]),
            type_ref=IRType.from_dict(tr) if tr else None,
            exported=bool(data.get("exported", False)),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRReturn:
    """Return statement node."""

    id: str
    value: IRExpression | None = None
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "node_type": "return",
            "value": self.value.to_dict() if self.value else None,
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRReturn:
        val = data.get("value")
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            value=IRExpression.from_dict(val) if val else None,
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRStatement:
    """Generic instruction or statement node wrapping control-flow or expression actions."""

    id: str
    kind: str  # expression | assignment | return | condition | loop | exception | declaration | break | continue | comment | raw
    expression: IRExpression | None = None
    target: IRExpression | None = None
    operator: str | None = None
    return_stmt: IRReturn | None = None
    condition_stmt: IRCondition | None = None
    loop_stmt: IRLoop | None = None
    exception_stmt: IRException | None = None
    variable_decl: IRVariable | None = None
    text: str | None = None
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "expression": self.expression.to_dict() if self.expression else None,
            "target": self.target.to_dict() if self.target else None,
            "operator": self.operator,
            "return_stmt": self.return_stmt.to_dict() if self.return_stmt else None,
            "condition_stmt": self.condition_stmt.to_dict() if self.condition_stmt else None,
            "loop_stmt": self.loop_stmt.to_dict() if self.loop_stmt else None,
            "exception_stmt": self.exception_stmt.to_dict() if self.exception_stmt else None,
            "variable_decl": self.variable_decl.to_dict() if self.variable_decl else None,
            "text": self.text,
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRStatement:
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            kind=str(data["kind"]),
            expression=IRExpression.from_dict(data["expression"]) if data.get("expression") else None,
            target=IRExpression.from_dict(data["target"]) if data.get("target") else None,
            operator=data.get("operator"),
            return_stmt=IRReturn.from_dict(data["return_stmt"]) if data.get("return_stmt") else None,
            condition_stmt=IRCondition.from_dict(data["condition_stmt"]) if data.get("condition_stmt") else None,
            loop_stmt=IRLoop.from_dict(data["loop_stmt"]) if data.get("loop_stmt") else None,
            exception_stmt=IRException.from_dict(data["exception_stmt"]) if data.get("exception_stmt") else None,
            variable_decl=IRVariable.from_dict(data["variable_decl"]) if data.get("variable_decl") else None,
            text=data.get("text"),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRCondition:
    """Conditional branching node (if / else-if / else)."""

    id: str
    test: IRExpression
    consequent: tuple[IRStatement, ...] = ()
    alternate: tuple[IRStatement, ...] = ()
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "node_type": "condition",
            "test": self.test.to_dict(),
            "consequent": [s.to_dict() for s in self.consequent],
            "alternate": [s.to_dict() for s in self.alternate],
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRCondition:
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            test=IRExpression.from_dict(data["test"]),
            consequent=tuple(IRStatement.from_dict(s) for s in data.get("consequent", [])),
            alternate=tuple(IRStatement.from_dict(s) for s in data.get("alternate", [])),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRLoop:
    """Looping construct (for / for-each / while / do-while)."""

    id: str
    loop_kind: str  # for | foreach | while | do_while
    condition: IRExpression | None = None
    iterable: IRExpression | None = None
    binding_name: str | None = None
    init_stmt: IRStatement | None = None
    update_stmt: IRStatement | None = None
    body: tuple[IRStatement, ...] = ()
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "node_type": "loop",
            "loop_kind": self.loop_kind,
            "condition": self.condition.to_dict() if self.condition else None,
            "iterable": self.iterable.to_dict() if self.iterable else None,
            "binding_name": self.binding_name,
            "init_stmt": self.init_stmt.to_dict() if self.init_stmt else None,
            "update_stmt": self.update_stmt.to_dict() if self.update_stmt else None,
            "body": [s.to_dict() for s in self.body],
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRLoop:
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            loop_kind=str(data["loop_kind"]),
            condition=IRExpression.from_dict(data["condition"]) if data.get("condition") else None,
            iterable=IRExpression.from_dict(data["iterable"]) if data.get("iterable") else None,
            binding_name=data.get("binding_name"),
            init_stmt=IRStatement.from_dict(data["init_stmt"]) if data.get("init_stmt") else None,
            update_stmt=IRStatement.from_dict(data["update_stmt"]) if data.get("update_stmt") else None,
            body=tuple(IRStatement.from_dict(s) for s in data.get("body", [])),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRException:
    """Exception handling or throw/raise node."""

    id: str
    action: str  # try_catch | raise
    error_type: IRType | None = None
    binding_name: str | None = None
    message_expr: IRExpression | None = None
    try_body: tuple[IRStatement, ...] = ()
    catch_body: tuple[IRStatement, ...] = ()
    finally_body: tuple[IRStatement, ...] = ()
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "node_type": "exception",
            "action": self.action,
            "error_type": self.error_type.to_dict() if self.error_type else None,
            "binding_name": self.binding_name,
            "message_expr": self.message_expr.to_dict() if self.message_expr else None,
            "try_body": [s.to_dict() for s in self.try_body],
            "catch_body": [s.to_dict() for s in self.catch_body],
            "finally_body": [s.to_dict() for s in self.finally_body],
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRException:
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            action=str(data["action"]),
            error_type=IRType.from_dict(data["error_type"]) if data.get("error_type") else None,
            binding_name=data.get("binding_name"),
            message_expr=IRExpression.from_dict(data["message_expr"]) if data.get("message_expr") else None,
            try_body=tuple(IRStatement.from_dict(s) for s in data.get("try_body", [])),
            catch_body=tuple(IRStatement.from_dict(s) for s in data.get("catch_body", [])),
            finally_body=tuple(IRStatement.from_dict(s) for s in data.get("finally_body", [])),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRFunction:
    """Top-level function declaration."""

    id: str
    name: str
    parameters: tuple[IRParameter, ...] = ()
    return_type: IRType | None = None
    body: tuple[IRStatement, ...] = ()
    is_async: bool = False
    exported: bool = False
    docstring: str | None = None
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "parameters": [p.to_dict() for p in self.parameters],
            "return_type": self.return_type.to_dict() if self.return_type else None,
            "body": [s.to_dict() for s in self.body],
            "is_async": self.is_async,
            "exported": self.exported,
            "docstring": self.docstring,
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRFunction:
        rt = data.get("return_type")
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            parameters=tuple(IRParameter.from_dict(p) for p in data.get("parameters", [])),
            return_type=IRType.from_dict(rt) if rt else None,
            body=tuple(IRStatement.from_dict(s) for s in data.get("body", [])),
            is_async=bool(data.get("is_async", False)),
            exported=bool(data.get("exported", False)),
            docstring=data.get("docstring"),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRMethod:
    """Method belonging to an IRClass."""

    id: str
    name: str
    visibility: str = "public"
    is_static: bool = False
    is_async: bool = False
    parameters: tuple[IRParameter, ...] = ()
    return_type: IRType | None = None
    body: tuple[IRStatement, ...] = ()
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "visibility": self.visibility,
            "is_static": self.is_static,
            "is_async": self.is_async,
            "parameters": [p.to_dict() for p in self.parameters],
            "return_type": self.return_type.to_dict() if self.return_type else None,
            "body": [s.to_dict() for s in self.body],
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRMethod:
        rt = data.get("return_type")
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            visibility=str(data.get("visibility", "public")),
            is_static=bool(data.get("is_static", False)),
            is_async=bool(data.get("is_async", False)),
            parameters=tuple(IRParameter.from_dict(p) for p in data.get("parameters", [])),
            return_type=IRType.from_dict(rt) if rt else None,
            body=tuple(IRStatement.from_dict(s) for s in data.get("body", [])),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRClass:
    """Class or structured type declaration."""

    id: str
    name: str
    base_types: tuple[IRType, ...] = ()
    fields: tuple[IRVariable, ...] = ()
    methods: tuple[IRMethod, ...] = ()
    exported: bool = False
    docstring: str | None = None
    location: SourceLocation | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "base_types": [b.to_dict() for b in self.base_types],
            "fields": [f.to_dict() for f in self.fields],
            "methods": [m.to_dict() for m in self.methods],
            "exported": self.exported,
            "docstring": self.docstring,
            "location": self.location.to_dict() if self.location else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRClass:
        loc = data.get("location")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            base_types=tuple(IRType.from_dict(b) for b in data.get("base_types", [])),
            fields=tuple(IRVariable.from_dict(f) for f in data.get("fields", [])),
            methods=tuple(IRMethod.from_dict(m) for m in data.get("methods", [])),
            exported=bool(data.get("exported", False)),
            docstring=data.get("docstring"),
            location=SourceLocation.from_dict(loc) if loc else None,
        )


@dataclass(frozen=True)
class IRModule:
    """Top-level versioned IR document representing a single source file/module."""

    id: str
    name: str
    path: str
    provenance: ProvenanceMetadata
    schema_version: str = CURRENT_IR_VERSION
    imports: tuple[IRImport, ...] = ()
    dependencies: tuple[IRDependency, ...] = ()
    types: tuple[IRType, ...] = ()
    constants: tuple[IRConstant, ...] = ()
    variables: tuple[IRVariable, ...] = ()
    functions: tuple[IRFunction, ...] = ()
    classes: tuple[IRClass, ...] = ()
    statements: tuple[IRStatement, ...] = ()
    comments: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    location: SourceLocation | None = None
    entry_statements: tuple[IRStatement, ...] = ()  # run only when the module is the program

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "name": self.name,
            "path": self.path,
            "provenance": self.provenance.to_dict(),
            "imports": [i.to_dict() for i in self.imports],
            "dependencies": [d.to_dict() for d in self.dependencies],
            "types": [t.to_dict() for t in self.types],
            "constants": [c.to_dict() for c in self.constants],
            "variables": [v.to_dict() for v in self.variables],
            "functions": [f.to_dict() for f in self.functions],
            "classes": [c.to_dict() for c in self.classes],
            "statements": [s.to_dict() for s in self.statements],
            "comments": list(self.comments),
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "location": self.location.to_dict() if self.location else None,
            "entry_statements": [s.to_dict() for s in self.entry_statements],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRModule:
        loc = data.get("location")
        return cls(
            schema_version=str(data["schema_version"]),
            id=str(data["id"]),
            name=str(data["name"]),
            path=str(data["path"]),
            provenance=ProvenanceMetadata.from_dict(data["provenance"]),
            imports=tuple(IRImport.from_dict(i) for i in data.get("imports", [])),
            dependencies=tuple(IRDependency.from_dict(d) for d in data.get("dependencies", [])),
            types=tuple(IRType.from_dict(t) for t in data.get("types", [])),
            constants=tuple(IRConstant.from_dict(c) for c in data.get("constants", [])),
            variables=tuple(IRVariable.from_dict(v) for v in data.get("variables", [])),
            functions=tuple(IRFunction.from_dict(f) for f in data.get("functions", [])),
            classes=tuple(IRClass.from_dict(c) for c in data.get("classes", [])),
            statements=tuple(IRStatement.from_dict(s) for s in data.get("statements", [])),
            comments=tuple(str(c) for c in data.get("comments", [])),
            diagnostics=tuple(Diagnostic.from_dict(d) for d in data.get("diagnostics", [])),
            location=SourceLocation.from_dict(loc) if loc else None,
            entry_statements=tuple(IRStatement.from_dict(s) for s in data.get("entry_statements", [])),
        )

"""Automated Phase 0 unit and conformance tests for CodeTranslator IR v0.1.0."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from engine.diagnostics.errors import IRValidationError
from engine.ir import (
    CURRENT_IR_VERSION,
    IRClass,
    IRCondition,
    IRConstant,
    IRDependency,
    IRException,
    IRExpression,
    IRFunction,
    IRImport,
    IRLoop,
    IRMethod,
    IRModule,
    IRParameter,
    IRReturn,
    IRStatement,
    IRType,
    IRVariable,
    ProvenanceMetadata,
    deserialize_module,
    generate_stable_id,
    migrate_ir_dict,
    register_migration,
    serialize_module,
    validate_module,
    validate_module_dict,
)


def _sample_module() -> IRModule:
    dep = IRDependency(id="dep_1", name="math", scope="stdlib")
    imp = IRImport(id="imp_1", source="math", symbols=("sqrt",), dependency_ref="dep_1")
    t_num = IRType(id="type_1", name="float64", kind="primitive")
    lit = IRExpression(id="expr_1", kind="literal", raw="1.0", value_type=t_num)
    const = IRConstant(id="const_1", name="SCALE", value=lit, type_ref=t_num, exported=True)
    var = IRVariable(id="var_1", name="acc", type_ref=t_num, initializer=lit)
    param = IRParameter(id="param_1", name="x", type_ref=t_num)
    ret = IRStatement(
        id="stmt_ret",
        kind="return",
        return_stmt=IRReturn(id="ret_1", value=lit),
    )
    cond = IRStatement(
        id="stmt_cond",
        kind="condition",
        condition_stmt=IRCondition(
            id="cond_1",
            test=lit,
            consequent=(ret,),
            alternate=(),
        ),
    )
    loop = IRStatement(
        id="stmt_loop",
        kind="loop",
        loop_stmt=IRLoop(id="loop_1", loop_kind="while", condition=lit, body=()),
    )
    exc = IRStatement(
        id="stmt_exc",
        kind="exception",
        exception_stmt=IRException(id="exc_1", action="try_catch", try_body=(), catch_body=()),
    )
    fn = IRFunction(
        id="fn_1",
        name="compute",
        parameters=(param,),
        return_type=t_num,
        body=(cond, loop, exc),
        exported=True,
    )
    method = IRMethod(id="meth_1", name="run", visibility="public", body=())
    cls = IRClass(id="cls_1", name="Runner", fields=(), methods=(method,), exported=True)
    return IRModule(
        id=generate_stable_id("module", "demo", "src/demo.py"),
        name="demo",
        path="src/demo.py",
        provenance=ProvenanceMetadata(
            source_language="demo-exp",
            adapter_id="demo-exp",
            adapter_version="0.1.0-exp",
        ),
        dependencies=(dep,),
        imports=(imp,),
        types=(t_num,),
        constants=(const,),
        variables=(var,),
        functions=(fn,),
        classes=(cls,),
    )


class TestIRSchemaAndValidation(unittest.TestCase):
    def test_roundtrip_serialization(self) -> None:
        module = _sample_module()
        serialized = serialize_module(module)
        restored = deserialize_module(serialized)
        self.assertEqual(restored.schema_version, CURRENT_IR_VERSION)
        self.assertEqual(restored.id, module.id)
        self.assertEqual(len(restored.functions), 1)
        self.assertEqual(len(restored.classes), 1)

    def test_shared_example_json_is_valid(self) -> None:
        example_path = Path("shared/schemas/example_ir_module.json")
        raw = example_path.read_text(encoding="utf-8")
        module = deserialize_module(raw)
        bag = validate_module(module)
        self.assertFalse(bag.has_errors, msg=str(bag.to_list()))

    def test_rejects_broken_dependency_reference(self) -> None:
        module = _sample_module()
        bad_import = IRImport(id="imp_bad", source="unknown", dependency_ref="dep_missing")
        bad_module = IRModule(
            id=module.id,
            name=module.name,
            path=module.path,
            provenance=module.provenance,
            imports=(bad_import,),
        )
        bag = validate_module(bad_module)
        self.assertTrue(bag.has_errors)
        codes = {d.code for d in bag.items}
        self.assertIn("IR_BROKEN_REF", codes)

    def test_rejects_duplicate_ids(self) -> None:
        module = _sample_module()
        dup_const = IRConstant(
            id=module.id,
            name="BAD",
            value=IRExpression(id="e_dup", kind="literal", raw="0"),
        )
        bad = IRModule(
            id=module.id,
            name=module.name,
            path=module.path,
            provenance=module.provenance,
            constants=(dup_const,),
        )
        bag = validate_module(bad)
        self.assertTrue(bag.has_errors)
        self.assertIn("IR_DUPLICATE_ID", {d.code for d in bag.items})

    def test_rejects_invalid_json_and_missing_fields(self) -> None:
        with self.assertRaises(IRValidationError):
            deserialize_module("{not valid json")
        bag = validate_module_dict({"schema_version": CURRENT_IR_VERSION})
        self.assertTrue(bag.has_errors)
        self.assertIn("IR_MISSING_FIELD", {d.code for d in bag.items})

    def test_migration_path_forward(self) -> None:
        register_migration("0.0.1", "0.1.0", lambda d: {**d, "diagnostics": []})
        payload = json.loads(Path("shared/schemas/example_ir_module.json").read_text(encoding="utf-8"))
        payload["schema_version"] = "0.0.1"
        migrated = migrate_ir_dict(payload, CURRENT_IR_VERSION)
        self.assertEqual(migrated["schema_version"], CURRENT_IR_VERSION)


if __name__ == "__main__":
    unittest.main()

# Représentation intermédiaire (IR v0.1.0)

Le schéma IR (`engine/ir/schema.py` et `shared/schemas/ir.v0.1.0.schema.json`) modélise 17 structures typées :

Module, Import, Function, Parameter, Variable, Constant, Type, Class, Method, Expression, Statement, Return, Condition, Loop, Exception, Dependency, et ProvenanceMetadata.

## Garanties

- Version de schéma explicite (`schema_version = "0.1.0"`).
- Identifiants déterministes et unicité vérifiée.
- Références croisées (ex. `Import.dependency_ref` → `Dependency.id`).
- Localisations source optionnelles validées.
- Sérialisation JSON déterministe (`sort_keys=True`).
- Registre de migrations ascendantes (`register_migration`, `migrate_ir_dict`).

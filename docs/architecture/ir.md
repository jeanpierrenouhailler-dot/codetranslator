# Représentation intermédiaire (IR v0.3.0)

Le schéma IR (`engine/ir/schema.py` et `shared/schemas/ir.v0.1.0.schema.json`) modélise 17 structures typées :

Module, Import, Function, Parameter, Variable, Constant, Type, Class, Method, Expression, Statement, Return, Condition, Loop, Exception, Dependency, et ProvenanceMetadata.

Le schéma JSON publié dans `shared/schemas/` décrit la v0.1.0. Pour les versions suivantes, `engine/ir/schema.py` fait foi.

## Ajouts de la v0.3.0

- `Import` : nature, niveau relatif, liaisons (`IRImportBinding`), chemin résolu, spécificateur cible.
- `Module.entry_statements` : contenu du bloc `if __name__ == "__main__"`.
- `engine/ir/project.py` : symboles identifiés par module et relations entre modules.

## Garanties

- Version de schéma explicite (`schema_version = "0.3.0"`).
- Identifiants déterministes et unicité vérifiée.
- Références croisées (ex. `Import.dependency_ref` → `Dependency.id`).
- Localisations source optionnelles validées.
- Sérialisation JSON déterministe (`sort_keys=True`).
- Registre de migrations ascendantes (`register_migration`, `migrate_ir_dict`).

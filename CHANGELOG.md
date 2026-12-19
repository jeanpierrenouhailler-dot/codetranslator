# Changelog

## 0.2.0 — 2026-12-19 (Phase 1 : Moteur réel Python ↔ TypeScript)

- Unification d'une source de vérité unique côté Python (`engine/cli.py`) appelée par la passerelle Express (`server.ts`) et par FastAPI (`backend/api/app.py`).
- Évolution rétrocompatible de l'IR vers `v0.2.0` avec migration automatique depuis `v0.1.0`.
- Ajout des adaptateurs réels `languages/python/` (analyseur AST + générateur + validateur `ast.parse`) et `languages/typescript/` (lexer/parser récursif + générateur + validateur `tsc --noEmit --strict`).
- Ajout du hook Tree-sitter (`engine/analysis/treesitter.py`) et des grammaires épinglées dans `pyproject.toml`.
- Ajout d'un corpus permanent de 34 scénarios bidirectionnels (`tests/corpus_phase1.py`) et de 11 cas bloquants non pris en charge/erreurs de syntaxe.
- Branchement complet de l'interface React/Monaco sur la traduction bidirectionnelle, l'inspecteur IR, les diagnostics et la validation cible.

## 0.1.0 — 2026-12-19 (Phase 0 : Fondations architecturales)

- Création du monorepo (`apps/`, `backend/`, `engine/`, `languages/`, `ai/`, `sandbox/`, `shared/schemas/`, `tests/`, `docs/`).
- Définition du schéma IR versionné `0.1.0` (17 structures typées, validation, sérialisation déterministe, registre de migrations).
- Ajout du contrat `LanguageAdapter`, du registre et du connecteur expérimental `demo-exp`.
- Ajout des contrats IA optionnels désactivés par défaut et des politiques de sécurité Sandbox.
- Initialisation de SQLite local-first avec migrations reproductibles.
- Implémentation de l'API `/api/v1` (référence FastAPI + pont live Express/`node:sqlite`).
- Création de l'interface React/TypeScript/Monaco en mode clair et sombre.
- Ajout des tests Python automatisés et de la configuration CI GitHub Actions.

# Changelog

## 0.1.0 — 2026-12-19 (Phase 0 : Fondations architecturales)

- Création du monorepo (`apps/`, `backend/`, `engine/`, `languages/`, `ai/`, `sandbox/`, `shared/schemas/`, `tests/`, `docs/`).
- Définition du schéma IR versionné `0.1.0` (17 structures typées, validation, sérialisation déterministe, registre de migrations).
- Ajout du contrat `LanguageAdapter`, du registre et du connecteur expérimental `demo-exp`.
- Ajout des contrats IA optionnels désactivés par défaut et des politiques de sécurité Sandbox.
- Initialisation de SQLite local-first avec migrations reproductibles.
- Implémentation de l'API `/api/v1` (référence FastAPI + pont live Express/`node:sqlite`).
- Création de l'interface React/TypeScript/Monaco en mode clair et sombre.
- Ajout des tests Python automatisés et de la configuration CI GitHub Actions.

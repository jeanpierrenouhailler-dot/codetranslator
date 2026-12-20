# Vue d'ensemble de l'architecture

CodeTranslator suit une architecture modulaire découplée orientée **local-first** :

1. **Présentation** (`src/`, `apps/web/`, `apps/desktop/`) : communique uniquement via `/api/v1`.
2. **API & services** (`backend/`, `server.ts`) : validation d'entrées, confinement de chemins, persistance SQLite.
3. **Moteur central** (`engine/`) : IR typée, diagnostics, contrats d'analyse/traduction/validation. Ne dépend ni du frontend ni de l'IA.
4. **Connecteurs** (`languages/`) : implémentent `LanguageAdapter` et s'enregistrent dans `LanguageRegistry`.
5. **IA optionnelle** (`ai/`) : désactivée par défaut, encapsulée derrière `AIProvider` et `AIOrchestrator`.
6. **Sandbox** (`sandbox/`) : interface `SandboxRunner`, backend Bubblewrap et politiques `ExecutionPolicy`.

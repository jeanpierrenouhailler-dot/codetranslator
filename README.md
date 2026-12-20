# CodeTranslator

Plateforme open source local-first destinée à traduire du code informatique d'un langage de programmation vers un autre.

> **Statut Phase 4** : CodeTranslator traduit un sous-ensemble de Python et de TypeScript, dans les deux sens, pour un fichier ou un projet complet. Ce qu'il ne sait pas traduire est bloqué et expliqué. **Un projet exporté n'est pas prouvé équivalent : testez-le.** Sous Linux x86-64, l'onglet **Validation** exécute la source et la cible dans une sandbox et signale leurs différences ; ailleurs, l'exécution est refusée.

Une **assistance IA** facultative, désactivée par défaut, peut proposer du code pour les éléments bloqués, avec un modèle local Ollama. Chaque proposition est vérifiée, puis vous l'acceptez ou la refusez. Voir [l'assistance IA](docs/architecture/ai.md).

Pour migrer un projet, ouvrez l'espace **Projets**. Voir [la migration de projets](docs/architecture/projects.md).

## Architecture du monorepo

- `src/` (et `apps/web/README.md`) : Interface React + TypeScript + Tailwind v4 + Monaco Editor.
- `apps/desktop/` : Squelette Tauri 2 avec permissions minimales.
- `server.ts` : Serveur Express + `node:sqlite` implémentant `/api/v1` en direct pour l'aperçu local.
- `backend/` : Architecture Python FastAPI + SQLite (`api`, `application`, `projects`, `persistence`).
- `engine/` : Cœur modulaire Python sans dépendance frontend ni IA (`core`, `ir`, `analysis`, `project`, `translation`, `validation`, `diagnostics`).
- `languages/` : Contrat `LanguageAdapter`, registre, matrice de compatibilité et connecteur expérimental `demo-exp`.
- `ai/` : Assistance IA facultative : fournisseurs, protection des données, contrôle des propositions.
- `sandbox/` : Exécution isolée (Bubblewrap, seccomp, cgroups) et politiques par langage. Voir [la sandbox](docs/architecture/security.md).
- `shared/schemas/` : Schémas JSON Schema versionnés et exemple IR v0.1.0.
- `examples/projects/` : Cinq projets de démonstration multi-fichiers.
- `tests/` : Tests unitaires, sécurité, IR, connecteurs et persistance SQLite.
- `docs/` : Documentation d'architecture, feuille de route et ADR.

## Commandes principales

```bash
# Dépendances (--legacy-peer-deps contourne un conflit de versions entre paquets)
npm install --legacy-peer-deps

# Serveur de développement Web + API SQLite (port 3000)
npm run dev

# Vérification TypeScript
npm run lint

# Build frontend
npm run build

# Tests automatisés Python (nécessitent les dépendances npm et Node.js >= 22.18)
npm run test:python

# API FastAPI (si FastAPI et Uvicorn sont installés)
uvicorn backend.api.main:app --reload --port 8000
```

## Licence

MIT — voir `LICENSE`.

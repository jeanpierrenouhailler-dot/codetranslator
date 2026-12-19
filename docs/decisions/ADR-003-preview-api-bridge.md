# ADR-003 : Double exposition API en environnement d'aperçu

- **Statut** : Acceptée
- **Contexte** : L'environnement d'exécution Web hébergé ne dispose pas des dépendances Python FastAPI/Uvicorn préinstallées.
- **Décision** : Conserver la référence complète Python FastAPI (`backend/`) conforme au cahier des charges, et fournir un pont Node.js/Express + `node:sqlite` (`server.ts`) implémentant exactement le même contrat `/api/v1` pour l'aperçu temps réel sur le port `3000`.
- **Conséquences** : Aperçu interactif réel sans données simulées, tout en préservant l'architecture Python/FastAPI du dépôt.

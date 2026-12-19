# ADR-003 : Passerelle unique vers le moteur Python

- **Statut** : Mise à jour (Phase 1)
- **Contexte** : L'environnement d'exécution Web hébergé ne dispose pas des dépendances Python FastAPI/Uvicorn préinstallées, tout en disposant de Python 3.11.
- **Décision** : Supprimer toute logique moteur dupliquée dans `server.ts`. Toute analyse, traduction Python ↔ TypeScript, validation IR, déclaration de capacités, registre de connecteurs et matrice de compatibilité provient **exclusivement** du moteur Python (`python3 -m engine.cli` et `backend/api/app.py`). `server.ts` agit uniquement comme passerelle HTTP locale et couche SQLite (via appel `execFile` sans shell avec timeout strict).
- **Conséquences** : Une seule source de vérité pour les traitements métier, les diagnostics et les statuts du moteur.

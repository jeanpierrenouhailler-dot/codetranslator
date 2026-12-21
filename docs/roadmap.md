# Feuille de route

- **Phase 0 (terminée)** : Fondations architecturales, IR v0.1.0, contrats, SQLite, API `/api/v1`, UI React/Monaco, tests et documentation.
- **Phase 1 (terminée)** : Premier couple de connecteurs réels Python ↔ TypeScript, validé par un corpus de conformité.
- **Phase 2 (terminée)** : Traduction multi-fichiers, graphe de dépendances, comparaison et export. Voir `docs/architecture/projects.md`.
- **Phase 3 (terminée)** : Sandbox isolée sous Linux x86-64, validation source et cible, rapport de conformité. Voir `docs/architecture/security.md`.
- **Phase 4 (terminée)** : Assistance IA facultative, locale par défaut, aux propositions vérifiées. Voir `docs/architecture/ai.md`.
- **Phase 4.1 (terminée, validée sous réserve)** : Consolidation du moteur : suite de conformité et matrice fondée sur ses résultats, API locale fermée par défaut, `tsc` en sandbox, validation locale en une commande, mesures, paquet Debian et préversion 0.5.1. Voir `docs/audit/` et `CONTEXT.md`.
- **Phase 5** : spécification à venir.
- **À planifier** : Fenêtre de bureau (Tauri). Ressources de l'interface (Monaco, polices) servies localement. Backend Podman sans privilège, puis macOS et Windows. Classes, dictionnaires et équivalents de bibliothèques démontrés.

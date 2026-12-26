# Feuille de route

- **Phase 0 (terminée)** : Fondations architecturales, IR v0.1.0, contrats, SQLite, API `/api/v1`, UI React/Monaco, tests et documentation.
- **Phase 1 (terminée)** : Premier couple de connecteurs réels Python ↔ TypeScript, validé par un corpus de conformité.
- **Phase 2 (terminée)** : Traduction multi-fichiers, graphe de dépendances, comparaison et export. Voir `docs/architecture/projects.md`.
- **Phase 3 (terminée)** : Sandbox isolée sous Linux x86-64, validation source et cible, rapport de conformité. Voir `docs/architecture/security.md`.
- **Phase 4 (terminée)** : Assistance IA facultative, locale par défaut, aux propositions vérifiées. Voir `docs/architecture/ai.md`.
- **Phase 4.1 (terminée, validée sous réserve)** : Consolidation du moteur : suite de conformité et matrice fondée sur ses résultats, API locale fermée par défaut, `tsc` en sandbox, validation locale en une commande, mesures, paquet Debian et préversion 0.5.1. Voir `docs/audit/` et `CONTEXT.md`.
- **Phase 5** (en cours) : traduire tous les couples que la machine de développement permet, un à la fois, chacun avec sa suite de conformité. Fait : Python → JavaScript (0.6.0), Python → Java (0.7.0), Python → C++ (0.8.0), JavaScript → TypeScript (0.9.0, premier nouveau langage source), C → Rust (0.10.0), C++ → Rust (0.11.0), Ruby → Python (0.12.0, premier langage dynamique en source), Perl → Python (0.13.0), Java → Kotlin (0.14.0, après installation de kotlinc), PHP → Python (0.15.0, après installation de php-cli), R → Python (0.16.0, après installation de r-base-core), MATLAB → Python (0.17.0, après installation de GNU Octave, qui sert de référence). Demande une installation : C# → Java (.NET).
- **À planifier** : Fenêtre de bureau (Tauri). Ressources de l'interface (Monaco, polices) servies localement. Backend Podman sans privilège, puis macOS et Windows. Classes, dictionnaires et équivalents de bibliothèques démontrés.

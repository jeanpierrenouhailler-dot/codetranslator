# ADR-001 : Architecture local-first avec SQLite

- **Statut** : Acceptée
- **Décision** : Utiliser SQLite pour toute la persistance locale (`projects`, `project_files`, `translation_jobs`, `translation_reports`, `language_configurations`, `application_settings`).
- **Conséquences** : Fonctionnement hors-ligne garanti, aucune dépendance cloud obligatoire, migrations versionnées explicites.

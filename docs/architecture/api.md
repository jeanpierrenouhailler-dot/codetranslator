# Contrat API v1 (`/api/v1`)

- `GET /api/v1/health`
- `GET /api/v1/languages`
- `GET /api/v1/languages/compatibility`
- `POST /api/v1/projects`
- `GET /api/v1/projects`
- `GET /api/v1/projects/{id}`
- `DELETE /api/v1/projects/{id}`
- `GET /api/v1/translation/capabilities`
- `POST /api/v1/translation/analyze`
- `POST /api/v1/translation/preview` (journalisé en SQLite)
- `GET /api/v1/history`
- `GET /api/v1/settings` & `PUT /api/v1/settings`
- `GET /api/v1/ir/example` & `POST /api/v1/ir/validate`

## Projets importés (Phase 2, passerelle Express uniquement)

| Route | Rôle |
|---|---|
| `GET /projects/demos` | Projets de démonstration |
| `POST /projects/import` | `kind` : `local`, `git`, `github` (avec `confirm_download`), `demo` |
| `POST /projects/import/zip?name=` | Archive brute, `application/zip`, 50 Mo maximum |
| `GET /projects/{id}/overview` | Projet, analyse, traduction, dernier export |
| `POST /projects/{id}/analyze` | Nouvelle analyse, `target_language` optionnel |
| `POST /projects/{id}/translate` | Répond `202` ; `resume` reprend les fichiers déjà traités |
| `GET /projects/{id}/progress` | Progression |
| `POST /projects/{id}/cancel` | Annulation, effective entre deux fichiers |
| `GET /projects/{id}/comparison`, `/diff?path=`, `/report` | Comparaison, diff d'un fichier, rapport |
| `POST /projects/{id}/export` | Nouveau répertoire ; `destination` optionnelle |
| `GET /projects/{id}/export.zip` | Dernier export |

Les erreurs ont la forme `{ "error", "code" }`. L'import `local` ou `git` et la `destination` d'export ne sont acceptés que depuis la machine locale.

## Validation en sandbox (Phase 3, passerelle Express uniquement)

| Route | Rôle |
|---|---|
| `GET /sandbox` | Backends évalués, auto-test, politiques, plateformes |
| `POST /projects/{id}/validate` | Répond `202`. Exige `confirm_execution: true` ; `cases` optionnel : `[{"path", "function", "args"}]` |
| `GET /projects/{id}/validation-progress` | Étape en cours, erreur éventuelle |
| `GET /projects/{id}/validation` | Rapport de conformité, en JSON et en Markdown |
| `POST /projects/{id}/cancel` | Arrête aussi une validation |
| `POST /validation/snippet` | Valide un seul fichier ; fermer la connexion arrête l'exécution |

L'exécution n'est acceptée que depuis la machine locale (`403 LOCAL_ONLY`), une seule à la fois (`409 BUSY`). Sans sandbox, le rapport a le verdict `refused` et aucun contrôle n'y est marqué réussi.

Les routes des projets et de la validation n'existent pas encore dans la référence FastAPI.

La référence FastAPI (`backend/api/app.py`) expose automatiquement OpenAPI sur `/api/v1/openapi.json` et Swagger sur `/api/v1/docs`.

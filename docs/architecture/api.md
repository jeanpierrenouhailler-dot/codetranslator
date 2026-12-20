# Contrat API v1 (`/api/v1`)

Accès : la passerelle Express écoute sur `127.0.0.1`, accepte seulement les noms `localhost`, `127.0.0.1` et `[::1]`, et
refuse une origine étrangère (403 `HOST_REFUSED`, `ORIGIN_REFUSED`). Sur une autre adresse, chaque requête porte le jeton
(`Authorization: Bearer …` ou le cookie posé par `/?token=…`), sinon 401 `ACCESS_TOKEN_REQUIRED`. Un JSON invalide reçoit
400 `BAD_REQUEST`.

`GET /api/v1/languages/compatibility` : chaque paire couverte par la suite de conformité porte un champ `verification`
(niveau, cas réussis, état `SUPPORTED`, `PARTIAL`, `UNSUPPORTED` ou `NOT_VERIFIED` par construction). Le champ
`conformance_tests_passed` concerne la paire entière : il reste faux.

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

## Assistance IA (Phase 4, passerelle Express uniquement)

| Route | Rôle |
|---|---|
| `POST /ai/status` | Fournisseurs et modèles. Accepte des réglages non enregistrés ; ne contacte rien si l'IA est désactivée |
| `POST /projects/{id}/ai/overview` | Fichiers concernés, code accepté, historique, journal |
| `POST /projects/{id}/ai/prepare` | `kind` : `translate`, `fix`, `explain` ; `path` ; `based_on` optionnel. Rend le contenu exact, sans l'envoyer |
| `POST /projects/{id}/ai/run` | `request_id`. Répond `202`. Pour un envoi distant, `confirm_remote` doit valoir le `digest` de la demande |
| `GET /projects/{id}/ai-progress` | Étape en cours, erreur éventuelle |
| `POST /projects/{id}/ai/record` | Une demande, avec ses contrôles |
| `POST /projects/{id}/ai/accept` | `accept_differences: true` si un contrôle de comportement a échoué |
| `POST /projects/{id}/ai/refuse`, `/rollback`, `/clear` | Refus, retrait du code d'un fichier (`path`), effacement de l'historique |
| `POST /projects/{id}/cancel` | Annule aussi une demande à l'IA |

Ces routes et les réglages de l'IA ne sont acceptés que depuis la machine locale (`403 LOCAL_ONLY`).

Les routes des projets, de la validation et de l'assistance n'existent pas encore dans la référence FastAPI.

La référence FastAPI (`backend/api/app.py`) expose automatiquement OpenAPI sur `/api/v1/openapi.json` et Swagger sur `/api/v1/docs`.

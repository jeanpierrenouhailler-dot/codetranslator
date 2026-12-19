# Contrat API v1 (`/api/v1`)

- `GET /api/v1/health`
- `GET /api/v1/languages`
- `GET /api/v1/languages/compatibility`
- `POST /api/v1/projects`
- `GET /api/v1/projects`
- `GET /api/v1/projects/{id}`
- `DELETE /api/v1/projects/{id}`
- `GET /api/v1/translation/capabilities`
- `POST /api/v1/translation/analyze` (retourne `501 unavailable` en Phase 0)
- `POST /api/v1/translation/preview` (retourne `501 unavailable` en Phase 0, journalisé en SQLite)
- `GET /api/v1/history`
- `GET /api/v1/settings` & `PUT /api/v1/settings`
- `GET /api/v1/ir/example` & `POST /api/v1/ir/validate`

La référence FastAPI (`backend/api/app.py`) expose automatiquement OpenAPI sur `/api/v1/openapi.json` et Swagger sur `/api/v1/docs`.

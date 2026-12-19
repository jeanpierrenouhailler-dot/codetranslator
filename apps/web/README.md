# CodeTranslator — Application Web (`apps/web`)

Dans cet environnement de monorepo hybride, les sources React/TypeScript/Monaco actives sont servies depuis `/src` (et compilées par Vite depuis la racine `/` afin de garantir l'aperçu temps réel sur le port `3000`).

Ce répertoire documente le point d'entrée logique `apps/web` de l'architecture monorepo Phase 0.
En Phase 1+, les sources `/src` pourront être déplacées directement sous `apps/web/src` via un workspace `npm`/`pnpm`.

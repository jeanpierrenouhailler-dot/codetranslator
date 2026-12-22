# CodeTranslator

Plateforme open source local-first destinée à traduire du code informatique d'un langage de programmation vers un autre.

> **Statut Phase 5** : CodeTranslator traduit un sous-ensemble de Python et de TypeScript, dans les deux sens, et de Python vers JavaScript, Java et C++, pour un fichier ou un projet complet. Ce sous-ensemble est défini par une [suite de conformité](docs/audit/phase-4.1-conformance.md) de 652 cas (cinq sens), exécutée en sandbox ; « État du moteur » montre l'état de chaque construction. Aucun langage n'est pris en charge dans son ensemble. Le JavaScript produit porte les types de la source en commentaires JSDoc, vérifiés par `tsc --checkJs --strict`. Le Java produit (Java 21, une classe de méthodes statiques par module) est compilé par `javac` ; ses types viennent des annotations Python, obligatoires sur les paramètres. Le C++ produit (C++20, un en-tête par module dans son espace de noms) est vérifié par `g++` ; il s'appuie sur `pyrt`, émise dans chaque en-tête, qui reproduit les règles de Python. JavaScript, Java et C++ ne sont pas encore des langages source. Ce qu'il ne sait pas traduire est bloqué et expliqué. **Un projet exporté n'est pas prouvé équivalent : testez-le.** Sous Linux x86-64, l'onglet **Validation** exécute la source et la cible dans une sandbox et signale leurs différences ; ailleurs, l'exécution est refusée.

Une **assistance IA** facultative, désactivée par défaut, peut proposer du code pour les éléments bloqués, avec un modèle local Ollama. Chaque proposition est vérifiée, puis vous l'acceptez ou la refusez. Voir [l'assistance IA](docs/architecture/ai.md).

Pour migrer un projet, ouvrez l'espace **Projets**. Voir [la migration de projets](docs/architecture/projects.md).

**Version 0.6.0** en cours (non publiée) ; la dernière préversion publiée est la 0.5.1 (2026-12-21), avec un paquet Debian. Ce qu'il reste à faire est listé dans
[CONTEXT.md](CONTEXT.md).

## Installation sous Debian (paquet .deb)

Le paquet `codetranslator_<version>_amd64.deb` est joint aux [releases](https://github.com/jeanpierrenouhailler-dot/codetranslator/releases).
Il demande Node.js >= 22.18, plus récent que celui de Debian 13 : installez-le d'abord, par exemple depuis NodeSource.

```bash
sudo apt install ./codetranslator_0.5.1_amd64.deb
```

Lancez ensuite CodeTranslator depuis le menu des applications, ou dans un terminal :

| Commande | Effet |
| --- | --- |
| `codetranslator` | Démarre le serveur local si besoin et ouvre `http://localhost:3210` dans le navigateur. |
| `codetranslator stop` | Arrête le serveur. Fermer l'onglet ne l'arrête pas. |
| `codetranslator status` | Dit s'il est en marche. |
| `codetranslator serve` | Le lance dans le terminal, pour voir ses messages. |

- Réglages : `~/.config/codetranslator/env`, une ligne `NOM=valeur` par variable, par exemple `PORT=3300`.
- Données : `~/.local/share/codetranslator`. `sudo apt remove codetranslator` ne les supprime pas.
- Mise à jour : arrêtez le serveur avant d'installer la nouvelle version.
- L'éditeur de code et les polices sont chargés depuis Internet ; sans réseau, une zone de texte simple remplace l'éditeur.

## Architecture du monorepo

- `src/` (et `apps/web/README.md`) : Interface React + TypeScript + Tailwind v4 + Monaco Editor.
- `apps/desktop/` : Squelette Tauri 2 avec permissions minimales, ni construit ni testé.
- `server.ts` : Serveur Express + `node:sqlite` implémentant `/api/v1` en direct pour l'aperçu local.
- `backend/` : Architecture Python FastAPI + SQLite (`api`, `application`, `projects`, `persistence`).
- `engine/` : Cœur modulaire Python sans dépendance frontend ni IA (`core`, `ir`, `analysis`, `project`, `translation`, `validation`, `diagnostics`).
- `languages/` : Contrat `LanguageAdapter`, registre, matrice de compatibilité et connecteur expérimental `demo-exp`.
- `ai/` : Assistance IA facultative : fournisseurs, protection des données, contrôle des propositions.
- `deb/` : Lanceur, service et entrée de menu du paquet Debian.
- `sandbox/` : Exécution isolée (Bubblewrap, seccomp, cgroups) et politiques par langage. Voir [la sandbox](docs/architecture/security.md).
- `shared/schemas/` : Schémas JSON Schema versionnés et exemple IR v0.1.0.
- `examples/projects/` : Cinq projets de démonstration multi-fichiers.
- `tests/` : Tests unitaires, sécurité, IR, connecteurs et persistance SQLite.
- `docs/` : Documentation d'architecture, feuille de route et ADR.

## Commandes principales

```bash
# Dépendances, aux versions exactes de package-lock.json (Node >= 22.18, voir .nvmrc)
npm ci

# Serveur de développement Web + API SQLite : http://localhost:3000, accessible depuis cette machine seulement
npm run dev

# Validation complète avant un commit : tous les contrôles ci-dessous, en parallèle (environ une minute).
# Il n'y a pas de CI distante. ruff et mypy en font partie s'ils sont installés :
#   uv tool install ruff==0.8.6 && uv tool install mypy==2.5.0
npm run validate

# Paquet Debian amd64, construit puis testé : release/codetranslator_<version>_amd64.deb
npm run build:deb

# Vérification TypeScript
npm run lint

# Build frontend
npm run build

# Tests automatisés Python (nécessitent les dépendances npm et Node.js >= 22.18)
npm run test:python

# Tests de sécurité du serveur local (adresse, jeton, origines, fichiers servis)
npm run test:server

# Suite de conformité, des projets d'une douzaine de cas en parallèle (sandbox requise, JDK 21 pour Java, g++ pour C++) ; --write enregistre les résultats de la matrice
python3 -m engine.conformance.suite

# Mesures de performance
python3 scripts/benchmark_engine.py

# API FastAPI (si FastAPI et Uvicorn sont installés)
uvicorn backend.api.main:app --reload --port 8000
```

## Accès au serveur

Le serveur écoute sur `127.0.0.1` : il n'est accessible que depuis cette machine, et refuse les autres sites (en-têtes
`Host` et `Origin`).

| Variable | Effet |
| --- | --- |
| `CODETRANSLATOR_HOST` | Adresse d'écoute. Une adresse non locale (`0.0.0.0`, adresse du réseau) exige un jeton. |
| `CODETRANSLATOR_ACCESS_TOKEN` | Jeton d'accès (24 à 200 caractères `A-Z a-z 0-9 . _ ~ -`). Sans lui, un jeton aléatoire est affiché au démarrage. |
| `CODETRANSLATOR_REQUIRE_SANDBOX=1` | Sans sandbox, ne lance pas `tsc` sur la machine : la compilation reste « non vérifiée ». |

Même avec le jeton, l'import d'un dossier local et l'exécution restent réservés à la machine elle-même. Voir
[SECURITY.md](SECURITY.md) et [l'audit de sécurité](docs/audit/phase-4.1-security.md).

## Audit de la Phase 4.1

[Audit](docs/audit/phase-4.1-audit.md) · [conformité](docs/audit/phase-4.1-conformance.md) ·
[sécurité](docs/audit/phase-4.1-security.md) · [performances](docs/audit/phase-4.1-performance.md)

## Licence

MIT — voir `LICENSE`.

# Contexte du projet et reste à faire

Point d'étape au 2026-12-21, pour reprendre le travail. À tenir à jour en fin de session.

## Où en est le projet

- **Version** : 0.5.1, publiée le 2026-12-21 en préversion GitHub (`v0.5.1`), avec le paquet
  `codetranslator_0.5.1_amd64.deb` et son `SHA256SUMS`. Le dépôt est privé.
- **Phases** : 1 à 4 terminées. Phase 4.1 (consolidation du moteur) terminée, **validée sous réserve** des points
  ouverts ci-dessous. Aucune spécification de Phase 5 pour l'instant.
- **Moteur** : `0.5.1-phase4.1`, IR v0.3.0. Le couple Python ↔ TypeScript reste `experimental` : seul le
  sous-ensemble défini par la suite de conformité (245 cas) est traduit, le reste est bloqué et expliqué.
- **Dernière validation** (`npm run validate`, Debian 13, Python 3.13.5, Node 22.24.0) : `VALIDÉ`, 166 tests,
  aucun ignoré, ruff et mypy sans signalement ; conformité 245/245.

## Règles de travail en vigueur

- **Pas de CI distante** : la facturation GitHub n'est pas activée, par choix. `npm run validate` avant chaque commit ;
  seul `VALIDÉ` compte (`INCOMPLET` = des tests ont été ignorés). Le workflow GitHub ne se lance qu'à la main.
- Tout changement dans `engine/`, `languages/` ou le catalogue de conformité impose
  `python3 -m engine.conformance.suite --write` (environ 55 s), sinon la matrice est « périmée » et un test échoue.
- `ruff` 0.8.6 et `mypy` 2.5.0 sont installés avec `uv tool` (hors du projet).
- Pas de téléchargement ni d'appel à une IA distante sans accord explicite ; les modèles « cloud » d'Ollama sont
  distants. Modèles locaux autorisés : `qwen2.5:7b`, `qwen2.5:14b`.
- Les interdits de la Phase 4.1 restent valables : ne jamais présenter comme vérifié ce qui ne l'a pas été (test
  ignoré, compilation non faite, équivalence non prouvée), ne pas affaiblir les protections, ne pas inventer de chiffres.

## Reste à faire

### Paquet et release (priorité pour la prochaine session)

1. **Installer réellement le paquet** : `sudo apt install ./release/codetranslator_0.5.1_amd64.deb`, puis vérifier
   l'entrée de menu, `codetranslator`, `stop`, `status`, la désinstallation et la réinstallation. Seule une
   installation simulée (`apt-get -s`) et un test du paquet déballé ont été faits.
2. **Node.js** : le paquet demande Node.js >= 22.18, absent de Debian 13 (Node 20). Choisir entre embarquer Node
   dans le paquet et documenter NodeSource (situation actuelle).
3. **Mise à jour** : un serveur déjà lancé garde l'ancien code après une mise à jour du paquet. Il faut l'arrêter à
   la main (`codetranslator stop`) ; un script de paquet pourrait le signaler.
4. **Autres systèmes** : Ubuntu et les autres versions de Debian n'ont pas été essayés.

### Fiabilité et sécurité (réserves de la Phase 4.1)

5. **Ressources externes (A25, ouvert)** : Monaco (jsdelivr) et les polices (Google Fonts) viennent d'Internet.
   Les servir localement demande d'ajouter le paquet `monaco-editor` et les polices, donc un téléchargement à autoriser.
6. **Versions de Python** : 3.11 et 3.12 ne sont pas testées (uniquement 3.13), faute de CI.
7. **`tsc` hors sandbox** : sans sandbox, `tsc` tourne sur la machine avec un environnement réduit ; risque diminué,
   pas supprimé (`CODETRANSLATOR_REQUIRE_SANDBOX=1` l'interdit).
8. **Référence FastAPI (A21, partiel)** : projets importés, validation et IA n'y sont pas.
9. **`mypy` non strict** : le corps des fonctions sans annotation n'est pas vérifié.
10. **Divers** : la traduction d'un projet refait l'analyse de l'import ; le message d'une division décimale par zéro
    diffère entre les langages (signalé par un avertissement) ; `bun.lock` est obsolète (`package-lock.json` fait
    référence) ; le workflow GitHub n'a jamais tourné.

### Fonctionnalités

11. **Fenêtre de bureau** : `apps/desktop` (Tauri 2) n'est qu'un squelette, ni construit ni testé. Le construire
    demande de télécharger les crates Rust (à autoriser). L'application s'ouvre aujourd'hui dans le navigateur.
12. **Sandbox** : uniquement Linux x86-64 (Bubblewrap). Backend Podman sans privilège, puis macOS et Windows.
13. **Langages** : classes, dictionnaires et équivalents de bibliothèques démontrés ; à cadrer dans la Phase 5.

## Repères

- Lancer en développement : `npm run dev` (port 3000). Paquet installé : `codetranslator` (port 3210).
- Construire le paquet : `npm run build:deb` → `release/` (ignoré par git). Le build déballe, lance et teste le paquet.
- Audits : `docs/audit/phase-4.1-*.md`. Feuille de route : `docs/roadmap.md`. Historique : `CHANGELOG.md`.

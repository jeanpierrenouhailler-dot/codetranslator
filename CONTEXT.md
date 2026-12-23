# 📌 Contexte du projet et reste à faire

Point d'étape au **2026-12-23**, pour reprendre le travail sans rien perdre. À tenir à jour en fin de session.

---

## 1. 🧭 Où en est le projet

| Élément | État |
| --- | --- |
| **Version des sources** | **0.10.0** (non publiée), C → Rust dans l'arbre de travail, **pas encore commité**. Dernier commit poussé : `4249054` (0.9.0, JavaScript → TypeScript). |
| **Dernière préversion publiée** | **0.5.1**, le 2026-12-21 (`v0.5.1` sur GitHub), avec `codetranslator_0.5.1_amd64.deb` et `SHA256SUMS`. Elle ne contient que Python ↔ TypeScript. |
| **Dépôt** | Privé : `jeanpierrenouhailler-dot/codetranslator`, branche unique `main` (on travaille directement dessus). |
| **Phases** | 0 à 4 terminées ; 4.1 terminée, **validée sous réserve** (points ouverts en §5.2) ; **Phase 5 en cours**. |
| **Moteur** | `0.10.0-phase5`, IR v0.3.0 (expressions `conditional` ajoutées). Moteur Python, bibliothèque standard seule. |
| **Sens disponibles** | 7, tous `experimental` : Python → TypeScript, TypeScript → Python, Python → JavaScript, Python → Java, Python → C++, JavaScript → TypeScript, C → Rust. |
| **Conformité** | 787/787 cas conformes à l'attendu, 44,5 s, enregistrés le 2026-12-23 (`engine/conformance/results/conformance.json`). |
| **Dernière validation** | `npm run validate` : **VALIDÉ**, 225 tests (2026-12-23), aucun ignoré, ruff et mypy sans signalement (Debian 13, Python 3.13.5, Node 22.24.0, OpenJDK 21.0.13, gcc et g++ 14.2, rustc 1.100.1, Bubblewrap 0.12.0). |
| **Paquet installé sur la machine** | `codetranslator` 0.5.1 (service sur le port 3210). |

### Détail de la suite de conformité (dernière exécution)

| Sens | Cas | same | warned | blocked | Exécutions comparées | Catalogue |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Python → TypeScript | 130 | 41 | 19 | 70 | 395 | `python_to_typescript.txt` |
| TypeScript → Python | 115 | 32 | 20 | 63 | 347 | `typescript_to_python.txt` |
| Python → JavaScript | 130 | 41 | 19 | 70 | 395 | même catalogue que Python → TypeScript |
| Python → Java | 135 | 63 | 5 | 67 | 447 | `python_to_typescript.txt` + `python_to_java.txt` |
| Python → C++ | 142 | 75 | 4 | 63 | 571 | `python_to_typescript.txt` + `python_to_cpp.txt` |
| JavaScript → TypeScript | 68 | 41 | 0 | 27 | 293 | `javascript_to_typescript.txt` |
| C → Rust | 67 | 42 | 1 | 24 | 351 | `c_to_rust.txt` (un projet par cas) |

Un catalogue de couche (`python_to_java.txt`, `python_to_cpp.txt`) garde le **même code** que le catalogue Python et ne
change que l'attente d'un cas (en-tête seul) ou ajoute des cas propres à la cible.

### Connecteurs enregistrés

`python` 0.3.0 · `typescript` 0.3.0 · `javascript` 0.2.0 (source vers TypeScript, cible depuis Python) · `java` 0.1.0 · `cpp` 0.1.0 · `c` 0.1.0 (source vers Rust) · `rust` 0.1.0 (cible depuis C) · `demo-exp` 0.1.0-exp.

---

## 2. ✅ Ce qui a été fait jusqu'à présent

### Phase 0 — Fondations (0.1.0, commit `619079a`)
- Monorepo (`apps/`, `backend/`, `engine/`, `languages/`, `ai/`, `sandbox/`, `shared/schemas/`, `tests/`, `docs/`).
- IR versionnée 0.1.0 (17 structures typées, sérialisation déterministe, registre de migrations).
- Contrat `LanguageAdapter`, registre, connecteur expérimental `demo-exp`, contrats IA désactivés par défaut.
- SQLite local-first avec migrations ; API `/api/v1` (référence FastAPI + pont Express/`node:sqlite`).
- Interface React/TypeScript/Monaco, modes clair et sombre ; tests Python ; workflow CI (jamais exécuté).

### Phase 1 — Moteur réel Python ↔ TypeScript (0.2.0, commit `8735f63`)
- Source de vérité unique côté Python (`engine/cli.py`), appelée par Express (`server.ts`) et par FastAPI.
- IR 0.2.0 avec migration depuis 0.1.0.
- `languages/python/` (analyse AST, générateur, validateur `ast.parse`) et `languages/typescript/` (lexer et parseur
  récursif écrits à la main, générateur, validateur `tsc --noEmit --strict`).
- Corpus de 34 scénarios bidirectionnels et 11 cas bloquants ; interface branchée sur la traduction réelle.

### Phase 2 — Projets multi-fichiers (0.3.0, commits `0d41876`, `54e7515`)
- Import d'un dossier, d'une archive ZIP, d'un dépôt Git local, d'un dépôt GitHub public.
- Graphe de dépendances (imports, cycles, fichiers introuvables, points d'entrée, modules inutilisés).
- Traduction multi-fichiers annulable et reprenable, comparaison, export en dossier et en ZIP.
- IR 0.3.0 (liaisons d'import, chemins résolus, instructions d'entrée, modèle de projet).
- Cinq projets de démonstration (`examples/projects/01-calcul` à `05-incompatibilites`).
- Correction de traductions fausses acceptées en Phase 1 (parenthèses, `range` décroissant, échappements…).

### Phase 3 — Sandbox et validation comportementale (0.4.0, commits `9c04d4a`, `2073ee3`, `36b2437`)
- Sandbox Bubblewrap (Linux x86-64) : espaces de noms, seccomp, cgroups relus dans le noyau, auto-test.
- Validation source et cible : syntaxe, compilation, tests, programmes, appels de fonctions avec les mêmes entrées.
- Rapport de conformité JSON et Markdown joint aux exports (ne conclut jamais à l'équivalence).
- Index de liste et division par zéro reproduits comme en Python.

### Phase 4 — Assistance IA facultative (0.5.0, commit `5b80487`)
- Traduction, correction, explication des éléments bloqués ; désactivée par défaut ; Ollama local.
- Réponses structurées et versionnées ; contrôles (noms, dépendances, appels interdits, syntaxe, compilation, tests,
  comportement) avant toute décision ; aperçu exact des données ; masquage des secrets ; confirmation de chaque envoi
  distant ; journal ; code d'IA signalé jusque dans l'export.

### Phase 4.1 — Consolidation (0.5.1, commits `43c69ac` à `46f59bf`)
- Suite de conformité (245 cas à l'époque) et matrice calculée à partir de ses résultats, invalidée par une empreinte
  du code (`NOT_VERIFIED` si le moteur change sans `--write`).
- Règles d'équivalence (refus et avertissements dédiés), modulo exact, grands entiers, mots réservés.
- Serveur sur `127.0.0.1`, contrôle `Host`/`Origin`, jeton d'accès, `tsc` en sandbox.
- `npm run validate` (verdict VALIDÉ / INCOMPLET / ÉCHEC), ruff 0.8.6 et mypy 2.5.0.
- Paquet Debian (`npm run build:deb`), préversion GitHub 0.5.1. Audit dans `docs/audit/phase-4.1-*.md` (A1 à A26).

### Phase 5 — Tous les couples que la machine permet
Demande de l'utilisateur (2026-12-22) : traduire **à terme tout ce que la machine permet**, un couple à la fois, en
proposant chaque fois le suivant ; installer des paquets si besoin (avec accord) ; Windows 11 et macOS disponibles si
un couple l'exige.

- **Python → JavaScript (0.6.0, commit `7dab09d`)** : modules ES2022, types en JSDoc, vérification par
  `tsc --checkJs --strict` ; générateur TypeScript sans la syntaxe des types, mêmes règles ; projets `.js` avec
  `launch/*.js`, `run_tests.js`, `tsconfig.json` en `checkJs` ; suite exécutée en parallèle.
- **Python → Java (0.7.0, commit `b99e790`)** : Java 21, une classe finale de méthodes statiques par module (paquet
  par défaut, noms de classe uniques) ; fonctions `__py*` qui reproduisent Python ; `javac` en sandbox ;
  `Harness.java` (compilation en mémoire) ; lanceurs `java -cp out Classe`, `RunTests.java`, `BUILD-java.md` ;
  catalogue `python_to_java.txt` ; suite découpée en projets d'une douzaine de cas en parallèle.
- **Python → C++ (0.8.0, commit `9d1f8cd`)** :
  - Un module devient un en-tête `.hpp` au même chemin, contenu dans un espace de noms tiré du chemin
    (`pkg/utils.py` → `pkg::utils`, `main.py` → `main_`), garde d'inclusion, déclarations anticipées, définitions
    `inline`, bloc `__main__` en `run_main()`, `int main()` seulement dans un fichier seul ou dans les lanceurs.
  - Types : `int` → `std::int64_t`, `float` → `double`, `str` → `std::string`, `bool`, `list[T]` → `pyrt::list<T>`
    (référence partagée), `None` implicite → `std::optional<T>`.
  - Bibliothèque `pyrt` (`languages/cpp/runtime.py`) émise par blocs dans chaque en-tête : exceptions Python (noms,
    messages, hiérarchie), division, modulo, puissance (messages de CPython 3.13), index, longueur en points de code,
    véracité, égalité, `str`/`repr`/`print` (tables Unicode de Python), `int()`/`float()`, `round()` au pair,
    `sqrt`/`floor`/`ceil`/`abs`/`min`/`max`. Comparée à Python sur 128 060 valeurs : aucune différence.
  - Ordre d'évaluation de Python respecté quand il se verrait ; `finally` par objet de garde ; bornes de `range()`
    évaluées une fois ; variables affectées dans un bloc déclarées en début de fonction.
  - Règles propres : mots réservés, macros C (`errno`, `EOF`, `INT64_MAX`…), noms temporaires (`x_1_`), littéral
    > 2^63 - 1 (refus) ; débordement d'`std::int64_t`, puissance d'exposant non entier (avertissements).
  - `g++ -std=c++20 -fwrapv -fsyntax-only` en sandbox (politiques `cpp-check`, `cpp-run`) ; harnais `harness.hpp` +
    `cxx.py` + `cpp_driver.py` ; appels de tous les modules d'un projet regroupés en une exécution.
  - Projets : lanceurs `launch/*.cpp`, `launch/run_tests.cpp`, `BUILD-cpp.md`.
  - Correction transverse : les événements des harnais sont lus ligne par ligne au seul `\n` (U+2028 faisait perdre
    un résultat, aussi en TypeScript et JavaScript).
  - Essayé dans l'application : exemple C++ (13 cas identiques), démo `03-commerce` vers C++ (9 modules, 61 cas
    identiques, tests 3/3, programme identique).
- **JavaScript → TypeScript (0.9.0, commit `4249054`)** — premier nouveau langage **source** :
  - Principe : TypeScript n'ajoute que des types, effacés à l'exécution. Le générateur TypeScript réécrit l'IR
    JavaScript **telle quelle** (aucune fonction `__py*`, `==` gardé, `var` gardé via `scope="function"`, `i++` via
    l'opérateur `"++"`, `throw valeur` et `throw new X(...)` tels quels, appels inchangés, ordre du fichier gardé,
    parenthèses minimales selon la précédence JavaScript) et n'ajoute que des annotations. `tsc --strict` vérifie leur
    cohérence ; Node exécute les deux côtés en sandbox.
  - Analyseur (`languages/javascript/parser.py`) : dialecte `_JSParser` du parseur TypeScript (crochets `language`,
    `_scope`, `_step`, `_declared_type`, `_documented` ajoutés à `_TSParser`) ; annotations de type refusées
    (`PARSE_ERROR`) ; JSDoc `@param`/`@returns`/`@type` (`number`, `string`, `boolean`, `T[]`, `Array<T>`), autres
    types refusés (`JSDOC_TYPE_UNSUPPORTED`) ; description et texte des balises gardés dans la JSDoc produite.
  - Inférence (`languages/javascript/types.py`) : JSDoc → valeur par défaut → usages → appels (point fixe sur 6 passes,
    types de la passe précédente lus en attendant) ; `infer_project` fait circuler signatures et types d'arguments
    entre modules d'un projet (`parse_project_to_ir` du connecteur, appelé par `engine/project/model.py`) ; retours
    avec `| undefined` / `| null`, tableaux commencés vides, récursion (appel récursif « en attente ») ; refus
    `TYPE_REQUIRED` (avec exemple de JSDoc), `MIXED_TYPE_EQUALITY`, `IMPLICIT_CONVERSION` ; paramètre sans usage typé
    → `unknown` (information `TYPE_INFERRED_UNKNOWN`).
  - Projets : `.js`/`.mjs` → `.ts` aux mêmes chemins, résolution `./x.js`, `package.json` (`node x.js` → `node x.ts`),
    `tsconfig.json` strict ; source vérifiée par `tsc --allowJs` (syntaxe seulement), cible par `tsc --strict`.
  - Corrections transverses : `return` + saut de ligne ne rend rien (TypeScript aussi) ; un texte égal à un opérateur
    (`"-"`) n'est plus pris pour l'opérateur ; l'empreinte de conformité couvre enfin `languages/javascript`, `java`,
    `cpp` et `engine/families.py` ; l'assistance IA n'accepte que Python ↔ TypeScript (`AI_PAIRS`).
  - Suite : catalogue `javascript_to_typescript.txt` (68 cas, dont 2 projets multi-modules), pool de valeurs
    `unknown` dans `engine/conformance/cases.py` ; tests `tests/test_phase5_js_to_ts.py` (13).
  - Essayé dans l'application : exemple JavaScript → TypeScript (compilation ok, 11 cas identiques, `label` non
    exportée vérifiée via ses appelants) ; projet de deux modules sans JSDoc (types déduits des appels entre modules,
    `tsc --strict` accepté, programme et 15 appels identiques).

- **C → Rust (0.10.0, non commité)** — premier langage source qui ne dérive pas du parseur TypeScript :
  - Analyseur (`languages/c/`) : `lexer.py` (jetons, directives, commentaires), `parser.py` (déclarations,
    instructions, expressions avec la précédence du C), `types.py` (types de taille fixe, promotions, conversions
    arithmétiques usuelles), `lower.py` (abaissement vers l'IR, toutes les conversions rendues explicites ; point fixe
    sur le projet pour savoir quels paramètres tableaux sont écrits et quelles fonctions ont des effets),
    `frontend.py` (fichier seul, projet avec en-têtes, plan), `adapter.py` (source seulement).
  - Conventions d'IR : types nommés `i8`…`u64`, `usize`, `f32`, `f64` ; tableau `array` avec une taille
    (`type:array`) ou tranche (`type:slice`, `type:slice_mut`) ; conversion = opérateur unaire `as` ; `printf` = appel
    `io.print` de morceaux (`format` porte la spécification Rust) ; `math.<f>`, `limits.<NOM>`, `process.exit` ; bloc C =
    condition `block_…` toujours vraie ; `switch` = chaîne de `if` ; ternaire = expression `conditional` (ajoutée à
    `VALID_EXPR_KINDS`).
  - Générateur (`languages/rust/generator.py`) : `Cell` local au thread pour une globale modifiée, `wrapping_*` pour
    le non signé, `for … in a..b` ou `while` (avec la mise à jour répétée avant `continue`), `do … while` en `loop` avec
    bloc étiqueté si `continue`, `exit()` qui vide la sortie standard, `mut` seulement nécessaire.
  - Projets : `.h` hors des modules (`ProjectModel.headers`, statut `merged`), résolveur `ModuleResolver._c`
    (`<x.h>` système, `"x.h"` → `x.c` du même nom, sinon `header`), chemins Rust (`languages/rust/naming.py`),
    `use crate::…` (`ModuleLinker.specifier`), Cargo (`scaffold._rust`), vérification rustc du projet entier.
  - Sandbox : outils `gcc`, `rustc` (chaîne rustup montée sur `/opt/rust`) et `native` (Python + `native.py` + gcc +
    Rust) ; ASan et UBSan fonctionnent dans la sandbox (aucune limite d'espace d'adressage n'y est posée).
  - Validation : `native.py` (`check`, `calls`, `program`) et `native_driver.py` ; erreurs normalisées
    (dépassement, division par zéro, indice hors limites, décalage, pile) ; règle `UNDEFINED_BEHAVIOUR` dans
    `compare.py` ; `tool_versions(only=…)` ne lance que les outils du projet.
  - Suite : catalogue `c_to_rust.txt` (67 cas, dont 1 projet à en-tête) ; tests `tests/test_phase5_c_to_rust.py` (14).
  - Essayé dans l'application : exemple C → Rust (compilation ok, 15 cas, aucune différence, dont 2 normalisés) ;
    projet `util.h`/`util.c`/`main.c` détecté C → Rust automatiquement (2 modules traduits, en-tête intégré, rustc
    accepte le projet, programme et 43 appels identiques ou normalisés). `cargo run` sur le projet exporté : même
    sortie, aucun avertissement.

---

## 3. 🧰 Méthode pour ajouter un couple (suivie pour JavaScript, Java, C++, JavaScript → TypeScript et C → Rust)

1. **Sandbox** : outil dans `BubblewrapRunner.tools` (`sandbox/bubblewrap.py`), version dans `tool_versions`,
   politiques `(langage, "check")` et `(langage, "run")` dans `sandbox/policy.py`.
2. **Connecteur** `languages/<cible>/` : `naming.py` (mots réservés, noms générés), `runtime.py` (fonctions qui
   reproduisent la source), `generator.py` (depuis l'IR), `validator.py` (compilateur en sandbox, repli hors sandbox
   signalé, refusé avec `CODETRANSLATOR_REQUIRE_SANDBOX=1`), `adapter.py` ; enregistrement et `TRANSLATION_PAIRS`
   dans `languages/registry.py`.
3. **Règles d'équivalence** : vérificateur propre dans `engine/validation/semantics.py`, branché dans
   `check_module_semantics`.
4. **Projets** : `engine/project/model.py` (TARGETS, génération), `naming.py` (chemins cibles), `dependencies.py`
   (équivalents démontrés), `translator.py` (validation du projet), `scaffold.py` (lanceurs, tests, BUILD-*.md).
5. **Conformité** : harnais dans `engine/conformance/harness/`, branchement dans `engine/conformance/validator.py`
   (`_EXTENSION`, `_harness_command`, `_check`, `_observe`, `_entry_commands`), sens dans `DIRECTIONS`
   (`engine/conformance/suite.py`), catalogue de couche `engine/conformance/catalog/<source>_to_<cible>.txt`.
6. **Interface et serveur** : enums zod de `server.ts` (4 endroits), `TargetLanguage` (`src/types/project.ts`),
   `ImportPanel.tsx`, `TranslateView.tsx` (option, `canSwap`, langage Monaco, bouton d'exemple, sous-titre),
   `HomeView.tsx` (ligne du tableau et textes), `ProjectWorkspace.tsx` (`LANGUAGE`), `ProjectsView.tsx`,
   `DashboardView.tsx`, commentaire de `src/types/ai.ts`.
7. **Tests** `tests/test_phase5_<cible>.py` : fichier seul compilé et exécuté (sortie identique à Python), erreurs du
   compilateur, règles, matrice, nommage, projet, sandbox, catalogue.
8. **Fin** : `python3 -m engine.conformance.suite --write`, `npm run validate` (VALIDÉ exigé), essai dans
   l'application (`npm run dev`, port 3000 ; supprimer le projet d'essai, arrêter le serveur), version partout
   (`package.json`, `package-lock.json` ×2, `pyproject.toml`, `ENGINE_VERSION` et textes de phase dans
   `engine/core/__init__.py`), README, CHANGELOG, CONTEXT, `docs/roadmap.md`, puis proposer le couple suivant.

---

## 4. 📏 Règles de travail en vigueur

- 🚫 **Pas de CI distante** : la facturation GitHub n'est pas activée, par choix. `npm run validate` avant chaque
  commit ; seul `VALIDÉ` compte (`INCOMPLET` = des tests ont été ignorés). Le workflow GitHub ne se lance qu'à la main.
- 🔁 Tout changement dans `engine/`, `languages/` ou un catalogue impose `python3 -m engine.conformance.suite --write`
  (environ 45 s), sinon la matrice est « périmée » et un test échoue.
- 📝 Commit et push **seulement sur demande** ; on travaille sur `main` ; `.claude/` reste hors des commits.
- 📥 Aucun téléchargement ni installation sans accord explicite (demander avant chacun) ; pas de `sudo` sans demande.
- 🤖 Aucun appel à une IA distante sans accord explicite ; les modèles « cloud » d'Ollama sont distants. Modèles
  locaux autorisés : `qwen2.5:7b`, `qwen2.5:14b`. L'IA ne remplace jamais analyseurs, IR, générateurs, validateurs,
  tests.
- 🛑 N'arrêter que les programmes qu'on a lancés (le service installé tourne sur le port 3210).
- ⚡ Rendre plus rapides les commandes lentes sans réduire leur fiabilité.
- `ruff` 0.8.6 et `mypy` 2.5.0 sont installés avec `uv tool` (hors du projet).
- Interdits de la Phase 4.1, toujours valables : ne pas déclarer un langage conforme sans tests probants ; ne pas
  afficher une traduction réussie que le moteur n'a pas produite ; ne pas masquer une erreur de compilation ; ne pas
  confondre validation syntaxique et sémantique, ni tests réussis et preuve d'équivalence ; ne pas déclarer sûre une
  sandbox non testée sur une plateforme ; ne pas présenter des tests ignorés ou non exécutés comme réussis ; ne pas
  gonfler la couverture avec des exemples artificiels ; ne pas inventer de chiffres ; ne pas affaiblir les
  protections ; CORS n'est pas une authentification ; ne pas casser les formats de projets, les exports ni la base.

---

## 5. 📋 Reste à faire

### 5.1 📦 Paquet et release (priorité)

1. **Nouvelle release** : les versions 0.6.0 à 0.10.0 ne sont pas publiées. Construire le paquet
   (`npm run build:deb` → `release/codetranslator_0.10.0_amd64.deb`), l'installer
   (`sudo apt install ./release/codetranslator_0.10.0_amd64.deb`), l'essayer, puis créer la préversion GitHub
   (`v0.10.0`) sur demande.
   - Vérifier que le paquet trouve `javac`/`java`, `g++`, `gcc` et `rustc` (sinon le sens concerné reste « non
     vérifié ») et que la sandbox monte bien leurs chemins hors de l'arbre de développement ; `rustc` de rustup est
     dans le dossier personnel (`~/.rustup`), trouvé par `rustc --print sysroot`. **Pas encore essayé.**
   - Le correctif du lanceur (le navigateur écrivait dans le terminal) n'est pas dans le `.deb` 0.5.1.
2. **Finir l'essai du paquet installé** : `codetranslator`, `status`, le service et le dossier de données
   fonctionnent ; restent l'entrée de menu, `stop`, la désinstallation et la réinstallation.
3. **Node.js** : le paquet demande Node >= 22.18, absent de Debian 13 (Node 20). Choisir entre embarquer Node et
   documenter NodeSource (situation actuelle).
4. **Mise à jour** : un serveur déjà lancé garde l'ancien code après une mise à jour du paquet ; il faut l'arrêter à
   la main. Un script de paquet pourrait le signaler ou le relancer.
5. **Autres systèmes** : Ubuntu et les autres versions de Debian n'ont pas été essayés.

### 5.2 🛡️ Fiabilité et sécurité (réserves de la Phase 4.1)

6. **A25, ouvert** : Monaco (jsdelivr) et les polices (Google Fonts) viennent d'Internet. Les servir localement demande
   le paquet `monaco-editor` et les polices (téléchargement à autoriser).
7. **Versions de Python** : 3.11 et 3.12 non exécutées (seulement 3.13), faute de CI. `pyproject.toml` déclare
   `>=3.11` ; ruff (`py311`) et mypy (`3.11`) vérifient la syntaxe et les types pour 3.11, pas le comportement.
8. **Compilateurs hors sandbox** : sans sandbox, `tsc`, `javac` et `g++` tournent sur la machine avec un environnement
   réduit ; risque diminué, pas supprimé (`CODETRANSLATOR_REQUIRE_SANDBOX=1` l'interdit).
9. **A21, partiel** : la référence FastAPI n'expose ni projets importés, ni validation, ni assistance IA, ni les
   sens JavaScript, Java et C++ (non vérifié).
10. **`mypy` non strict** : le corps des fonctions sans annotation n'est pas vérifié.
11. **Divers** : la traduction d'un projet refait l'analyse de l'import ; le message d'une division décimale par zéro
    diffère entre langages (avertissement) ; `bun.lock` est obsolète (`package-lock.json` fait référence) ; le
    workflow GitHub n'a jamais tourné.
12. **Durée de la suite** : 44,5 s pour 787 cas (environ 31 s avant C++ ; les 68 cas JavaScript → TypeScript coûtent
    environ 4 s, les 67 cas C → Rust environ 8 s seuls, un projet par cas, en parallèle). Une unité C++ passe par `g++ -fsyntax-only`
    puis deux passages qui compilent chacun le programme de comparaison ; un en-tête `pyrt` précompilé ou une
    compilation unique réutilisée par les deux passages pourrait réduire ce temps.

### 5.3 📚 Documentation à rattraper

13. `docs/architecture/language-adapters.md` dit encore « en Phase 0, seul `demo-exp` est enregistré » : décrire les
    connecteurs, `pyrt`, les fonctions `__py*`, les catalogues de couche, le dialecte JavaScript et l'inférence.
14. `docs/architecture/overview.md`, `projects.md` (lanceurs Java et C++), `security.md` (politiques `java-*`,
    `cpp-*`, montage de `g++`, `as`, `ld`) ne parlent pas de Java ni de C++.
15. `docs/audit/phase-4.1-conformance.md` décrit la suite à 245 cas (état de l'audit, à garder) : ajouter une page
    ou une section pour la suite actuelle (sept sens, 787 cas, catalogues de couche).

### 5.4 🔤 Langages (Phase 5)

16. **Prochain proposé : C++ → Rust** (g++ et rustc présents). Réutilise l'analyseur C (lexique, préprocesseur,
    types, abaissement) et le générateur Rust :
    - analyseur C++ étendu : références (`int&` → `&mut i32`), `std::vector<T>` → `Vec<T>`, `std::string` →
      `String`, `cout <<` → `print!`, espaces de noms ; classes simples (champs et méthodes) → `struct` + `impl` ;
    - règles : copie implicite d'un objet (Rust déplace), durée de vie des références, exceptions (refusées d'abord) ;
    - harnais : même `native.py`, côté source `g++ -fsanitize=address,undefined` ;
    - catalogue `cpp_to_rust.txt`, tests, interface.
17. **Ensuite, possibles sur cette machine** :
    - **Ruby → Python** (ruby 3.3.14) : analyseur Ruby, harnais Ruby.
    - Étendre C → Rust : `struct` → `struct`, `enum` → constantes ou `enum`, pointeurs en paramètre de sortie →
      `&mut`, chaînes `const char *` → `&str`.
18. **Demandent une installation (avec accord)** : Java → Kotlin (`kotlinc`), PHP → Python (`php`), R → Python
    (`Rscript`), MATLAB → Python (Octave), C# → Java (.NET). Windows 11 et macOS sont disponibles si un couple l'exige.
19. **Constructions encore bloquées partout** (prochaines extensions du sous-ensemble) : classes et héritage,
    dictionnaires et ensembles, compréhensions, lambdas, générateurs, `async`, décorateurs, f-strings et méthodes de
    texte, tranches, appartenance (`in`), `pop`/`sorted`, plusieurs blocs `except` (non représentés dans l'IR),
    `try`/`else`, `raise` seul, `with`, `match`, `global`, affectations multiples et déballage, `:=`, fonctions
    imbriquées, arguments nommés, `*args`, `Optional`/`Union`, constantes `math.pi`, bibliothèques externes, une
    variable affectée dans un bloc et lue après (règle commune), la variable de boucle lue après la boucle,
    `for … else`, `while … else`, `enumerate`, `range()` à pas variable.
20. **Assistance IA hors Python ↔ TypeScript** : refusée aujourd'hui (`AI_PAIRS` dans `ai/pipeline/__init__.py`), y
    compris JavaScript → TypeScript ; l'étendre demande les contrôles de proposition (et les invites) pour ces sens.

### 5.5 ⚠️ Limites connues par sens

21. **Python → TypeScript / JavaScript** : nombres en `number` (littéral > 2^53 refusé ; produits d'entiers et
    puissances avertis) ; longueur et index de texte en unités UTF-16 (avertis) ; texte des flottants, `int()`,
    `float()`, `round()`, `print` de listes, domaine de `math` et messages d'exceptions peuvent différer (avertis) ;
    récursion profonde limitée par la pile de Node.
22. **TypeScript → Python** : division, modulo, puissance, affectations composées, `==` faible, additions non typées,
    longueur et index de texte, conversions, `console.log` de tableaux, boucles de comptage et écritures d'index
    produisent des avertissements (20 cas `warned`).
23. **Python → Java** : `int` → `long` (débordement au-delà de 2^63, averti) ; un entier passé où Python annonce
    `float` s'affiche `3.0` au lieu de `3` (classé « identique après normalisation ») ; paramètres sans annotation
    refusés ; toutes les classes dans le paquet par défaut.
24. **Python → C++** : `int` → `std::int64_t` (débordement averti ; compiler avec `-fwrapv`) ; récursion trop
    profonde = arrêt du programme au lieu de `RecursionError` ; exception levée dans un `finally` pendant qu'une autre
    remonte = `std::terminate` ; `return`, `break`, `continue`, `raise` dans un `finally` refusés ; valeur par défaut
    de type liste refusée ; le harnais compile un programme par exécution, donc les appels de tous les modules d'un
    projet partagent une exécution (un module qui boucle arrête les suivants).

24 bis. **JavaScript → TypeScript** : sous-ensemble du parseur TypeScript (pas de ternaire, `switch`, objets,
    classes, fonctions fléchées, gabarits de texte, `async`, export par défaut) ; JSDoc limité à `number`, `string`,
    `boolean` et tableaux (unions, `Object`, `@typedef` refusés) ; un paramètre utilisé seulement dans `a + b` sans
    autre indice bloque (`TYPE_REQUIRED`) ; les types ne viennent que des appels **du projet** (une bibliothèque
    exportée sans appel interne demande de la JSDoc) ; un paramètre `unknown` reste `unknown` (aucune opération typée
    possible dessus) ; une fonction non exportée n'est vérifiée qu'à travers ses appelants.

24 ter. **C → Rust** : sous-ensemble sans pointeurs, `struct`, `enum`, `typedef`, chaînes hors de `printf` ni
    macros à paramètres ; `printf` sans `%e`/`%g`, sans drapeaux espace et `#`, sans précision sur un entier ; un
    comportement indéfini du C devient un arrêt (panic) en Rust : c'est voulu, mais un programme C qui « marchait »
    malgré un dépassement s'arrêtera ; une variable lue avant d'être affectée sur un chemin est refusée par rustc
    (le projet est alors « rejeté par la validation ») ; une globale modifiée est locale au thread (le sous-ensemble
    n'a pas de threads) ; pas de valeurs de test pour un tableau à deux dimensions en paramètre (fonction vérifiée
    seulement à travers ses appelants) ; les nombres hexadécimaux du source sont écrits en décimal.

### 5.6 🖥️ Fonctionnalités et plateformes

25. **Fenêtre de bureau** : `apps/desktop` (Tauri 2) n'est qu'un squelette, ni construit ni testé ; il faut
    télécharger les crates Rust (à autoriser). L'application s'ouvre aujourd'hui dans le navigateur.
26. **Sandbox** : uniquement Linux x86-64 (Bubblewrap). Backend Podman sans privilège, puis macOS et Windows.

---

## 6. 🔖 Repères

- 🧪 Développement : `npm run dev` (port 3000, configuration `codetranslator-dev` de `.claude/launch.json`).
  Paquet installé : `codetranslator` (port 3210).
- 📦 Paquet : `npm run build:deb` → `release/` (ignoré par git) ; le build déballe, lance et teste le paquet.
- ✅ Validation : `npm run validate` (environ 55 s). Conformité seule : `python3 -m engine.conformance.suite`
  (`--write` pour enregistrer).
- 🗂️ Catalogues : `engine/conformance/catalog/` ; résultats : `engine/conformance/results/conformance.json` ;
  harnais : `engine/conformance/harness/` (Python, Node, `Harness.java`, `harness.hpp` + `cxx.py`, `native.py` pour C et Rust).
- 📚 Audits : `docs/audit/phase-4.1-*.md`. Feuille de route : `docs/roadmap.md`. Historique : `CHANGELOG.md`.

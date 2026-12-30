# 📌 Contexte du projet et reste à faire

Point d'étape au **2026-12-30**, pour reprendre le travail sans rien perdre. À tenir à jour en fin de session.

---

## 1. 🧭 Où en est le projet

| Élément | État |
| --- | --- |
| **Version des sources** | **0.24.1** (logo et diagnostics lisibles, sans nouveau sens) : logo et captures `33ee035`, correctif `90e7a7e`, version `a916fb6`, poussés et **publiés en préversion** (`v0.24.1`). 0.24.0 (nouvel accueil et installation curl) : accueil `1dc4e3f`, installation `96a5f73`, version `6413cc6`, poussés et **publiés en préversion** (`v0.24.0`). 0.23.0 (Paramètres › Version et vérification des mises à jour) : `953ddb2`, doc `b2cd73f`, version `d6d12cc`, préversion `v0.23.0`. 0.22.0 (interface des Phases UI 1 et 2) : `76530e1`, version `b098646`, préversion `v0.22.0`. Phase UI 1 : `13f4b76`, doc `06d2a4e`. 0.21.0 (C# → Python) : `70d0d6e`, doc `eca5b74`, préversion `v0.21.0`. 0.20.0 (Java → Python) : `c8b29e3`, doc `166e382`. 0.19.0, préversion `v0.19.0` : Python → Rust (`6d92844`, doc `a85f7d2`, publication `7edefde`). 0.18.0 (C# → Java) : `b9a68c1`, `5f32ed2`. 0.17.0 (MATLAB → Python) : `20edb63`, `2488127`. 0.16.0 (R → Python) : `af9e4b1`, `83afd5e`. 0.15.0 (PHP → Python) : `cc81a41`, `47d03bf`. `.claude/` n'est jamais commité. |
| **Dernière préversion publiée** | **0.24.1**, le 2026-12-30 (`v0.24.1` sur GitHub, sur `a916fb6`), avec `codetranslator_0.24.1_amd64.deb` (9,8 Mo) et `SHA256SUMS` (voir §5.1) : le logo et les diagnostics lisibles, sur les dix-huit sens et l'accueil de 0.24.0. Depuis le paquet déballé : moteur `0.24.1-phase5`, sandbox disponible, **les dix-huit sens en `no_difference`**, `release.json` 0.24.1 du 2026-12-30. Publiée aussi sur swinux-Linux. Précédentes : 0.24.0 (2026-12-29, nouvel accueil et installation curl), 0.23.0 (2026-12-28, version et mises à jour), 0.22.0 (2026-12-27, nouvelle interface), 0.21.0 (2026-12-27, dix-huit sens), 0.19.0 (2026-12-26, seize sens), 0.14.0 (2026-12-24, onze sens), 0.5.1 (2026-12-21). |
| **Dépôt** | Public (depuis le 2026-12-29) : `jeanpierrenouhailler-dot/codetranslator`, branche unique `main` (on travaille directement dessus). |
| **Phases** | 0 à 4 terminées ; 4.1 terminée, **validée sous réserve** (points ouverts en §5.2) ; **Phase 5 en cours** ; **Phase UI 1** (interface visuelle et pédagogique) faite, commitée (`13f4b76`) et poussée ; **Phase UI 2** (comprendre le code : correspondances, IR, laboratoire, projets, parcours) faite, commitée (`76530e1`) et poussée ; les deux publiées dans la préversion 0.22.0 (§2). |
| **Moteur** | `0.24.1-phase5` (seul le numéro change depuis 0.22.0), IR v0.3.0 (expressions `conditional` ajoutées en 0.10.0). Moteur Python, bibliothèque standard seule. |
| **Sens disponibles** | 18, tous `experimental` : Python → TypeScript, TypeScript → Python, Python → JavaScript, Python → Java, Python → C++, Python → Rust, JavaScript → TypeScript, C → Rust, C++ → Rust, Ruby → Python, Perl → Python, Java → Kotlin, Java → Python, PHP → Python, R → Python, MATLAB → Python, C# → Java, C# → Python. |
| **Conformité** | 2095/2095 cas conformes à l'attendu, 285,3 s, enregistrés le 2026-12-30 (version 0.24.1) (`engine/conformance/results/conformance.json`). |
| **Dernière validation** | `npm run validate` : **VALIDÉ**, 549 tests en 352 s (2026-12-29, nouvel accueil, avant l'installation curl et les numéros 0.24.0 et 0.24.1 ; ensuite seulement lint, tests de l'interface (91) et du serveur (23), conformité et `build:deb`) ; avant : 526 tests en 321 s (2026-12-28, 0.22.0 plus la vérification des mises à jour ; avant elle, 511 tests en 412 s ; 453 + 58 tests de l'interface ; pendant la Phase UI 2, un premier passage sur machine chargée avait dépassé des délais de sandbox en Python → C++, repassés ensuite), aucun ignoré, ruff et mypy sans signalement (Debian 13, Python 3.13.5, Node 22.24.0, OpenJDK 21.0.13, gcc et g++ 14.2, rustc 1.100.1, ruby 3.3.14, perl 5.40.1, kotlinc 2.5.0, PHP 8.4.29, R 4.5.0, GNU Octave 9.4.0, SDK .NET 10.0.405 (runtime 10.0.16), Bubblewrap 0.12.0). |
| **Paquet installé sur la machine** | `codetranslator` **0.24.0** (`dpkg -s`, constaté le 2026-12-30). La préversion 0.24.1 est à installer par l'utilisateur (`codetranslator stop`, puis `sudo apt install ./release/codetranslator_0.24.1_amd64.deb`) ; `apt-get -s` accepte la mise à jour. |

### Détail de la suite de conformité (dernière exécution)

| Sens | Cas | same | warned | blocked | Exécutions comparées | Catalogue |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Python → TypeScript | 130 | 41 | 19 | 70 | 395 | `python_to_typescript.txt` |
| TypeScript → Python | 115 | 32 | 20 | 63 | 347 | `typescript_to_python.txt` |
| Python → JavaScript | 130 | 41 | 19 | 70 | 395 | même catalogue que Python → TypeScript |
| Python → Java | 135 | 63 | 5 | 67 | 447 | `python_to_typescript.txt` + `python_to_java.txt` |
| Python → C++ | 142 | 75 | 4 | 63 | 571 | `python_to_typescript.txt` + `python_to_cpp.txt` |
| Python → Rust | 164 | 93 | 5 | 66 | 776 | `python_to_typescript.txt` + `python_to_cpp.txt` + `python_to_rust.txt` (761 identiques, 10 après normalisation, 5 différentes dans les cas avertis : débordements et récursion) |
| JavaScript → TypeScript | 68 | 41 | 0 | 27 | 296 | `javascript_to_typescript.txt` |
| C → Rust | 67 | 42 | 1 | 24 | 353 | `c_to_rust.txt` (un projet par cas) |
| C++ → Rust | 99 | 63 | 1 | 35 | 549 | `cpp_to_rust.txt` (un projet par cas) |
| Ruby → Python | 113 | 72 | 3 | 38 | 953 | `ruby_to_python.txt` (comparaison stricte : 948 identiques, 5 différents dans les cas avertis) |
| Perl → Python | 118 | 79 | 0 | 39 | 1093 | `perl_to_python.txt` (comparaison stricte + `PERL_NUMBER`, `DIE_EXIT_STATUS` : 1093 identiques) |
| Java → Kotlin | 117 | 76 | 0 | 41 | 725 | `java_to_kotlin.txt` (comparaison stricte : 725 identiques) |
| Java → Python | 131 | 89 | 0 | 42 | 894 | `java_to_kotlin.txt` + `java_to_python.txt` (comparaison stricte, exceptions par leur nom simple et leur message Java : 894 identiques) |
| PHP → Python | 131 | 94 | 0 | 37 | 939 | `php_to_python.txt` (comparaison stricte, paires clé-valeur ordonnées : 939 identiques) |
| R → Python | 135 | 105 | 0 | 30 | 849 | `r_to_python.txt` (comparaison stricte, vecteurs avec type et noms : 849 identiques) |
| MATLAB → Python | 110 | 91 | 0 | 19 | 705 | `matlab_to_python.txt` (comparaison stricte + `OCTAVE_USAGE_TEXT`, valeurs avec classe et taille : 705 identiques) |
| C# → Java | 90 | 59 | 2 | 29 | 630 | `csharp_to_java.txt` (comparaison stricte, exceptions par leur nom et leur message .NET : 629 identiques, 1 différente dans le cas averti `FLOAT_PRECISION_DIFFERENCE`) |
| C# → Python | 100 | 69 | 2 | 29 | 707 | `csharp_to_java.txt` + `csharp_to_python.txt` (comparaison stricte, exceptions par leur nom et leur message .NET : 707 identiques, y compris dans les 2 cas avertis) |

Depuis 0.17.0, la suite compte aussi les **programmes** d'un cas (scripts et `main`) parmi les exécutions comparées :
d'où quelques exécutions de plus qu'en 0.16.0 pour JavaScript → TypeScript, C, C++, Ruby, Perl, Java → Kotlin et PHP.

Un catalogue de couche (`python_to_java.txt`, `python_to_cpp.txt`, `python_to_rust.txt`, `java_to_python.txt`,
`csharp_to_python.txt`) garde le **même code** que le
catalogue Python et ne change que l'attente d'un cas (en-tête seul) ou ajoute des cas propres à la cible. Python → Rust
empile trois couches : le catalogue Python, celle de C++ (même sémantique de `pyrt`), puis celle de Rust.

### Connecteurs enregistrés

`python` 0.3.0 (cible aussi depuis Java : `from_java.py`, runtime `jrt.py` ; depuis C# : `from_csharp.py`, runtimes `jrt.py` + `dnrt.py`) · `typescript` 0.3.0 · `javascript` 0.2.0 (source vers TypeScript, cible depuis Python) · `java` 0.1.0 (cible depuis Python, source vers Kotlin et Python) · `cpp` 0.1.0 (cible depuis Python, source vers Rust : analyseur `codetranslator-cpp-subset` 0.1.0) · `c` 0.1.0 (source vers Rust) · `rust` 0.1.0 (cible depuis C, C++ et Python) · `ruby` 0.1.0 (source vers Python) · `perl` 0.1.0 (source vers Python) · `kotlin` 0.1.0 (cible depuis Java) · `php` 0.1.0 (source vers Python) · `r` 0.1.0 (source vers Python) · `matlab` 0.1.0 (source vers Python, analyseur `codetranslator-matlab`) · `csharp` 0.1.0 (source vers Java et Python, analyseur `codetranslator-csharp-subset`, sous-classe de l'analyseur Java) · `demo-exp` 0.1.0-exp.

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

| Version | Couple | Commit | Cas du catalogue | Tests propres |
| --- | --- | --- | ---: | --- |
| 0.6.0 | Python → JavaScript | `7dab09d` | 130 (catalogue Python) | `test_phase5_javascript.py` |
| 0.7.0 | Python → Java | `b99e790` | 135 | `test_phase5_java.py` |
| 0.8.0 | Python → C++ | `9d1f8cd` | 142 | `test_phase5_cpp.py` |
| — | Documentation complète | `cc6d1dc` | — | — |
| 0.9.0 | JavaScript → TypeScript | `4249054` | 68 | `test_phase5_js_to_ts.py` |
| 0.10.0 | C → Rust | `644b018` | 67 | `test_phase5_c_to_rust.py` |
| 0.11.0 | C++ → Rust | `73ed603` | 99 | `test_phase5_cpp_to_rust.py` |
| — | Documentation | `e24b972` | — | — |
| 0.12.0 | Ruby → Python | `ecee737` | 113 | `test_phase5_ruby_to_python.py` |
| 0.13.0 | Perl → Python | `63c5f26` | 118 | `test_phase5_perl_to_python.py` |
| 0.14.0 | Java → Kotlin | `2b62871` | 117 | `test_phase5_java_to_kotlin.py` |
| 0.15.0 | PHP → Python | `cc81a41` (+ correctif et doc `47d03bf`) | 131 | `test_phase5_php_to_python.py` |
| 0.16.0 | R → Python | `af9e4b1` | 135 | `test_phase5_r_to_python.py` |
| 0.17.0 | MATLAB → Python | `20edb63` | 110 | `test_phase5_matlab_to_python.py` |
| 0.18.0 | C# → Java | `b9a68c1` | 90 | `test_phase5_csharp_to_java.py` |
| 0.19.0 | Python → Rust | `6d92844` | 164 | `test_phase5_python_to_rust.py` |
| 0.19.0 | 📦 Préversion publiée (`v0.19.0`, `.deb` + `SHA256SUMS`, seize sens) | commit « docs: release 0.19.0 » | — | vérifiée par `npm run build:deb` |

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

- **C → Rust (0.10.0, commit `644b018`)** — premier langage source qui ne dérive pas du parseur TypeScript :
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

- **C++ → Rust (0.11.0, commit `73ed603`)** — deuxième langage source natif, construit sur l'analyseur C :
  - Analyseur (`languages/cpp/source/`) : `parser.py` (`CppParser`, prolonge le parseur C : `using`, `struct`/`class`
    avec champs, méthodes et constructeur, références, `for` sur un conteneur, `this`, `a.b`, `T{…}`, `static_cast`,
    noms `std::x`), `lower.py` (`CppLowerer`, sous-classe de l'abaissement C), `frontend.py` (fichier, projet,
    résumé) ; `languages/cpp/_shared.py`. Le C a reçu des points d'extension (`Lowerer.language`, `char_type`,
    `known_headers`, `header_included`, `tokens_of`, `parser_of`, `check_used_types`, `declare_types`,
    `lower_types` ; `tokenize(cpp=True)` ; `read_header(parse=…)` ; `CType.ref`/`tag`) : aucune copie du C.
  - Conventions d'IR : référence `type:ref_mut`/`type:ref` (nom `ref`), vecteur `type:vec`, structure `type:struct` ;
    lecture d'une référence = unaire `*`, prêt = unaire `&mut`/`&`, copie d'un vecteur ou d'une structure = unaire
    `clone` ; vecteur littéral = tableau d'opérateur `vec`/`vec_fill`, structure littérale = opérateur `struct` ;
    méthode = appel dont le membre porte l'opérateur `vec` (vecteur) ou `method` (structure), champ = membre
    d'opérateur `field` (le lieur de projet recalcule le nom des appels : la nature ne doit pas dépendre de
    `callee`) ; structure = `IRClass` dont les méthodes ont un premier paramètre `self` et un constructeur statique
    `new` ; `cout` = `io.print`, `cerr` = `io.eprint`, conversion `g` = format du flux C++.
  - Générateur Rust : `struct` + `impl` (`#[derive(Clone)]`, `Copy` sans vecteur), `&self`/`&mut self`, `fmt_g`,
    `put_byte` (un caractère calculé à l'exécution est écrit en octet brut, C compris), `std::mem::swap`,
    `std::cmp::min/max`, `sort_by(partial_cmp)` pour les décimaux, `expect("vecteur vide")` pour `back`/`pop_back`.
  - Règles de Rust vérifiées avant la génération : `REFERENCE_ALIASING`, `BORROW_CONFLICT`,
    `RANGE_FOR_MODIFIES_CONTAINER`, `NARROWING_CONVERSION`, `GLOBAL_VECTOR_UNSUPPORTED`, `UNDEFINED_SYMBOL` (nom de
    `std` sans `using namespace std;`).
  - Projets : en-têtes `.h`, `.hpp`, `.hh` (`HEADER_EXTENSIONS` de `engine/project/model.py`) ; une structure d'un
    en-tête appartient au module `.cpp` du même nom (`_header_structures` l'ajoute à son résumé, `_check_struct_owners`
    vérifie qu'elle a un propriétaire) ; lanceur `g++ -std=c++17`.
  - Sandbox et validation : `native.py` compile la source avec `g++ -std=c++17 -D_GLIBCXX_ASSERTIONS
    -fsanitize=address,undefined` (erreurs normalisées : indice hors limites, vecteur vide, taille de vecteur
    impossible) ; `cpp_driver` écrit une unité par module (`#include "/work/<module>"`, `#undef main`) ; une
    référence modifiable est comparée après l'appel (`{"t": "ref"}`) ; une structure en paramètre n'a pas de valeurs
    de test ; politiques `cpp-run` à 60 s.
  - Suite : catalogue `cpp_to_rust.txt` (99 cas, dont 1 projet à en-tête) ; tests `tests/test_phase5_cpp_to_rust.py` (13).
  - Essayé dans l'application : exemple C++ → Rust (compilation ok) ; projet `geometry.hpp`/`geometry.cpp`/`main.cpp`
    détecté « C++ vers Rust » (2 modules traduits, en-tête intégré, rustc accepte le projet, programme identique en
    sandbox ; `perimeter` non appelée faute de valeurs de test pour un vecteur de structures).

- **Ruby → Python (0.12.0, commit `ecee737`)** — premier langage dynamique en source :
  - Analyseur (`languages/ruby/`) : `lexer.py` (fins de ligne significatives, chaînes `'…'`/`"…#{…}"`, `%w`,
    commentaires, `=begin`), `parser.py` (descente récursive, priorités de Ruby, modificateurs, blocs `{}`/`do`,
    `case`/`when`, `begin`/`rescue`/`ensure`), `names.py` (noms Python, mots réservés), `lower.py` (abaissement vers
    l'IR : méthodes de Ruby → appels d'opérateur `rb`, paramètres de type `dynamic`, valeurs de boucle et de `if`
    affectées par un « puits »), `frontend.py` (fichier, projet par `require_relative`, résumé), `adapter.py`.
  - Générateur : `languages/python/from_ruby.py` (`RubyPythonGenerator`, choisi par `PythonAdapter` quand la
    provenance est `ruby`) ; fonctions `_rb_*` de `languages/python/rbrt.py` copiées dans le module produit (fermeture
    transitive des seules fonctions utilisées), sous un commentaire « Sémantique de Ruby 3.3 ». Les classes
    d'exception sont partagées entre modules par `_rb_error` (registre `sys.modules["_rb_errors"]`).
  - Faits de Ruby 3.3 vérifiés par l'interpréteur et reproduits : `Math::DomainError < StandardError` ; `select`
    est une méthode privée de `Kernel` (message `private method 'select' called`) ; le message d'échec de
    comparaison inspecte les constantes spéciales et les flottants ; `[a, b].max` écrit sur place (instruction
    `opt_newarray_send`) compare dans l'ordre inverse d'`Array#max` sur une variable (deux fonctions,
    `_rb_newarray_max`/`_rb_max`) ; conversions vers `long` (`String#*`, `Array#*`, index) ; `Array#fetch` ;
    `(-7) ** Infinity` ; intervalles sans fin.
  - Validation : harnais `harness.rb` (même encodage JSON que `harness.py`, texte des flottants identique au `repr`
    de Python, vérifié sur environ 4 500 flottants) ; comparaison stricte (`compare.py`, `_Rules(strict=True)`) ;
    noms cibles par `python_function_name` ; politiques `ruby-check`/`ruby-run`.
  - Projets : `.rb` dans `TARGETS` (vers Python seulement), résolveur `require_relative` (`ModuleResolver._ruby`),
    lanceur `ruby main.rb` → `python run.py main`, découpage en éléments (`_ruby_spans`).
  - Suite : catalogue `ruby_to_python.txt` (113 cas) ; tests `tests/test_phase5_ruby_to_python.py` (22), dont des
    comparaisons différentielles avec `ruby` (opérateurs, méthodes, 400 flottants au hasard).
  - Essayé dans l'application : exemple `notes.rb` (compilation ok, 33 cas, aucune différence) ; projet
    `main.rb`/`lib/stats.rb` détecté « vers Python » (2 modules traduits, programme et 24 appels identiques en
    sandbox, messages d'erreur de Ruby compris).

- **Perl → Python (0.13.0, commit `63c5f26`)** — deuxième langage dynamique en source, même méthode que Ruby :
  - Analyseur (`languages/perl/`) : `lexer.py` (sigils, chaînes `'…'`/`"…"`/`q`/`qq`/`qw`, motifs `m//`/`s///` et leurs
    délimiteurs, POD et `__END__` ignorés), `parser.py` (descente récursive, priorités de Perl, opérateurs de liste,
    modificateurs, `not`/`and`/`or`, noms de subs et constantes connus pour lire les mots nus), `regex.py` (motif Perl
    → `re` de Python, toujours `re.ASCII` ; refus de `\p`, `\G`, `(?{…})`, `/e`, motifs interpolés), `names.py`,
    `lower.py` (abaissement vers l'IR : opérations → appels d'opérateur `pl`, subs → `fn`, types d'expression `int`,
    `num`, `str`, `list`…, portées de captures, valeur implicite des subs, contexte de liste ou scalaire),
    `frontend.py` (fichier, projet par `use lib` + `use Module`, `@INC` partagé, résumé), `adapter.py`.
  - Générateur : `languages/python/from_perl.py` (`PerlPythonGenerator`, choisi par `PythonAdapter` quand la
    provenance est `perl`) ; fonctions `_pl_*` de `languages/python/plrt.py`, copiées par `runtime_code` (partagé avec
    Ruby). Python direct quand les types le permettent (`for i in range(1, 6)`, comparaisons de chaînes connues),
    compréhensions pour `map`/`grep`/`first`/`any`, f-strings pour l'interpolation.
  - Faits de Perl 5.40 vérifiés par l'interpréteur et reproduits : `undef` en arithmétique prend le chemin flottant ;
    `-""` et `-undef` donnent `0` et non `-0` ; `%` suit `pp_modulo` (entiers jusqu'à 2^64, sinon flottants arrondis,
    signe du diviseur) ; `**` donne un entier quand bits(base) × exposant ≤ 64 et que la base n'est pas une puissance
    de 2 ; `quotemeta` échappe les octets ≥ 128 d'une chaîne d'octets ; `die` non rattrapé sort avec `$!` (2 après
    `use lib`) ou 255 ; une chaîne sans `use utf8` est faite des octets du fichier.
  - Validation : harnais `harness.pl` (JSON::PP ; entier ou flottant lu dans les drapeaux de la valeur ; contexte de
    liste ou scalaire par sub, transmis par le plan ; `use lib` du projet ajoutés à `@INC`) ; comparaison `strict="perl"`
    (`compare.py`) avec les règles `PERL_NUMBER` et `DIE_EXIT_STATUS` ; valeurs de test `scalar` et listes pour les
    subs à `@_` (`engine/conformance/cases.py`) ; politiques `perl-check`/`perl-run`.
  - Projets : `.pl`/`.pm` dans `TARGETS` (vers Python seulement), résolveur `ModuleResolver._perl` (spécificateur
    `dossiers;Module`), lanceur `perl main.pl` → `python run.py main`, découpage en éléments (`_perl_spans`).
  - Suite : catalogue `perl_to_python.txt` (118 cas) ; tests `tests/test_phase5_perl_to_python.py` (23), dont des
    comparaisons différentielles avec `perl` (opérateurs, fonctions, `sprintf`, `split`, incrément magique, 410 flottants).
  - Essayé dans l'application : exemple `notes.pl` (compilation ok) ; projet `main.pl`/`lib/Stats.pm` détecté « vers
    Python » (2 modules traduits sans diagnostic, `perl -c` et `compile` réussis, programme et 19 appels identiques en
    sandbox, aucun élément non vérifié).

- **Java → Kotlin (0.14.0, commit `2b62871`)** — Java devient un langage source ; premier couple qui a demandé une
  installation (`kotlinc` 2.5.0, archive officielle déballée dans `~/.local/opt/kotlinc`, liens `~/.local/bin/kotlinc`
  et `kotlin`, sans sudo) :
  - Analyseur (`languages/java/source/`) : `lexer.py`, `parser.py` (Java 21 : classes, champs, constructeurs,
    `switch` à `case …:` et à flèches, expressions `switch` avec `yield`, étiquettes, `var`, ternaire),
    `types.py` (types primitifs, `String`, tableaux, `List<T>`, règles de promotion de Java), `lower.py`
    (abaissement vers l'IR ; conversions implicites rendues explicites par des nœuds `cast`, affectations composées
    qui rétrécissent, arithmétique des `char`, `==` d'objets en `===`, boucles `for` en intervalles quand c'est sûr),
    `frontend.py` (fichier, projet par paquets et `import`, classe publique = nom du fichier, résumé, résolveur
    `resolve_java`). Les membres statiques de la classe principale deviennent fonctions, constantes et variables du
    module ; les autres classes des `IRClass`. Le connecteur `java` est désormais aussi source.
  - Générateur (`languages/kotlin/`) : `naming.py` (mots durs de Kotlin échappés par des accents graves),
    `generator.py` (`object` + `@JvmStatic` pour une classe statique, `class` + `companion object` pour une classe à
    instances, `open class` pour une exception du projet, constructeurs secondaires avec `: this(...)` /
    `: super(...)`, `val x: T` affecté dans les constructeurs, `when`, gabarits `"$x"`, `kotlin.math`, appels Java
    gardés là où Kotlin diffère ; une conversion d'élargissement n'est effacée que si l'autre opérande a déjà le type
    élargi), `validator.py` (`kotlinc -no-reflect -jvm-target 21`, messages `Fichier.kt:L:C: error: …`),
    `adapter.py`.
  - Sandbox : outils `kotlinc` et `kotlin` (le `java` du système, `-Dkotlin.home=/opt/kotlinc`, jars du compilateur
    montés en lecture seule depuis `kotlin_home()`), politiques `kotlin-check` et `kotlin-run` (60 s, 1024 Mo,
    96 processus : la compilation prend environ 2,4 s et 365 Mo). `Harness.java` compile les `.kt` en mémoire par
    `K2JVMCompiler` (réflexion), convertit `int`/`short`/`byte`/`char`/`float`/tableaux, et lit la classe de chaque
    cas (`class`) ; plan `raw_names` pour garder les noms Java.
  - Validation : comparaison stricte (`_strict` vrai pour Java) ; les méthodes d'instance et privées sont listées
    « vérifiées seulement à travers leurs appelants » ; programme lancé par `java -cp out <fqcn>` des deux côtés.
  - Projets : `.java` dans `TARGETS` (vers Kotlin), `Point.java` → `Point.kt` au même chemin, lanceur
    `kotlin -cp out app.Main`, `BUILD-kotlin.md` ; le lieur (`linker.py`) ne réécrit pas les appels venant de Java
    (le front end les résout déjà) ; équivalents démontrés `java.util.List`/`ArrayList`/`Arrays`/`Collections`.
  - Suite : catalogue `java_to_kotlin.txt` (117 cas, toutes les constructions ; 722 exécutions comparées, toutes identiques) ; tests
    `tests/test_phase5_java_to_kotlin.py` (17), dont une comparaison différentielle de 300 expressions et affectations
    tirées au hasard sur tous les types primitifs, exécutées par `java` et par le Kotlin produit (deux jeux
    d'entrées). Un premier tirage plus large (≈ 4 500 expressions) a trouvé une erreur, corrigée : `-(float) b` d'un
    `byte` perdait sa conversion.
  - Essayé dans l'application : exemple `Notes.java` (« Syntaxe et types validés par kotlinc ») ; projet
    `geo/Point.java`, `geo/HorsLimite.java`, `main/Main.java` détecté « Java vers Kotlin » (3 modules traduits sans
    diagnostic, accepté par kotlinc, programme et 14 appels identiques en sandbox, 8 méthodes d'instance listées
    comme non vérifiées). Corrigés à cette occasion : libellés Ruby, Perl et Kotlin manquants dans
    `ProjectWorkspace.tsx`, classes Java absentes des « Structures principales ».

- **PHP → Python (0.15.0, commit `cc81a41`)** — troisième langage dynamique en source, même méthode que Ruby et Perl ;
  demande `php-cli` (8.4.29, installé par l'utilisateur avec `sudo apt install php-cli` le 2026-12-24) :
  - Analyseur (`languages/php/`) : `lexer.py` (chaînes d'octets : chaque caractère d'une chaîne est un octet du
    fichier, interpolation `"$x"`, `"{$t['k']}"`, transtypages, noms `\Exception`), `parser.py` (descente récursive,
    priorités de PHP 8, `match`, fonctions fléchées et anonymes, `list()`), `names.py` (classes d'exception de PHP,
    noms Python), `lower.py` (abaissement vers l'IR : opérations → appels d'opérateur `php`, fonctions → `fn` ;
    types déduits par points fixes (`_PASSES = 6`) ; analyse d'affectation certaine ; copies de tableaux à la
    lecture d'une variable, à l'entrée d'une fonction qui modifie un paramètre, au retour ; compteurs de boucles
    `for` reconnus et écrits `i += 1`), `frontend.py` (fichier, projet par `require_once`/`require`, déclarations du
    programme, classes d'exception, résumé), `adapter.py`.
  - Générateur : `languages/python/from_php.py` (`PhpPythonGenerator`) ; fonctions `_php_*` de
    `languages/python/phprt.py`, copiées par `runtime_code`. `_PhpArray` (dictionnaire ordonné avec la prochaine clé
    entière, copie profonde) et les classes d'exception sont partagés par tous les modules d'un programme
    (`sys.modules["_php_errors"]`).
  - Faits de PHP 8.4 vérifiés par l'interpréteur et reproduits : `strcmp` rend la différence des octets, mais ±1
    quand une chaîne prolonge l'autre ; `(float)"-0"` vaut `-0.0` et `round(-0.4)` aussi ; un flottant passé à un
    paramètre `int` en mode coercitif est tronqué (dépréciation) sauf NaN ou hors limites ; les messages de
    `TypeError` disent `true given`/`false given` et « called in <chemin absolu> on line N » ; une exception non
    rattrapée écrit `PHP Fatal error:  Uncaught X: message` et sort avec 255 ; `$s = ""; $s[] = 1` lève une `Error`,
    `$s = ""; $s['a'] = 1` une `TypeError` ; `throw 5` → « Can only throw objects ».
  - Validation : harnais `harness.php` (vérification par `php -n -l` de chaque fichier, appels sous `ob_start`,
    tests) ; le harnais Python convertit les valeurs en valeurs de PHP (`php_value`) ; type de valeur `map` (paires
    clé-valeur ordonnées) dans `compare.py` ; comparaison stricte ; valeurs de test tirées du type déclaré
    (`"php:<type>"`, `_php_pool` dans `cases.py`) ; politiques `php-check`/`php-run` ; `php` lancé avec `-n`.
  - Projets : `.php` dans `TARGETS` (vers Python seulement), résolveur `ModuleResolver._php` (depuis la racine, puis
    depuis le dossier du fichier ; `__DIR__ . '/x.php'` lu depuis le dossier du fichier), lanceur `php main.php` →
    `python run.py main`, découpage en éléments (`_php_spans`).
  - Suite : catalogue `php_to_python.txt` (131 cas, toutes les constructions ; 935 exécutions comparées, toutes
    identiques) ; tests `tests/test_phase5_php_to_python.py` (22), dont des comparaisons différentielles avec `php`
    (opérateurs sur 27 valeurs de tous types, fonctions, `sprintf`, `number_format`, affichage de 412 flottants).
    Un essai différentiel plus large (≈ 17 000 lignes d'opérations) a servi pendant le développement.
  - Essayé dans l'application : exemple `notes.php` (traduit, 12 cas identiques en sandbox) ; projet `main.php`,
    `lib/outils.php`, `lib/calcul.php` détecté « PHP vers Python » (3 modules traduits sans diagnostic, `php -l` et
    `compile` réussis, programme et 11 appels identiques en sandbox). Corrigé à cette occasion : les constantes PHP
    n'avaient pas de signature dans les « Structures principales ».
  - Correction après le commit (trouvée en écrivant l'exemple du README) : `$copie = $notes = [12, 17]` donnait aux
    deux variables le **même** tableau Python, donc `$copie[] = 20` modifiait aussi `$notes`. Une affectation
    utilisée comme valeur est maintenant copiée comme une lecture de variable (`copie = (notes := …).copy()`) ;
    cas `chained_assignment_copies_arrays` ajouté au catalogue et vérification ajoutée aux tests.
  - Fiabilité de la suite : un passage de `npm run validate` a échoué une fois (un projet de 12 cas Python → C++
    « non comparé » sous charge), non reproduit ; chaque cas non comparé garde désormais la raison donnée par le
    rapport (champ `not_compared`, repris dans le verdict).

- **R → Python (0.16.0, commit `af9e4b1`)** — quatrième langage dynamique en source, même méthode que Ruby, Perl et PHP ;
  demande `Rscript` (R 4.5.0, installé par l'utilisateur le 2026-12-25 avec `sudo apt install --no-install-recommends
  r-base-core` : paquets de base seulement, pas de `jsonlite`) :
  - Analyseur (`languages/r/`) : `lexer.py` (`<-`, `->`, `<<-`, `%op%`, `5L`, `0x`, `1e3`, chaînes et `r"(...)"`,
    noms avec points ; nombres complexes refusés), `parser.py` (descente récursive, priorités de R, `function`,
    `\(x)`, `if`/`else` comme expression, arguments vides de `switch`, `::`), `names.py` (noms Python :
    `is.ok` → `is_ok`), `builtins.py` (≈ 170 fonctions de la base avec leurs paramètres, effets et valeur invisible ;
    familles refusées avec leur code : `MATRIX_UNSUPPORTED`, `DATAFRAME_UNSUPPORTED`, `FACTOR_UNSUPPORTED`,
    `OBJECT_UNSUPPORTED`, `METAPROGRAMMING_UNSUPPORTED`, `RANDOM_UNSUPPORTED`, `IO_UNSUPPORTED`,
    `REGEX_UNSUPPORTED`), `lower.py` (abaissement vers l'IR : opérations → appels d'opérateur `r`, fonctions → `fn`,
    formes Python → `form` ; appariement des arguments comme R : exact, partiel, positionnel ; valeurs par défaut
    calculées à l'entrée de la fonction (`_R_MISSING`) quand elles ne dépendent que des paramètres précédents ;
    variable de boucle lue après la boucle ; `tryCatch` en instruction ou en expression ; `switch` avec repli),
    `frontend.py` (fichier, projet par `source()`, ordre topologique, cycles, résumé), `adapter.py`.
  - Générateur : `languages/python/from_r.py` (`RPythonGenerator`) ; fonctions `_r_*` de `languages/python/rrt.py`,
    copiées par `runtime_code` (seulement celles que le module utilise, avec leurs dépendances).
  - Faits de R 4.5 vérifiés par l'interpréteur et reproduits : `cat(NULL, "a")` écrit « ` a` » (un séparateur avant
    chaque argument non `NULL`, même vide) ; `x %% y` et `x %/% y` sont calculés en `long double` (`2147483647L %% 0.1`
    vaut `0.099999880790710455`) et `1e300 %% 7` avertit « probable complete loss of accuracy in modulus » ;
    `floor(-0)` et `ceiling(-0.5)` valent `-0` ; `list(1, "a") == TRUE` convertit la liste dans le type de l'autre
    opérande (`TRUE NA`, sans avertissement) ; `TRUE %in% list(1, "a")` compare des chaînes ; `any("a")` avertit puis
    vaut `NA`, `any(1L)` n'avertit pas ; `seq_len(c(2, 3))` avertit « first element used » ; `bitwAnd(TRUE, TRUE)` est
    une erreur ; `sprintf("%x", -42L)` écrit `ffffffd6`, `sprintf("%5.1f", NA)` écrit `   NA`, un argument non
    utilisé avertit ; `NULL[[1]] <- v` donne toujours une liste ; `median(c("a", "b"))` vaut `NA` avec un avertissement ;
    `all.equal(c(1, 2), c(1, 2.5))` donne « Mean relative difference: 0.25 » (seuls les éléments différents comptent).
  - Non reproductible, donc écarté des tests : `NA` combiné à `NaN` par `+` ou `*` donne `NA` ou `NaN` selon le chemin
    du code de R (la documentation de R le dit « non garanti ») ; la traduction suit le code scalaire (le premier
    opérande l'emporte ; pour `^`, le second ; pour `%%`, `NA`). `switch("x", "a", "b")` (plusieurs valeurs sans nom,
    sujet chaîne) donne un message différent au premier appel interprété et aux appels compilés par le JIT de R.
  - Validation : harnais `harness.R` (lecteur et écrivain JSON en R de base, `parse()` de chaque fichier, appels sous
    `sink()` vers une connexion, avertissements détournés vers la sortie d'erreur, tests `test*`) ; harnais Python en
    mode R (`r_value`, `r_encode`) ; types de valeur `rvec` (type, éléments, noms) et `rlist` dans `compare.py` ;
    comparaison stricte ; valeurs de test `r_value` dans `cases.py` ; politiques `r-check`/`r-run` ; l'outil `rscript`
    est un petit lanceur Python qui fixe l'environnement de R et lance `/usr/lib/R/bin/exec/R` (montés en plus :
    `/usr/share/R`, `/etc/R`, `/bin/sh`, `which`, `rm` et les `libblas`/`liblapack` réels derrière
    `/etc/alternatives`, sans lesquels le paquet `utils` ne se charge pas ; `/usr/lib/R/site-library` est caché).
  - Projets : `.R`/`.r` dans `TARGETS` (vers Python seulement), résolveur `resolve_source` (chemin littéral depuis la
    racine, extension `.R`/`.r`, pas de `..`), lanceur `Rscript main.R` → `python run.py main`, découpage en éléments
    (`_r_spans`).
  - Suite : catalogue `r_to_python.txt` (135 cas, toutes les constructions ; 849 exécutions comparées, toutes
    identiques) ; tests `tests/test_phase5_r_to_python.py` (22), dont des comparaisons différentielles avec `Rscript`
    (opérateurs sur 29 valeurs de tous types paire par paire, 33 fonctions, `sprintf`, `print` et `cat`). Un outil de
    développement (hors dépôt) a comparé localement les 819 appels des cas « same » du catalogue, entrées automatiques
    comprises, avant chaque passage en sandbox.
  - Essayé dans l'application : exemple `notes.R` (traduit, « compilation : ok », 17 cas identiques en sandbox) ;
    projet `main.R` + `lib/outils.R` détecté « R vers Python » (2 modules traduits sans diagnostic, `parse()` et
    `compile` réussis, programme et 25 appels identiques en sandbox).

- **MATLAB → Python (0.17.0, commit `20edb63`)** — cinquième langage dynamique en source, même méthode que R ; la référence
  est **GNU Octave 9.4.0** (MATLAB lui-même n'est pas sur la machine), installé par l'utilisateur le 2026-12-25 avec
  `sudo apt install --no-install-recommends octave` (`octave-cli --norc --quiet`, m-files dans
  `/usr/share/octave/9.4.0/m/`) :
  - Analyseur (`languages/matlab/`) : `lexer.py` (transposée `'` contre chaîne, `...`, `%{ %}`, `[1 -2]` à deux
    éléments, nombres ; refusés : syntaxe propre à Octave `#`, `!=`, `++`, `endif`…, chaînes `"…"`, `0x…`/`0b…`),
    `parser.py` (descente récursive, priorités de MATLAB, scripts et fichiers de fonctions, sous-fonctions, fonctions
    anonymes ; refusés avec leur code : `NESTED_FUNCTION`, `CLASS_UNSUPPORTED` (`classdef`), `GLOBAL_UNSUPPORTED`
    (`global`, `persistent`), `COMMAND_SYNTAX` (`hold on`), `SCRIPT_FUNCTIONS` (fonction définie dans un script),
    `UNSUPPORTED_CONSTRUCT` (`parfor`, `spmd`…)), `names.py`, `builtins.py` (185 fonctions avec leurs sorties et
    leurs effets, 8 constantes, 89 noms refusés avec un message : entiers typés, complexes, `inv`/`det`/`eig`,
    `eval`, `str2func`, fichiers, hasard, graphiques, `tic`/`toc`, `display`…), `lower.py` (abaissement vers l'IR :
    opérateurs → `_m_plus`…, indexation `_m_paren`/`_m_brace`/`_m_field`, affectations indexées qui reconstruisent la
    valeur, `end` dans un indice, `nargout` passé à chaque appel, listes séparées par des virgules `_m_csl`, `assert`
    avec le texte de sa condition tel qu'Octave l'écrit ; refus d'un tableau à trois dimensions ou plus dès
    l'analyse, `NON_ASCII_TEXT`, `UNKNOWN_NAME`), `frontend.py` (fichier, projet : chaque nom appelé qui n'est pas
    une variable devient l'import possible de `nom.m` ; une fonction de MATLAB est « builtin », sans arête ni
    dépendance ; cycles refusés `IMPORT_CYCLE`), `octave_functions.txt` (les 1755 noms de fonctions d'Octave 9.4.0 :
    une variable de ce nom ajoute la note d'Octave à ses erreurs d'indice), `adapter.py`.
  - Générateur : `languages/python/from_matlab.py` ; fonctions `_m_*` de `languages/python/mrt.py` (≈ 4600 lignes),
    copiées par `runtime_code` (seulement celles que le module utilise). Valeurs : double 1x1 → `float`, logique 1x1
    → `bool`, ligne de caractères → `str`, sinon `_MArray(classe, lignes, colonnes, éléments par colonnes)`,
    `_MCell`, `_MStruct`, `_MFunc`, `_MError` (partagés par tous les modules par `sys.modules["_m_values"]`) ;
    aucune valeur modifiée en place (copie de MATLAB). Une erreur non rattrapée écrit `error: message` sur la sortie
    d'erreur et sort avec le code 1 ; un programme commence par `_m_main()`.
  - Faits d'Octave 9 vérifiés par `octave-cli` et reproduits : affichage `format short` (`x = 3`, `ans = …`, matrices
    avec un facteur commun `Columns … through …` à 80 colonnes, intervalles, cellules, structures, `Diagonal Matrix`
    pour `eye` et `A ^ 0`), `disp`, `fprintf`/`sprintf` (recyclage du format),
    `num2str`, `mat2str` ; tailles de concaténation selon `dim_vector::hvcat` (0x0 et 1x0 s'effacent, le message cite
    la taille accumulée) ; classes du résultat d'une affectation indexée (un `[]` qui reçoit des caractères reste
    double, un tableau logique qui reçoit un nombre reste logique avec un avertissement, logique ← caractère est une
    erreur) ; nombres joints à des caractères tronqués modulo 256 ; `char()` arrondit et met 0 hors de 0..255 avec
    l'avertissement d'Octave ; `A ^ n` par carrés successifs dans l'ordre d'Octave ; `ceil`/`floor` gardent `-0` ;
    messages des fonctions selon le type d'argument (`sqrt: argument must be numeric`, `mod: wrong type argument
    'sq_string'`, `mean: X must be either a numeric, boolean, or character array`, `octave_base_value::sort ():
    wrong type argument …`, `max: cannot compute max (sq_string, scalar)`…) ; `max`/`min`/`median`/`mode` d'un logique
    rendent un logique ; `union`/`intersect`/`setdiff`/`unique` portés depuis les m-files d'Octave (formes et
    messages de `validsetargs`) ; une erreur rattrapée est une `struct` (`message`, `identifier`, `stack`) ;
    `assert(cond)` échoue si la condition est vide, du texte, ou contient un zéro, avec « assert (cond) failed »
    écrit comme Octave réécrit l'expression ; `assert(cond, fmt, …)` lève `error(fmt, …)` ; arrêt au 254ᵉ appel
    imbriqué (`max_recursion_depth exceeded`).
  - Signalé à l'exécution (exception `_MUnsupported`, qu'aucun `catch` du programme ne rattrape : le programme
    s'arrête avec le code 2, qu'Octave ne donne jamais pour une erreur, et le message « codetranslator : … » sur la
    sortie d'erreur ; jamais une valeur fausse) : nombre complexe produit (`sqrt(-1)`), division matricielle `A \ b`, `b / A`, `feval` d'un nom calculé,
    `assert(observé, attendu)` (comparaison détaillée d'Octave), affichage d'une erreur rattrapée ou de `err.stack`,
    caractère de code 128 à 255 obtenu d'un nombre (Octave l'écrit comme un octet seul, invalide en UTF-8, et
    l'ordonne comme un octet signé), `fliplr`/`flipud` d'une poignée.
  - Validation : harnais `harness.m` (lecteur et écrivain JSON en Octave, `__parse_file__` de chaque fichier, appels
    écrits comme des expressions MATLAB par le validateur, tests `test*`) ; harnais Python en mode MATLAB ; type de
    valeur `mval` (classe, taille, éléments) dans `compare.py`, comparaison stricte avec la règle `OCTAVE_USAGE_TEXT`
    (Octave ajoute le texte d'aide de la fonction à « Invalid call to f » : seule la première phrase est comparée) ;
    valeurs de test `matlab_value` dans `cases.py` (entrées automatiques ajoutées aux appels déclarés : les fonctions
    du catalogue se protègent par des gardes `error(…)` quand l'entrée n'a pas de sens) ; outil `octave` (lanceur
    Python qui fixe `OCTAVE_HOME` et monte `/usr/share/octave` et les `libblas`/`liblapack` choisis par Debian),
    politiques `matlab-check` (30 s, 768 Mo) et `matlab-run` (20 s de CPU, 768 Mo) ; la suite compte aussi les
    programmes (scripts) d'un cas.
  - Projets : `.m` dans `TARGETS` (vers Python seulement), fichiers de fonctions du dossier racine appelés par leur
    nom (`stats(v)` → `stats.m`, importé du module `stats.py`), lanceur `octave-cli main.m` → `python run.py
    main`, `json.m` → `json_mod.py`, découpage en éléments.
  - Suite : catalogue `matlab_to_python.txt` (110 cas sur les 20 constructions : 91 identiques attendus, 19 bloqués ;
    705 exécutions comparées, toutes identiques) ; tests `tests/test_phase5_matlab_to_python.py` (26), dont des
    comparaisons des sorties d'`octave-cli` et du Python produit. Pendant le développement, 30 programmes
    différentiels (hors dépôt) ont comparé l'affichage, les règles de types de 63 fonctions sur 6 sortes de valeurs,
    les opérations d'ensembles et les concaténations : 22 identiques à la dernière exécution ; les 8 autres s'arrêtent
    exprès (code 2) sur un refus : caractères 128 à 255 obtenus d'un nombre, `fliplr` d'une poignée, `feval` d'un nom
    calculé. Ce dernier point a montré qu'un refus était d'abord une erreur ordinaire, rattrapable par `try/catch` :
    corrigé (`_MUnsupported`).
  - Essayé dans l'application (2026-12-25) : exemple MATLAB → Python (traduit, « compilation : ok », aucune
    différence en sandbox) ; projet `carre.m` + `stats.m` + `main.m` + `test_carre.m` (avec `assert`) détecté
    « MATLAB vers Python », 4 modules sur 4 sans blocage, aucune dépendance externe, traduit sans diagnostic,
    `__parse_file__` et `compile` réussis, test réussi des deux côtés, programme et 16 appels identiques en sandbox
    (17 cas). L'essai a montré deux défauts corrigés aussitôt : les fonctions de MATLAB (`fprintf`, `mean`…) étaient
    listées comme dépendances externes « sans équivalent démontré » (statut `builtin` ajouté au résolveur), et
    `assert` était refusé.

- **C# → Java (0.18.0, commit `b9a68c1`)** — premier langage source compilé vers une cible déjà générée depuis Python ;
  la référence est le SDK .NET 10.0.405 (runtime 10.0.16, `csc` de Roslyn puis `dotnet`), installé par l'utilisateur
  depuis le dépôt de Microsoft (`packages-microsoft-prod.deb`, puis `sudo apt install dotnet-sdk-10.0`). Télémétrie
  coupée partout (`DOTNET_CLI_TELEMETRY_OPTOUT=1`, `DOTNET_NOLOGO=1`), culture invariante, messages en anglais.
  - Analyseur `languages/csharp/` (`lexer.py`, `parser.py`, `lower.py`, `names.py`, `frontend.py`, `adapter.py`) :
    **sous-classes** de l'analyseur et de l'abaissement Java (`CsParser(Parser)`, `CsLowerer(Lowerer)`, points
    d'extension `primary()` et `exception_base()` ajoutés au front Java), qui écrivent les nœuds et les conventions
    d'IR du front Java. Espaces de noms (bloc ou `namespace X;`), `using` de `System`, `System.Collections.Generic`,
    `System.Text` et du projet, instructions de premier niveau, classes `static` et à instances, propriétés
    automatiques et calculées (→ champs et méthodes), constructeurs et `this(...)`, exceptions du projet, `switch`
    d'instruction et d'expression (`or`), chaînes interpolées avec alignement et format, `string.Format`, `List<T>`,
    `StringBuilder`, tableaux en escalier, `const` locales. Module = classe principale (celle qui a `static Main`,
    sinon celle qui porte le nom du fichier, sinon la première). Noms : casse de Java (`Count` → `count`, `HTMLText` →
    `htmlText`), sauf `Main` et les noms qui redéfiniraient une méthode d'`Object` ou de `Throwable` ; deux membres
    qui donneraient le même nom Java sont refusés (`NAME_CONFLICT`). Refusés comme `csc` : expression constante qui
    déborde (CS0220) et division par la constante zéro (CS0020), avec les constantes locales et de champ.
  - Générateur `languages/java/from_csharp.py` (`CSharpToJava`), choisi par `JavaAdapter` quand l'IR vient de C# ; un
    paquet Java par espace de noms (`App.Lib` → `App/Lib/X.java`), classe principale publique, autres classes du
    fichier privées au paquet ; `main` Java qui appelle `DotNet.run(() -> Main(args))` (pile de 256 Mio comme .NET
    sur le fil principal, sortie tamponnée, exception non rattrapée → `Unhandled exception. System.X: message` et
    code 134) ; `ToString()` d'une classe sans redéfinition → nom complet comme .NET ; exceptions de .NET → classes
    Java (`InvalidOperationException` → `IllegalStateException`…), noms et messages rendus par `DotNet.netName` et
    `DotNet.message`.
  - Classe `languages/java/dotnet/DotNet.java` (paquet `dotnet`, copiée dans le projet produit et ajoutée par le
    validateur Java quand un fichier l'importe) : affichage des `double`/`float` de .NET (chiffres les plus courts,
    notation `E+` selon .NET), formats `F`/`N`/`P`/`E`/`D`/`X` arrondis comme .NET, alignements, `int.Parse`/
    `long.Parse`/`double.Parse`/`bool.Parse` (règles invariantes de .NET), `Convert`, `Math.Round` (chiffres et
    `MidpointRounding`), `Math.Sign` de `NaN`, `Math.Abs` de `MinValue`, divisions `MinValue / -1` →
    `OverflowException`, comparaisons et tris de doubles (`NaN` d'abord), méthodes de `string`, de `char`, de
    `StringBuilder` et de `List<T>` avec les exceptions et messages de .NET. Comparée à .NET par un programme
    différentiel (14 399 lignes : doubles et floats tirés au hasard, formats, entiers, analyses) : aucune différence ;
    une version réduite est dans les tests unitaires.
  - Avertis : `Math.Sin`/`Cos`/`Tan`/`Exp`/`Log`/`Pow`… (`FLOAT_PRECISION_DIFFERENCE` : la JVM et .NET peuvent
    différer sur le dernier chiffre ; observé sur `Sin(-2.25)` + `Exp` + `Log10`), `StartsWith`/`EndsWith`/`IndexOf`
    d'une chaîne (`CULTURE_SENSITIVE_COMPARISON`). Refusés : `Math.Cbrt`, `Math.Log2`, `string.Compare`, `CompareTo`
    de chaînes, tri de chaînes (`CULTURE_UNSUPPORTED`), héritage hors exceptions, et ce que liste le README.
  - Sandbox : outil `csharp` (lanceur Python `engine/conformance/harness/csharp.py` monté en `/opt/ct/csharp.py`,
    `/usr/share/dotnet` monté au même chemin) avec les modes `--version`, `check`, `program`, `calls`, `tests` ;
    `csc` lancé directement (environ 0,5 s, sans MSBuild) ; instructions de premier niveau compilées sans `-main`
    (CS8804/CS1558) ; politiques `csharp-check` et `csharp-run` (60 s, 1 Go, 128 processus : .NET réserve beaucoup de
    mémoire virtuelle, la limite est celle du cgroup). Harnais `harness.cs` (plan JSON, conversions vers les types
    des paramètres, `List<T>`, sortie capturée par appel, valeurs encodées comme `Harness.java`) ; `Harness.java`
    rend en mode C# le nom et le message .NET des exceptions (`DotNet.netName`/`netMessage`).
  - Projets : `.cs` dans `TARGETS` (vers Java), classes trouvées par leur nom complet dans tout le projet
    (`symbol_index`), une classe utilisée depuis un autre espace de noms doit être la classe principale de son
    fichier (`CLASS_ACCESS_UNSUPPORTED` sinon, car Java n'a qu'une classe publique par fichier) ; `System…` et
    `Microsoft…` sont la bibliothèque standard ; lanceur `dotnet run (Program.cs)` → `java -cp out App.Program`,
    `BUILD-java.md` (`javac -encoding UTF-8 -d out $(find . -name '*.java')`).
  - Suite : catalogue `csharp_to_java.txt` (90 cas sur les 20 constructions : 59 identiques attendus, 2 avertis, 29
    bloqués ; 630 exécutions comparées : 629 identiques, 1 différente dans le cas averti) ; tests
    `tests/test_phase5_csharp_to_java.py` (14, aucun ignoré sur cette machine) : exemple compilé par `csc` et `javac`
    puis exécuté des deux côtés, différentiel de `DotNet.java` contre .NET, noms, refus, projet, sandbox, catalogue.
  - Essayé dans l'application (2026-12-26) : exemple C# → Java (« compilation : ok », programme et 6 appels
    identiques en sandbox, csc et javac réussis) ; projet `Program.cs` + `Geo/Point.cs` + `Geo/OutOfBounds.cs`
    détecté « C# vers Java », 3 modules sans blocage, traduit en `App/Program.java`, `Geo/Point.java`,
    `Geo/OutOfBounds.java`, programme et 7 appels identiques (8 cas). Projet et dossier d'essai supprimés.
  - `mypy` a trouvé un vrai défaut avant la validation : `liste[i] += n` (affectation composée sur un élément de
    `List<T>` ou de `StringBuilder`) faisait échouer le générateur. Corrigé, vérifié contre .NET et ajouté au
    catalogue (`list_compound_assignment`).

- **Python → Rust (0.19.0, commit `6d92844`)** — deuxième cible Rust, sans installation (rustc 1.100.1 était là pour C → Rust).
  - Générateur `languages/rust/from_python.py` (`PythonRustGenerator`), choisi par `RustGenerator.generate` quand
    l'IR vient de Python (`standalone=True` pour un fichier seul : il emporte les blocs de `pyrt` qu'il utilise ;
    `standalone=False` dans un projet : `use crate::pyrt;`). Il réutilise `EXCEPTIONS`, `_always_returns`,
    `_assigned_names`, `_walk_statements` du générateur C++ et `nonzero_literal` des règles sémantiques.
  - Module `pyrt` (`languages/rust/pyrt.py`, blocs `core`, `list`, `text`, `arith`, `unicode`, `value`, `convert`
    avec leurs dépendances ; tables Unicode reprises de `languages/cpp/runtime.py`) : `Exception` (nom, message,
    `is()` avec la hiérarchie de Python), `Result<T>`, `raise`, `run_program` (trace et code 1), `List<T>`
    (`Rc<RefCell<Vec<T>>>` : un clone partage, `get`/`set` avec les `IndexError` de Python, parcours vivant par
    index), `len`/`char_at`/`chars` en points de code, `div`/`div_int`/`floordiv`/`modulo` (et versions flottantes),
    `ipow` (débordement = panic), `fpow`, `range`, `Value`/`PyValue` pour `str`/`repr`/`eq`/`truthy`, `float_repr`
    (chiffres les plus courts), `int_of_str`/`float_of_str` (Unicode, `_`, espaces), `int_of_float`, `round` au pair,
    `sqrt`/`floor`/`ceil`, `min`/`max`. Comparé à Python (affichage des flottants, analyses de textes Unicode, `//`,
    `%`, `repr`, `round`, `range`, `len`) : aucune différence ; une version réduite est dans les tests unitaires.
  - Exceptions comme valeurs : toute fonction rend `pyrt::Result<R>` ; `try` = fermeture appelée sur place qui rend
    `pyrt::Result<pyrt::Flow<R>>` (`Next`, `Return`, `Break`, `Continue`), `except` = `match` gardé par `e.is("…")`
    (une fermeture par clause), `finally` émis après, puis `match outcome? { Flow::Return(v) => return Ok(v), … }` ;
    les cadres (`_Frame`) savent si l'on est dans une fermeture ou une boucle. Variables affectées dans un bloc
    imbriqué déclarées en tête de fonction avec une valeur par défaut ; mutabilité calculée ; `while True` → `loop`.
  - Types : `int` → `i64`, `float` → `f64`, `str` → `String`, `list[T]` → `pyrt::List<T>`, `None` rendu → `()`,
    `None` implicite → `Option<T>`. Constantes de module littérales seulement (`pub const`, `&str`) ; instructions de
    module refusées ; bloc `__main__` → `pub fn run_main() -> pyrt::Result<()>`. Valeurs par défaut écrites à l'appel ;
    depuis un autre module, le générateur reçoit les modules du projet (`ProjectModel.rust_generator()`, `peers`)
    et lit leurs signatures (`_Signature`) ; une valeur par défaut non littérale omise vers un autre module est
    refusée. Règles propres dans `_RustChecker(_CppChecker)` (`engine/validation/semantics.py`) : `RESERVED_NAME`,
    `LITERAL_PRECISION` (> 2^63 - 1), `INTEGER_PRECISION` (panic au lieu d'un entier exact) ; une variable de boucle
    déjà déclarée dans la fonction est acceptée (Rust l'affecte à chaque tour, elle garde la dernière valeur).
  - Projets : `TARGETS` de Python complété, `rust_paths(..., python=True)` (`main.py` → `src/main_c.rs`, `pyrt.py`
    renommé), Cargo avec `src/pyrt.rs`, `src/bin/<nom>.rs` qui appelle `pyrt::run_program(<module>::run_main)`,
    lanceur `cargo run --release --bin <nom>`, dépendances `("python", "rust")` démontrées.
  - Sandbox : pilote `engine/conformance/pyrt_driver.py` (modes `calls` et `tests`, type `J` des valeurs du plan,
    trait `Arg` vers `i64`/`f64`/`bool`/`String`/`List<T>`/`Option<T>`, valeurs encodées comme `harness.py`, valeurs par
    défaut omises données par `default_values` du générateur dans un bloc qui importe le module) ; `native.py` rapporte
    `test`, `unavailable` et `error` d'un pilote Rust ; le validateur choisit ce pilote quand le plan porte `pyrt`.
  - Suite : `python->rust` = `python_to_typescript.txt` + `python_to_cpp.txt` + `python_to_rust.txt` (3 attentes
    redéfinies : `reserved_target_names`, `cpp_keyword_name`, `cpp_macro_name` sont permis en Rust ; 22 cas propres).
  - Essayé dans l'application (2026-12-26) : exemple Python → Rust (« compilation : ok », programme et 14 appels
    identiques en sandbox) ; projet `calc.py` + `main.py` + `test_calc.py` détecté « Python vers Rust », traduit sans
    blocage, accepté par rustc, 2 tests réussis des deux côtés, programme et 19 appels identiques (20 cas). L'essai a
    montré un défaut corrigé aussitôt : une liste vide passée à une fonction (`bilan([])`) était refusée faute de type
    d'élément (catalogue : `rust_empty_list_argument`). Le projet de démonstration `01-calcul` (appel d'une fonction
    d'un autre module sans sa valeur par défaut, que rustc refusait) a conduit à la lecture des signatures entre
    modules. Projet et dossier d'essai supprimés.
- **Java → Python (0.20.0, commit `c8b29e3`)** — deuxième cible depuis Java, sans installation ; le front Java
  (`languages/java/source/`) est réutilisé tel quel (aucune ligne modifiée).
  - Générateur `languages/python/from_java.py` (`JavaPythonGenerator`), choisi par `PythonAdapter` quand
    `provenance.source_language == "java"`. Chaque classe Java → une classe Python ; les membres statiques de la
    classe principale (rangés par le front dans `module.constants`/`variables`/`functions`) sont remis dans sa classe ;
    tout membre statique s'écrit `Classe.membre`. Une valeur statique non littérale est donnée après les classes.
    Surcharges : `nom_N` par arité + répartiteur `nom(*args)` ; constructeurs : `__init__(self, *args)` → `_init_N`.
    Noms : `python_name` (mot-clé, fonction native, `self`, `sys`, `math`, noms des exceptions du runtime → `_` final),
    `python_member_name` pour les attributs (mot-clé ou `_j_` seulement) ; `rename_fields` : champ `private` du nom
    d'une méthode → `nom_`, sinon `NAME_CONFLICT`. Annotations de types écrites (`from __future__ import annotations`) :
    le harnais les lit pour convertir un entier en `float`.
  - Runtime `languages/python/jrt.py` (préfixe `_j_`), copié par `runtime_code` de `from_ruby.py` (définitions
    utilisées seulement ; une importation doit s'écrire `import x as _j_x` pour être suivie : `from x import y` ne
    l'est pas). Les exceptions sont créées une fois par programme dans `sys.modules["_java_lang"]` (`_j_class`), pour
    qu'un `except` d'un module attrape l'exception levée par un autre. Messages mesurés sur Java 21 en `C.UTF-8`
    (la sandbox) ; `String.format` suit la locale C (la locale française de la machine donnerait `1,01`).
  - Règles d'évaluation à garder en tête pour les prochains générateurs Python : Python évalue la valeur avant la
    cible dans `a[i] = v` (Java l'inverse : index d'abord, bornes après la valeur) ; une affectation composée vérifie
    les bornes avant la valeur ; `(double)(char)(int) 0.5` vaut 0, pas 0.5 (ne regarder à travers une conversion que si
    elle garde la valeur) ; `(float) 2147483647` vaut 2147483648.
  - Récursion : la JVM de la sandbox (`-Xss4m`, C1) tient environ 98 000 appels simples ; un module qui a une méthode
    récursive porte la limite de Python à 100 000 (`RECURSION_LIMIT`) et avertit (`RECURSION_DEPTH`) ;
    `catch (StackOverflowError | Error | Throwable)` attrape aussi `RecursionError`.
  - Projets : `TARGETS["java"] = ("kotlin", "python")`, chemins `pkg/Classe.py` (`naming.py`), `_python` de
    `scaffold.py` (source `javac -d out … && java -cp out pkg.Main`, cible `python run.py pkg/Main` ; `run_tests.py`
    appelle `Classe.testX`), dépendances `("java", "python")`. Imports circulaires (`deferred` du linker) écrits après
    les classes.
  - Sandbox et validateur : `_entry_commands` (Java → Python : `Harness.java program pkg.Main`, puis `run.py`),
    `_target_name` (`python_member_name`), plan `raw_names` + `class` (déjà envoyés pour Java) ; mode `JAVA` de
    `harness.py` (`java_owner`, `java_member`, `java_args`, `java_tests`, `RecursionError` → `StackOverflowError`).
  - Suite : `java->python` = `java_to_kotlin.txt` + `java_to_python.txt` (14 cas propres). Tests :
    `tests/test_phase5_java_to_python.py` (19, dont un programme aléatoire de 600 lignes repris des tests de Kotlin ;
    5 autres graines essayées à la main : aucune différence).
  - Essayé dans l'application (2026-12-27) : exemple Java → Python (« compilation : ok ») ; projet `bank/Compte.java`,
    `bank/SoldeInsuffisant.java`, `app/Main.java` traduit sans diagnostic. La première validation a montré un défaut
    (champ `ouverts` et méthode `ouverts()` dans la même classe), corrigé aussitôt ; ensuite programme et 9 appels
    identiques (10 cas, « Aucune différence observée »). Projet et dossier d'essai supprimés.
- **C# → Python (0.21.0, commit `70d0d6e`)** — deuxième cible depuis C#, sans installation ; le front C#
  (`languages/csharp/`) est réutilisé, avec un seul point d'extension ajouté (voir plus bas).
  - Générateur `languages/python/from_csharp.py` (`CSharpPythonGenerator`, sous-classe de `JavaPythonGenerator`),
    choisi par `PythonAdapter` quand `provenance.source_language == "csharp"`. Le front C# produit une IR de même forme
    que le front Java (appels `cs.*` pour ce que .NET définit) : la sous-classe ne réécrit que les textes et appels
    propres à .NET, les noms des exceptions (`THROWN`/`CAUGHT` de `languages/java/from_csharp.py`, partagés),
    `Main` → `_n_run(Classe.Main[, _n_args(sys.argv[1:])])` et le `ToString` par défaut (`Espace.Classe`). Points
    d'extension ajoutés à `JavaPythonGenerator` (sans changer sa sortie) : `RUNTIME_FILES`, `RUNTIME_TITLE`,
    `RECURSION_LIMIT`, `recursion_warning`, `caught`. Les noms de C# sont gardés (`python_member_name` : `Total`,
    `Add` ; mot-clé ou nom réservé → `_` final ; préfixes `_j_` et `_n_` réservés).
  - Runtime `languages/python/dnrt.py` (préfixe `_n_`, environ 780 lignes), copié avec `jrt.py` par `runtime_code`
    (qui accepte maintenant plusieurs fichiers) : les règles que C# partage avec Java viennent des `_j_`, celles de
    .NET 10 des `_n_` — affichage des doubles (forme la plus courte, notation `E+17` à partir de 10^17 seulement) et
    des floats (à partir de 10^9), formats standard (`F`, `N`, `P`, `E`, `D`, `X`, `G`, `R`, alignements ; arrondi
    décimal exact par un contexte `decimal` de 2000 chiffres), `int.Parse`/`long.Parse`/`double.Parse`/`bool.Parse`,
    `Convert.ToInt32/64` (au pair), `Math.Round` et `MidpointRounding`, `Math.Log`, `Sign`, `Truncate`, division et
    reste avec `int.MinValue / -1` → `OverflowException`, `char.Is*` et `ToUpper`/`ToLower` invariants (tables des
    différences entre Unicode 16 de .NET 10 et Unicode 15.1 de Python 3.13 : 17 catégories, correspondances de casse
    simples ; paires de substitution respectées), méthodes de `string` (`Substring`, `IndexOf`, `Insert`, `Remove`,
    `Trim*`, `Pad*`, `Split`, `Join`…), `StringBuilder`, `List<T>`, `Array.Sort`, exceptions de .NET (`FormatException`,
    `OverflowException`, `ArgumentOutOfRangeException`… avec `ParamName` dans le message), exception non gérée →
    `Unhandled exception. Espace.Type: message` et code 134, débordement de pile → `Stack overflow.` et code 134.
    Mis au point contre le `dotnet` de la machine : 1 977 opérations comparées, aucune différence à la fin (les écarts
    trouvés en chemin : seuils de la notation scientifique, `1e15` → `1000000000000000`, message de dépassement
    d'`Int64`, catégories Unicode 16, `ToUpper` d'une moitié de paire, messages d'`Insert` (index non signé),
    `Remove` et `StringBuilder.Remove`).
  - Récursion : la pile de .NET (8 Mio) tient environ 261 000 appels d'une petite méthode (130 000 avec trois
    paramètres) ; un module qui a une méthode récursive porte la limite de Python à 250 000 (Python 3.13 tient
    240 000 appels imbriqués sans arrêt) et avertit (`RECURSION_DEPTH`).
  - Front C# : la règle « une classe utilisée depuis un autre espace de noms doit être seule dans son fichier »
    (`CLASS_ACCESS_UNSUPPORTED`) vient de Java (une classe publique par fichier) ; vers Python, `CsPythonLowerer`
    (sous-classe de `CsLowerer`, `languages/csharp/lower.py`) la retire : un module Python exporte toutes ses classes.
    `parse_csharp_project(sources, resolve, target="java")` et `CSharpAdapter.parse_project_to_ir(…, target)`
    choisissent le lowerer ; `engine/project/model.py` passe la cible. Un fichier traduit seul garde la règle de Java.
  - Projets : `TARGETS["csharp"] = ("java", "python")`, chemins `Espace/Classe.py` (`naming.py`), source lancée par
    `dotnet run (Program.cs)`, `run.py`/`run_tests.py` comme depuis Java, dépendances `("csharp", "python")`.
    **Corrigé pour tous les sens vers Python** : le `run.py` des projets laissait le nom du point d'entrée dans
    `sys.argv` (le programme le voyait comme premier argument) ; il est retiré avant `runpy.run_module`.
  - Sandbox et validateur : `_entry_commands` (C# → Python : `harness.cs` programme, puis `run.py`), `_target_name`
    (`python_member_name`) ; mode C# de `harness.py` (plan `csharp` : mode Java + noms et messages de .NET,
    `RecursionError` → `Stack overflow.` et code 134). `harness.cs` passe maintenant la sortie capturée par UTF-8 comme
    une vraie console (une moitié de paire isolée devient U+FFFD ; sans cela le rapport ne s'écrivait pas).
  - Suite : `csharp->python` = `csharp_to_java.txt` + `csharp_to_python.txt` (10 cas propres : noms réservés de
    Python, chaînes UTF-16, textes des nombres, messages des exceptions, récursion profonde, accolades et guillemets,
    initialisation statique, `ToString` par défaut avec espace de noms, débordement de pile, classes secondaires
    utilisées depuis un autre espace de noms). Tests : `tests/test_phase5_csharp_to_python.py` (21 : exemple et
    programmes exécutés par `dotnet` et par Python, comparaison de `dnrt` à .NET sur 1 532 nombres et 28 opérations de
    chaînes, listes et caractères, noms, refus, récursion, projet avec `run.py`, sandbox, catalogue).
  - Essayé dans l'application (2026-12-27) : exemple C# → Python (« le code cible passe la vérification »),
    sandbox sans différence sur 7 cas ; projet `Geo/Compte.cs` + `Program.cs` : d'abord refusé par la règle de Java
    ci-dessus (d'où `CsPythonLowerer`), ensuite 2/2 traduits, sandbox sans différence sur 8 cas (programme identique,
    code 134 compris). Projet et dossier d'essai supprimés ; `01-calcul` intact.

### Phase UI 1 — Atelier visuel et pédagogique (2026-12-27, commit `13f4b76`, poussé, publiée en 0.22.0)
- Interface seulement (`src/`), moteur et API inchangés, aucune dépendance ajoutée : palette et couleurs de langages
  centralisées (`src/index.css`, `src/lib/languages.ts`), logique pure dans `src/lib/` (sens tirés de la matrice,
  étapes du pipeline, explications des diagnostics, filtres de l'historique, géométrie, parcours), graphiques SVG
  dans `src/components/charts/`, page « Découvrir » (`src/views/LearnView.tsx`). Détail dans `CHANGELOG.md`.
- Plus aucune liste de sens codée en dur dans l'interface : accueil, sélecteurs, import de projet et grille lisent
  `/api/v1/languages/compatibility`. Un nouveau sens n'a besoin dans `src/` que d'une couleur
  (`LANGUAGE_STYLES`, pour un nouveau langage), d'un exemple (`src/lib/samples.ts`) et d'une portée
  (`src/lib/scope.ts`) : les tests de l'interface échouent s'il en manque un.
- Tests : `tests/frontend/ui-logic.test.ts` (32, `npm run test:frontend`), dans `npm run validate` : VALIDÉ,
  472 tests en 384 s, aucun ignoré.
- Essayé dans le navigateur intégré (serveur de dev existant, port 3000) : tous les écrans, clair et sombre,
  largeur du panneau (environ 650 px) et émulation 375 px (aucun débordement) ; traduction Python → TypeScript,
  exemple refusé, comparaison en sandbox, import, graphe, traduction et export du projet de démonstration
  `03-commerce` (supprimé ensuite ; `01-calcul` intact). Non essayé : vrais téléphones et tablettes, autres
  résolutions, lecteurs d'écran ; contrastes estimés, pas mesurés.

### Phase UI 2 — Comprendre le code (2026-12-27, commit `76530e1`, poussé, publiée en 0.22.0)
- Ajout au moteur, versionné, hors des chemins de l'empreinte de conformité :
  - `engine/explain/mapping.py`, contrat `translation-mapping` 1.0.0 (schéma dans `shared/schemas/`) ;
  - action `translation_mapping` de `engine.cli` ;
  - route `POST /api/v1/translation/mapping` de `server.ts`, qui n'écrit pas dans l'historique.
  Les correspondances sont observées pendant une seconde génération, identique à la traduction, sinon rien n'est
  donné. Les générateurs restent inchangés. Les identifiants d'une analyse refaite sont ramenés à ceux de la
  traduction, à IR identique (le front Java numérote ses nœuds avec un compteur).
- Interface :
  - « Comprendre la transformation » dans l'espace de traduction et au laboratoire, avec deux vues : comparaison ligne par ligne (`TranslationInsight.tsx`) et explorateur de l'IR (`IRExplorer.tsx`) ;
  - panneau « Comprendre cette partie » (`Understand.tsx`), où chaque phrase dit sa provenance ;
  - laboratoire (`LabView.tsx`, `src/lib/lab.ts`) ;
  - détail d'un fichier dans le graphe d'un projet (`ProjectFileInsight.tsx`, `src/lib/impact.ts`) ;
  - parcours en trois temps, masquable, avec une note « Nouvelle découverte ».
  Détail dans `CHANGELOG.md`.
- Un exemple du laboratoire annonce son résultat par cible (statut et codes de diagnostic). Les tests le
  revérifient contre le moteur : si le moteur change, il faut mettre `src/lib/lab.ts` à jour.
- Tests ajoutés (`npm run validate` : VALIDÉ, 511 tests en 413 s, aucun ignoré) :
  - `tests/test_explain_mapping.py` (12) ;
  - `tests/frontend/understanding.test.ts` (26), qui confronte au moteur les correspondances des dix-huit sens et chaque exemple du laboratoire pour chacune de ses cibles ;
  - route ajoutée à `tests/server/access.test.ts`.
- Essayé dans le navigateur intégré, sur une instance à part (port 3311, base et espace de travail temporaires ; le serveur de développement du port 3000 n'a pas la nouvelle route tant qu'il n'est pas relancé) :
  - traduction Python → TypeScript, vue ligne par ligne, panneau, passage vers l'IR ;
  - laboratoire, dont un refus ;
  - graphe du projet de démonstration `04-dependances` ;
  - mode sombre et 375 px (aucun débordement).

### Paramètres › Version et mises à jour (2026-12-28, commit `953ddb2`, poussé, publié en 0.23.0)
- Demande de l'utilisateur : dans Paramètres, la date de sortie de la version, la date de la dernière vérification,
  un bouton « Vérifier les mises à jour », et une vérification régulière.
- Décisions de l'utilisateur :
  - source des versions : les publications de `github.com/nouhailler/swinux-Linux` (public), où il met toutes ses applications de bureau ;
  - vérification automatique **désactivée par défaut**.
  CodeTranslator n'y est pas encore publié : en attendant, le résultat dit « Pas encore publié ».
- `server/updates.ts` et les routes `/api/v1/updates` et `/api/v1/updates/check` font une seule requête GET à
  `api.github.com`, sans donnée, avec un User-Agent générique. L'application ne télécharge ni n'installe rien.
- La date de sortie vient du titre daté de `CHANGELOG.md`, recopié dans le paquet (`release.json`) par `build_deb.py`.
  **Chaque publication doit donc avoir son titre `## <version> — AAAA-MM-JJ`**, faute de quoi le paquet ne se construit pas.
- **Publié sur swinux-Linux** le 2026-12-28 : publication `codetranslator`
  (https://github.com/nouhailler/swinux-Linux/releases/tag/codetranslator), créée à la main avec le compte `nouhailler`,
  non marquée « Latest », un seul fichier : `codetranslator_0.23.0_amd64.deb` (même empreinte que la release d'origine),
  remplacé le 2026-12-29 par `codetranslator_0.24.0_amd64.deb`, puis le 2026-12-30 par `codetranslator_0.24.1_amd64.deb` (§5.1).
  - Vérifié avec `server/updates.ts` : une installation en 0.23.0 est « à jour », une en 0.22.0 se voit proposer 0.23.0.
  - **À chaque nouvelle version, le faire à la main** : remplacer le `.deb` de cette publication
    (`gh release upload codetranslator <deb> -R nouhailler/swinux-Linux`, puis supprimer l'ancien fichier).
  - L'index du dépôt (`index.json`, `index.tsv`, lus par swinux.ch et son script d'installation) n'a pas été touché : l'action
    nocturne `scripts/sync.sh` le réécrit à partir de `www.swinux.ch/linux/candidates.json`, où CodeTranslator n'est pas.
  - Même ajouté à cette liste, la synchronisation ne le trouverait pas : son jeton (`SOURCE_TOKEN`) ne lit que les dépôts de
    `nouhailler`, et elle lit `releases/latest`, qui ignore les préversions (toutes celles de CodeTranslator).
- Essayé dans le navigateur intégré, sur une instance à part (port 3311) :
  - vraie requête à GitHub : « Pas encore publié » ;
  - case automatique cochée puis décochée, sans que « Enregistrer » l'écrase ;
  - sombre et 375 px.
- `npm run validate` : VALIDÉ, 526 tests en 321 s, aucun ignoré.

### Accueil : nouvelle page d'entrée (2026-12-29, commit `1dc4e3f`, poussé, publié en 0.24.0)
- Demande de l'utilisateur : une landing page « premium » à la place de l'accueil, accessible aux débutants, sans rien
  promettre que le moteur ne fasse, intégrée à la navigation existante (pas de routeur ni d'application à part).
- `src/views/HomeView.tsx` compose `src/components/landing/` ; données dans `src/lib/landing.ts`. Les actions de l'ancien
  accueil (traduire, projets, découvrir, un bouton par sens) sont toutes conservées.
- **L'exemple du hero est une vraie sortie du moteur**, figée : si le moteur change cette traduction, `landing.test.ts`
  échoue ; recopier alors la nouvelle sortie (`python3 -m engine.cli translate`) et revoir les correspondances.
- Aucun chiffre du moteur n'est écrit dans les composants (un test le vérifie) : tout vient de `useEngine`.
- Vérifié dans Chromium sans interface (CDP) : aucun débordement horizontal à 320, 375, 768, 1280, 1440 et 1920 px, clair,
  sombre et mouvement réduit ; ordre de tabulation, focus visible, « Découvrir comment ça marche » qui place le focus sur la
  section, et chaque bouton qui ouvre le bon écran.
- Liens externes : dépôt, installation (ancre du README), documentation, licence et publication swinux-Linux répondent tous
  200 sans connexion depuis que le dépôt est public (2026-12-29).
- Limites : pas de logos de langages (aucune ressource fiable dans le
  dépôt : monogrammes colorés) ; le bundle dépasse toujours 500 kB.

### Installation curl : `install.sh` (2026-12-29, commit `96a5f73`, poussé, publié en 0.24.0)
- Demande de l'utilisateur : un mode d'installation « universel » avec curl, proposé sur l'accueil, en vue d'un portage
  futur vers Windows et macOS.
- `install.sh` (racine, POSIX sh) installe le **tag publié** `v$DEFAULT_VERSION` depuis les sources : `npm ci`,
  `npm run build`, application dans `~/.local/opt/codetranslator/app`, commande `~/.local/bin/codetranslator` (serveur
  `tsx server.ts` en `NODE_ENV=production`, en arrière-plan par `nohup`, PID dans `~/.local/state/codetranslator`, pas de
  systemd). Mêmes réglages et données que le paquet. **`DEFAULT_VERSION` doit suivre `package.json`** et son tag doit
  exister : `landing.test.ts` le vérifie, donc à chaque publication, changer la version du script avec celle du paquet.
- Essayé ici (2026-12-29) sous `dash`, `HOME` temporaire, port 3310, avec une copie du script dont seul le contrôle du
  paquet installé pointait ailleurs (le paquet est installé sur cette machine) : installation en ~10 s, l'exemple du hero
  traduit et validé par `tsc --noEmit --strict` dans Bubblewrap, `status`, `stop` sans processus restant ; refus sous
  Windows (uname simulé), Node.js trop ancien et paquet présent.
- **Non essayé** : macOS (aucune machine ; `npm ci` doit y prendre la variante darwin du compilateur TypeScript natif) et
  WSL 2. La page et le README le disent ; ne pas les annoncer comme pris en charge avant un essai réel.
- Accueil : bloc « Installation en une commande » dans la section open source (`InstallCommand`, données `INSTALL` de
  `src/lib/landing.ts`), bouton Copier (repli si le presse-papiers est refusé), script à lire d'abord, état par système.
  Vérifié dans Chromium sans interface à 320, 375 et 1440 px, clair et sombre, sans débordement.

### Logo et captures du README (2026-12-29, commit `33ee035`, poussé, publié en 0.24.1)
- Demande de l'utilisateur : des captures d'écran dans le README, de la mise en forme et des icônes, et un logo s'il
  n'existait pas.
- **Logo unique** : `src/assets/logo.svg`. Il reprend l'ancienne icône du menu Debian (`deb/codetranslator.svg`, supprimée), avec
  le dégradé indigo → violet de l'interface. Il sert de favicon (`index.html`), de marque dans la barre latérale (`App.tsx`,
  importé par Vite) et d'icône du paquet (`build_deb.py` le copie). Le serveur de développement ne sert que `src/` : ne pas
  le mettre dans `public/`.
- **Captures** : `docs/assets/screenshots/*.webp`, en WebP à 2×, 1,3 Mo au total, hors du paquet (`docs/` n'est pas livré).
  Prises dans Chromium sans interface piloté par CDP, sur un serveur lancé avec une base et un espace de travail
  temporaires, à 1440 × 900 et 390 px : accueil clair et sombre (`<picture>` qui suit le thème de GitHub), traduction
  Python → Rust, ligne par ligne, rapport de sandbox, tableau de bord, graphe d'un projet de démonstration, téléphone.
  Le chemin absolu d'un projet importé apparaît sous son titre : la capture du graphe est cadrée en dessous.
  À refaire quand l'interface change beaucoup.
- README : en-tête centré (logo, devise, badges, liens rapides), section « 📸 Aperçu » avec une légende par capture.

### Graphe d'un projet : diagnostics lisibles (2026-12-30, commit `90e7a7e`, poussé, publié en 0.24.1)
- Le défaut, vu le 2026-12-29 sur la démonstration « Application métier » (`app/__main__.py`, onglet Dépendances) :
  dans le panneau latéral, chaque message de diagnostic s'écrivait une syllabe par ligne.
- Cause : la ligne (badge, message, bouton « Comprendre ») est un `flex flex-wrap`, et le message était en
  `min-w-0 flex-1`. Avec une base de 0, il ne passait jamais à la ligne : il gardait les ~45 px laissés entre le badge
  et le bouton, et `break-words` le coupait lettre à lettre.
- Correctif : la classe `ROW_MESSAGE` de `src/components/ui.tsx` (`min-w-0 flex-[1_1_12rem] break-words`). Elle est
  utilisée par `ProjectFileInsight.tsx` et par la liste « Diagnostics du moteur » de `TranslationInsight.tsx`, qui
  avait le même motif et l'aurait montré sur téléphone. Quand la place manque, le message passe sur sa propre ligne,
  sinon il reste à côté du badge.
- `tests/frontend/diagnostics-layout.test.ts` (2 tests) rend le panneau avec les deux diagnostics réels et vérifie la
  classe des messages ; il échoue avec l'ancien code (essayé).
- Mesuré dans Chromium sans interface, en projet et en traduction :
  - panneau du graphe : messages de 230 px, 3 à 4 lignes, en clair et en sombre à 1440 px et à 390 px ;
  - espace de traduction : une ligne à 1440 px, deux ou trois à 390 px.
- `Understand.tsx` (provenance et texte, ligne 57) a le même `flex-1` mais pas de bouton à droite : laissé tel quel.

### Tutoriel vidéo dans l'accueil (2026-12-30)
- Demande de l'utilisateur : intégrer la vidéo YouTube du tutoriel (`TKsaCvhXg7s`, produite par `video/scenarios/tutoriel-fr.ts`).
- `src/components/landing/TutorialVideo.tsx`, section `#tutoriel` entre « Fonctionnement » et « Expériences », dans
  « Sur cette page ». Données dans `TUTORIAL` de `src/lib/landing.ts` : chapitres recopiés de
  `video/output/tutoriel-fr.chapters.txt` (non suivi par git, comparés à la main), durée 9 min 51.
- Affiche locale jusqu'au clic : aucune requête vers YouTube avant (vérifié par `performance` dans Chromium), puis iframe
  `youtube-nocookie.com/embed/…?autoplay=1&rel=0&hl=fr[&start=N]`. Le paramètre `si` de l'extrait fourni (traceur de
  partage) est retiré.
- L'iframe porte `referrerPolicy="strict-origin-when-cross-origin"` : le serveur envoie `Referrer-Policy: same-origin`,
  et sans Referer le lecteur YouTube refuse de jouer (erreur 153). Lecture vérifiée depuis l'application (port 3000) et
  depuis `dist/site` servi en statique.
- Mise en page vérifiée à 320, 375 et 1440 px, en clair et en sombre : sous 30rem de large, l'affiche cache le logo.
- Si une nouvelle vidéo remplace celle-ci : changer `videoId`, `duration` et `chapters` de `TUTORIAL`.

### Site public : l'accueil en site statique (2026-12-30)
- Demande de l'utilisateur : publier l'accueil sur Cloudflare Pages. Servi seul, `dist/` (l'application entière)
  affichait « Moteur indisponible – Erreur HTTP 404 » et des boutons vers des écrans sans serveur : d'où une
  construction à part.
- `site.html` → `src/site/main.tsx` → `PublicSite.tsx`. `vite build --mode site` (`npm run build:site`) écrit
  `dist/site/`, et l'extension `public-site-index` de `vite.config.ts` y renomme `site.html` en `index.html`.
- La page est `src/components/landing/Landing.tsx`, commune avec `HomeView`. Le contexte `PublicSite` de
  `landing/shared.tsx` change trois choses :
  - `NavButton` mène à l'installation (`#installation`, le bloc curl) avec son `publicLabel`, ou disparaît s'il n'en a
    pas (parcours guidé, portes des quatre expériences) ;
  - les sens sont des étiquettes, plus des boutons ;
  - « Voir le détail par sens » est un lien vers le README.
- **Instantané** `src/site/snapshot.json` (7,7 ko), écrit par `scripts/site_snapshot.py` depuis `engine.cli` :
  - version de `package.json` et date de son titre du CHANGELOG ;
  - version du moteur et de l'IR ;
  - sens déclarés (sans les paires indisponibles) ;
  - connecteurs par identifiant.
  `--check` échoue s'il ne correspond plus ; `public-site.test.ts` le lance.
- `tests/frontend/public-site.test.ts` (7 tests) :
  - le bundle du site n'a ni `api.ts`, ni `useEngine.ts`, ni `App.tsx` ;
  - toutes les actions sont `data-nav="install"` ;
  - aucun état « indisponible » ;
  - une étiquette par sens ;
  - la version dans le pied de page.
  Il échoue si le mode est coupé (essayé).
- Vérifié en servant `dist/site/` en statique :
  - seuls le JS, le CSS et le logo sont chargés, aucune requête `/api` ;
  - « Installer CodeTranslator » amène sur le bloc d'installation et y place le focus ;
  - pas de débordement à 320, 375, 768 et 1440 px, en clair et en sombre ;
  - le thème est retenu après rechargement.
  En dessous de 380 px, le bouton du thème n'affiche que son icône.
- Restes : non déployé ; pas d'`og:image` ; Google Fonts chargées comme dans l'application.

---

## 3. 🧰 Méthode pour ajouter un couple (suivie pour JavaScript, Java, C++, JavaScript → TypeScript, C → Rust, C++ → Rust, Ruby → Python, Perl → Python, Java → Kotlin, PHP → Python, R → Python, MATLAB → Python, C# → Java, Python → Rust, Java → Python et C# → Python)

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

### 3 bis. 🆕 En plus, pour un nouveau langage **source** (appris avec JavaScript, C, C++, Ruby, Perl, Java, PHP, R, MATLAB et C#)

1. **Analyseur** `languages/<source>/` (ou `languages/<langage>/source/` si le langage est déjà une cible) : lexique,
   analyse syntaxique, abaissement vers l'IR où **toutes les règles implicites deviennent explicites** ; une
   construction hors du sous-ensemble lève un diagnostic précis (jamais une traduction approximative). Réutiliser un
   analyseur voisin par sous-classe et points d'extension, jamais par copie (C++ prolonge le C, JavaScript le
   TypeScript).
2. **Connecteur** : capacités `detection`, `syntax`, `to_ir` ; `parse_to_ir`, `parse_project_to_ir` (si l'analyse
   d'un fichier dépend des autres : types inférés, en-têtes), `analyze_semantics`, `outline` (résumé lu sans les
   règles du sous-ensemble, pour le graphe et l'interface).
3. **Projets** : extensions dans `engine/project/importer.py`, `TARGETS` et `HEADER_EXTENSIONS` dans
   `engine/project/model.py`, résolveur d'imports dans `engine/project/graph.py` (`ModuleResolver`), bibliothèque
   standard dans `engine/project/dependencies.py` (`DEMONSTRATED`, `is_stdlib`), lanceur source dans
   `engine/project/scaffold.py`, fichier d'exemple dans `engine/project/service.py`.
4. **Validation de la source** : `_check` (syntaxe de la source) et `_observe` (exécution) dans
   `engine/conformance/validator.py`, pilote d'appels écrit à partir des signatures (`native_driver.py` pour les
   langages compilés), erreurs normalisées dans le harnais.
5. **Interface** : option source de `TranslateView.tsx` (et `handleSourceLangChange`, `canSwap`, langage Monaco,
   cibles désactivées), exemple, enum `source_language` de `/validation/snippet` dans `server.ts`.
6. **Pièges déjà rencontrés** : le lieur de projet (`engine/project/linker.py`) recalcule `callee` à partir de
   l'opérande d'un appel, donc la nature d'un appel (méthode, champ) doit être portée par le nœud `member`
   (`operator`), pas par le nom ; un en-tête d'un langage voisin (`.h` dans un projet C++) doit être lu comme en-tête
   du projet ; l'empreinte de conformité doit couvrir les nouveaux fichiers (`suite.py`, `fingerprint`).
7. **Pour un langage dynamique** (appris avec Ruby) : ne jamais supposer qu'une règle de la cible convient ; chaque
   opérateur et chaque méthode passe par une fonction de sémantique, **comparée à l'interpréteur source** par des
   tests différentiels (des différences n'apparaissent qu'ainsi : ordre des opérandes d'une comparaison, messages,
   conversions). Comparer sans normalisation (`strict`), donner aux paramètres des valeurs de plusieurs types,
   partager les classes d'exception entre modules.
8. **Leçons de Perl** : lire l'algorithme de l'interpréteur plutôt que sa documentation (les drapeaux IV/NV décident
   de l'affichage et de la voie entière ou flottante) ; sonder chaque cas limite avec `perl -MB` ; quand une
   différence n'est pas observable par le programme (5 contre 5.0 en Perl) ou dépend d'un état caché (`$!`), la
   nommer par une règle de comparaison au lieu de l'ignorer ; charger un module seul dans le harnais exige le même
   environnement que dans le programme (`@INC`) ; une valeur de contexte (liste ou scalaire) doit accompagner chaque
   appel.
9. **Leçons de Java → Kotlin** : entre deux langages typés, les différences sont dans les règles implicites
   (promotions, rétrécissement des affectations composées, `char`) ; un générateur d'expressions au hasard typées
   selon les règles de la source, exécutées des deux côtés, trouve ce que le catalogue ne trouve pas. Un outil lancé
   par la JVM se monte comme des jars sous le `java` du système (pas de binaire à part) ; prévoir 1 Go et des
   délais de 60 s pour un compilateur JVM.
10. **Leçons de PHP** : une sémantique de valeurs (tableaux copiés) se garde par des copies explicites aux bons
    endroits (lecture d'une variable, entrée de fonction, retour) et une copie profonde, puis par des tests qui
    modifient la copie ; une classe de valeurs (`_PhpArray`) doit être partagée entre modules comme les exceptions ;
    un programme sans fonction n'est pas jugé par la suite (mettre une fonction dans un dernier fichier du cas) ;
    les messages qui citent un chemin (« called in ») demandent le chemin réel du fichier d'origine à l'exécution.
11. **Leçons de MATLAB** : quand la référence est un autre interpréteur (Octave pour MATLAB), lire ses m-files et son
    code C++ (`dim_vector::hvcat`, `validsetargs`) plutôt que la documentation de MATLAB ; sonder chaque fonction sur
    chaque sorte de valeur (nombre, logique, texte, cellule, structure, poignée) : les messages d'erreur dépendent du
    type. Les entrées automatiques de la suite atteignent des branches que les cas déclarés n'atteignent pas : garder
    les fonctions du catalogue par des `error(…)` explicites plutôt que de retirer ces entrées. Un nom appelé peut être
    une fonction du langage ou un fichier du projet : le résolveur doit distinguer les deux (`builtin`), sinon
    l'interface affiche des dépendances fantômes. Essayer un projet réel dans l'application révèle ce que le
    catalogue ne montre pas (ici `assert` et les dépendances).
12. **Leçons de C#** : quand la cible tourne sur une autre plateforme (JVM contre .NET), les différences sont dans les
    bibliothèques plus que dans le langage : affichage et analyse des nombres, formats, arrondis, messages
    d'exception. Les rassembler dans **une** classe de la cible (`DotNet.java`) et la comparer à la référence par un
    programme différentiel sur des milliers de valeurs tirées au hasard avant d'écrire le catalogue. Vérifier ce que
    le compilateur source refuse avant de le refuser (`csc` accepte `a / 0` pour une variable `a`, refuse `5 / 0`).
    Un analyseur voisin se prolonge par sous-classe (C# prolonge Java) ; les noms changent de casse, donc chercher les
    collisions. Un module à instructions de premier niveau se compile sans `-main`.

---

## 4. 📏 Règles de travail en vigueur

- 🚫 **Pas de CI distante** : la facturation GitHub n'est pas activée, par choix. `npm run validate` avant chaque
  commit ; seul `VALIDÉ` compte (`INCOMPLET` = des tests ont été ignorés). Le workflow GitHub ne se lance qu'à la main.
- 🔁 Tout changement dans `engine/`, `languages/`, `sandbox/` ou un catalogue impose
  `python3 -m engine.conformance.suite --write` (environ 60 s), sinon la matrice est « périmée » et un test échoue.
  Le relancer **après** la dernière modification du moteur, juste avant `npm run validate`.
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

0. **Préversion 0.24.1 : publiée** le 2026-12-30 (`v0.24.1` sur `a916fb6`, logo et diagnostics lisibles).
   Conformité réécrite : 2095/2095 en 285,3 s. Lint (hors `video/`, voir plus bas), tests de l'interface 91/91 et du
   serveur 23/23. `npm run build:deb` : 9,8 Mo, déballé et lancé avec un dossier personnel vide : moteur `0.24.1-phase5`,
   sandbox disponible, **les dix-huit sens en `no_difference`** ; `release.json` : 0.24.1, 2026-12-30 ; l'icône du
   paquet est `src/assets/logo.svg`, la règle `flex-[1_1_12rem]` est dans le CSS. Dépendances inchangées ; `apt-get -s` :
   mise à jour 0.24.0 → 0.24.1 acceptée. Empreinte du `.deb` :
   `a6542211b17b205c21ce1788c26a1ea38b56243a52016b1c944d8bdb41e10107` (`SHA256SUMS` revérifié après téléchargement).
   swinux-Linux : `.deb` de 0.24.1 ajouté, celui de 0.24.0 retiré, texte mis à jour (v0.24.1). `server/updates.ts` contre
   le vrai GitHub : 0.24.0 → « update_available 0.24.1 », 0.24.1 → « up_to_date ». Installation curl de `v0.24.1`
   depuis `raw.githubusercontent.com` (copie dont seul le contrôle du paquet installé est détourné, dossier personnel
   vide, port 3310) : installée en 15 s, moteur `0.24.1-phase5`, logo servi, exemple du hero validé par `tsc` dans
   Bubblewrap, `/api/v1/updates` : 0.24.1, 2026-12-30, source `sources`.
   - Un dossier `video/` (configuration video-studio, non suivi) et une modification de `.gitignore` sont apparus le
     2026-12-30 à 11:40, hors de cette session : laissés tels quels, hors des commits. Ils font échouer `npm run lint`
     (module `@nouhailler/video-studio` introuvable) ; le lint a été vérifié en excluant `video/`.
0 a. **Préversion 0.24.0 : publiée** le 2026-12-29 (`v0.24.0`, nouvel accueil et installation curl).
   Version montée (`6413cc6`), conformité réécrite (2095/2095, 328,4 s). `npm run build:deb` : paquet de 9,8 Mo déballé et
   lancé avec un dossier personnel vide : moteur `0.24.0-phase5`, sandbox disponible, **les dix-huit sens en `no_difference`** ;
   `release.json` : 0.24.0, 2026-12-29 ; le nouvel accueil et la commande curl sont dans le bundle. `apt-get -s` : mise à jour
   0.23.0 → 0.24.0 acceptée. `SHA256SUMS` de la release : `81170fc5dbdffa312dca59b8a26afb23acf2693c77a8b042a335fe93b9f1958d`
   (écrit à part, retéléchargé et vérifié ; le `release/SHA256SUMS` local n'a pas été modifié).
   swinux-Linux : `codetranslator_0.24.0_amd64.deb` ajouté à la publication `codetranslator`, celui de 0.23.0 retiré, texte
   mis à jour (v0.24.0). `server/updates.ts` contre le vrai GitHub : 0.23.0 → « update_available 0.24.0 », 0.24.0 → « up_to_date ».
   Installation curl de `v0.24.0` depuis `raw.githubusercontent.com` (copie dont seul le contrôle du paquet installé est
   détourné, dossier personnel vide, port 3310) : installée, moteur `0.24.0-phase5`, exemple du hero validé par `tsc` dans
   Bubblewrap, `/api/v1/updates` : 0.24.0, 2026-12-29, source `sources`.
   **À chaque publication** : monter aussi `DEFAULT_VERSION` de `install.sh` (un test le vérifie, et le tag doit exister),
   et, après le titre daté du CHANGELOG et la conformité, relancer `python3 scripts/site_snapshot.py` (instantané du site
   public ; `public-site.test.ts` échoue sinon).
0 b. **Préversion 0.23.0 : publiée** le 2026-12-28 (`v0.23.0`, Paramètres › Version et mises à jour).
   Version montée, conformité réécrite (2095/2095, 293,7 s). `npm run build:deb` : paquet de 9,8 Mo déballé et lancé avec un
   dossier personnel vide ; `/api/v1/updates` y renvoie 0.23.0, sortie le 2026-12-28, source `package`, vérification
   automatique désactivée. À la demande de l'utilisateur, ni `npm run validate` complet ni les dix-huit sens depuis le paquet
   n'ont été relancés : le moteur ne change pas (règle : tests proportionnés au changement). `SHA256SUMS` de la release : `37919540040fc124079b3b14f15f15afd7852465c339fa301f57d93fe4a4212e` (retéléchargé et vérifié). Release sur `d6d12cc`.
   Publié aussi sur swinux-Linux (publication `codetranslator`, à la main, 2026-12-28) : la vérification des mises à jour le trouve.
0 ter. **Préversion 0.22.0 : publiée** le 2026-12-27 (`v0.22.0`, interface des Phases UI 1 et 2, dix-huit sens).
   Version montée (`b098646`), conformité réécrite (2095/2095, 375,4 s), `npm run validate` VALIDÉ (511 tests).
   `npm run build:deb` a construit `release/codetranslator_0.22.0_amd64.deb` (9,8 Mo), l'a déballé et lancé avec un
   dossier personnel vide (moteur `0.22.0-phase5`, sandbox disponible, route `/translation/mapping` vérifiée — ajoutée
   à `scripts/build_deb.py`), puis a traduit, compilé et exécuté un fichier par sens : `no_difference` dans les
   dix-huit. `apt-get -s` : mise à jour 0.21.0 → 0.22.0 acceptée. `SHA256SUMS` de la release : `261e6dd535dc77adf23acae2218a696f878497c1ec3c104c555ee467cedd8d17`
   (écrit à part, retéléchargé et vérifié ; le `release/SHA256SUMS` local n'a pas été modifié). À installer par
   l'utilisateur, puis essayer la nouvelle interface sur le service installé.
0 bis. **Préversion 0.21.0 : publiée** le 2026-12-27 (`v0.21.0`, dix-huit sens). `npm run build:deb` a construit
   `release/codetranslator_0.21.0_amd64.deb` (9,7 Mo, 59 s), l'a déballé et lancé avec un dossier personnel vide
   (moteur `0.21.0-phase5`, sandbox disponible), puis a traduit, compilé et exécuté des deux côtés en sandbox un
   fichier par sens : `no_difference` dans les dix-huit. Installation simulée par `apt-get -s` : mise à jour
   0.19.0 → 0.21.0 acceptée. `SHA256SUMS` de la release : `f28c43ae8353b7f12a7709c44eb61174f8fc7060a671fa51b3d2ea4bf6639945` (écrit à part : le `release/SHA256SUMS` local n'a
   pas été modifié). Pas encore installée par l'utilisateur ; ensuite, essayer sur le service installé Java → Python
   et C# → Python (le service doit trouver `java` et `/usr/share/dotnet`), ainsi que les cinq sens du point 1.
1. **Préversion 0.19.0 : publiée** le 2026-12-26 (`v0.19.0`, seize sens). `npm run build:deb` a construit
   `release/codetranslator_0.19.0_amd64.deb` (9,7 Mo, environ 1 min), l'a déballé et lancé avec un dossier personnel
   vide (moteur `0.19.0-phase5`, sandbox disponible), puis a traduit, compilé et exécuté des deux côtés en sandbox un
   fichier par sens : `no_difference` dans les seize (outils trouvés : node, tsc, python, java, g++, gcc, rustc, ruby,
   perl, kotlinc, php, rscript, octave, csharp). Installation simulée par `apt-get -s` : mise à jour 0.14.0 → 0.19.0
   acceptée. `SHA256SUMS` de la release : `b44c0035d4f4de7a1d0cd3a619df1652d6ec15e1c1f4c408569b60c2284f0252`
   (écrit à part : le `release/SHA256SUMS` local, plus ancien, n'a pas été modifié).
   - **Installée par l'utilisateur le 2026-12-26** (`codetranslator stop`,
     `sudo apt install ./release/codetranslator_0.19.0_amd64.deb`, puis `codetranslator` : service sur le port 3210,
     moteur `0.19.0-phase5`, sandbox disponible). Reste à essayer sur le service installé les cinq sens nouveaux pour
     un paquet : PHP → Python, R → Python, MATLAB → Python, C# → Java, Python → Rust. Le service doit trouver `/usr/bin/php`, `/usr/bin/Rscript` et `/usr/lib/R/bin/exec/R`,
     `/usr/bin/octave-cli` avec `/usr/share/octave` et `/usr/lib/x86_64-linux-gnu/octave` (`_system_octave`),
     `/usr/share/dotnet` avec `dotnet`, `csc.dll` et `packs/Microsoft.NETCore.App.Ref` (`_system_dotnet`), et le
     `rustc` de rustup (`~/.cargo/bin`, ajouté au `PATH` du service depuis 0.14.0).
   - Les sens C → Rust et C++ → Rust demandent les bibliothèques des sanitizers de gcc (`libasan`, `libubsan`) : à
     vérifier sur une machine sans outils de développement. `kotlinc` n'est pas un paquet Debian : documenté dans le
     README (cherché dans `~/.local/opt/kotlinc`, `~/.local/bin`, `/opt/kotlinc`…), pas embarqué. Le SDK .NET vient
     du dépôt de Microsoft (`packages-microsoft-prod.deb`), pas de Debian.
   - Petit reste : `/api/v1/health` répond encore `"phase": "4"` (texte figé dans `server.ts`).
1 bis. **Préversion 0.14.0** (2026-12-24, onze sens), gardée pour mémoire : la vérification des sens depuis le paquet
   déballé date d'elle ; corrigé alors : le lanceur imposait un `PATH` système et le service installé ne trouvait pas
   le `rustc` de rustup (`~/.cargo/bin` et `~/.local/bin` ajoutés après les dossiers du système). Installée le
   2026-12-24 (mise à jour 0.5.1 → 0.14.0 par `sudo apt install` ; avis sans conséquence d'apt : le `.deb` du dossier
   personnel est lu en root, `_apt` n'y ayant pas accès) et essayée : les onze sens passent sur le service installé.
1 ter. **Prochaine préversion** (après 0.21.0) : à chaque nouveau couple, ajouter un exemple à `SNIPPETS` de `scripts/build_deb.py`,
   le paquet du langage à `Suggests`, et passer la description au nouveau nombre de sens ; publier quand
   l'utilisateur le demande (tag `vX.Y.Z`, release GitHub en préversion avec le `.deb` et `SHA256SUMS`).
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
8. **Compilateurs hors sandbox** : sans sandbox, `tsc`, `javac`, `g++`, `rustc` et `kotlinc` tournent sur la machine
   avec un environnement réduit ; risque diminué, pas supprimé (`CODETRANSLATOR_REQUIRE_SANDBOX=1` l'interdit).
9. **A21, partiel** : la référence FastAPI n'expose ni projets importés, ni validation, ni assistance IA, ni les
    sens JavaScript, Java, C++, C → Rust, C++ → Rust, Ruby → Python, Perl → Python, Java → Kotlin, PHP → Python,
    R → Python et MATLAB → Python (non vérifié).
10. **`mypy` non strict** : le corps des fonctions sans annotation n'est pas vérifié.
11. **Divers** : la traduction d'un projet refait l'analyse de l'import ; le message d'une division décimale par zéro
    diffère entre langages (avertissement) ; `bun.lock` est obsolète (`package-lock.json` fait référence) ; le
    workflow GitHub n'a jamais tourné. Un échec isolé de la suite sous la charge de `npm run validate` (Python →
    C++, « non comparé ») n'a pas été expliqué : si la raison enregistrée (`not_compared`) le montre de nouveau,
    regarder les durées et la mémoire des unités C++ pendant les compilations `kotlinc` simultanées.
12. **Durée de la suite** : 262,2 s pour 1995 cas (25,8 s de plus qu'avant l'ajout des 131 cas Java → Python, mesuré sur la suite entière) ; 236,4 s pour 1864 cas avant (les 164 cas Python → Rust ne coûtent que quelques secondes : un pilote rustc par projet de 12 cas) ; 250,9 s pour 1700 cas avant (les 90 cas C# → Java coûtent environ 55 s seuls : `csc` et une JVM par groupe) ; 201,6 s pour 1610 cas avant (les 110 cas MATLAB → Python coûtent environ 6,5 s seuls) ; 213,3 s pour 1500 cas avant (les 135 cas R → Python coûtent environ 12 s seuls) ; 194,9 s pour 1365 cas avant (les 131 cas PHP → Python coûtent environ 5 s seuls) ; 211,2 s pour 1234 cas avant, dont environ 140 s pour les 117 cas Java → Kotlin (chaque cas
    lance `kotlinc` dans une JVM neuve : environ 2,4 s et 365 Mo ; compiler tous les cas dans une seule JVM, ou garder
    un démon de compilation dans la sandbox, réduirait beaucoup ce temps). Avant : 71,0 s pour 1117 cas (61,6 s avant Perl → Python, dont les 118 cas coûtent environ 5 s seuls ; 59,9 s avant Ruby → Python, dont les 113 cas coûtent environ 4 s seuls ; 44,5 s avant C++ → Rust ; les 68 cas JavaScript → TypeScript coûtent
    environ 4 s, les 67 cas C → Rust environ 8 s seuls, les 99 cas C++ → Rust environ 15 s seuls, un projet par cas,
    en parallèle). Une unité C++ passe par `g++ -fsyntax-only`
    puis deux passages qui compilent chacun le programme de comparaison ; un en-tête `pyrt` précompilé ou une
    compilation unique réutilisée par les deux passages pourrait réduire ce temps.

### 5.3 📚 Documentation à rattraper

13. `docs/architecture/language-adapters.md` dit encore « en Phase 0, seul `demo-exp` est enregistré » : décrire les
    connecteurs, `pyrt`, les fonctions `__py*`, les catalogues de couche, le dialecte JavaScript et l'inférence,
    l'analyseur C (`languages/c/`), l'analyseur C++ qui le prolonge (`languages/cpp/source/`) et le générateur Rust
    (`languages/rust/`), l'analyseur Ruby (`languages/ruby/`) et le générateur Python depuis Ruby (`from_ruby.py`,
    `rbrt.py`, type `dynamic`), l'analyseur Perl (`languages/perl/`) et le générateur Python depuis Perl
    (`from_perl.py`, `plrt.py`, opérateurs `pl`/`fn`, type `scalar`), l'analyseur Java (`languages/java/source/`) et
    le générateur Kotlin (`languages/kotlin/`), l'analyseur PHP (`languages/php/`) et le générateur Python depuis PHP
    (`from_php.py`, `phprt.py`, opérateurs `php`/`fn`, types `array`/`any`/`bottom` portés par `value_type`, classe
    `_PhpArray`), avec les conventions d'IR qu'ils ajoutent (opérateurs d'appel `static`/`method`/`new`/`api`,
    `this_call`/`super_call`, `catch` imbriqués dans `IRException`).
14. `docs/architecture/overview.md`, `projects.md` (lanceurs Java, C++, Cargo ; en-têtes `merged` ; structure d'un
    en-tête rattachée au `.cpp` du même nom), `security.md` (politiques `java-*`, `cpp-*`, `c-*`, `rust-*`, outil
    `native`, montage de `g++`, `gcc`, `as`, `ld` et de la chaîne rustup sur `/opt/rust`, sanitizers) ne parlent ni
    de Java, ni de C++, ni de C, ni de Rust, ni de Ruby (politiques `ruby-*`, harnais `harness.rb`, comparaison
    stricte), ni de Perl (politiques `perl-*`, harnais `harness.pl`, règles `PERL_NUMBER` et `DIE_EXIT_STATUS`,
    montage de `/usr/share/perl/5.*`), ni de Kotlin (politiques `kotlin-*`, jars montés sur `/opt/kotlinc`), ni de
    PHP (politiques `php-*`, `php -n`, harnais `harness.php`, valeurs `map`, valeurs de test par type déclaré).
    Aucun document de `docs/` ne mentionne encore Rust, Ruby, Perl, Kotlin, PHP, R ni MATLAB (politiques `matlab-*`,
    outil `octave`, harnais `harness.m`, valeurs `mval`, règle `OCTAVE_USAGE_TEXT`, statut d'import `builtin`).
15. `docs/audit/phase-4.1-conformance.md` décrit la suite à 245 cas (état de l'audit, à garder) : ajouter une page
    ou une section pour la suite actuelle (dix-sept sens, 1995 cas, catalogues de couche).

### 5.4 🔤 Langages (Phase 5)

16. **Ruby → Python : fait (0.12.0)**, voir §2. Pistes pour l'étendre : hachages → `dict` (avec l'ordre
    d'insertion et `nil` pour une clé absente), symboles, `Struct` et classes simples, `format`/`%`, méthodes de
    chaîne restantes (`gsub`, `split` avec motif), blocs de plusieurs instructions dans `map`/`select`, `yield` vers un
    bloc unique, chaînes modifiables (aujourd'hui avertissement `STRING_MUTATION`).
17. **Perl → Python : fait (0.13.0)**, voir §2. Pistes pour l'étendre : hachages → `dict` (ordre non garanti en
    Perl : `keys` devra être trié ou refusé), références de tableaux (`\@t`, `[...]`, `$r->[0]`), `local $_`, `wantarray`
    pour les subs à double contexte, tranches `@t[...]`, `sort` par nom de sub, `printf`/`sprintf` vectoriels,
    `do { } while`, étiquettes de boucle, lecture de fichiers et de `<STDIN>` (entrée du harnais à prévoir),
    avertissements de `use warnings` (aujourd'hui non reproduits, seulement documentés).
17 ter. **Java → Kotlin : fait (0.14.0)**, voir §2. Pistes pour l'étendre : `null` → types nullables (`String?`),
    génériques, interfaces, héritage de classes (`open`), surcharges (Kotlin les accepte : il faudrait seulement
    les distinguer dans l'IR et dans le harnais), `Map`/`Set` → `HashMap`/`HashSet`, `enum` → `enum class`, `record` →
    `data class`, lambdas → lambdas Kotlin, `switch` avec chute, `equals`/`hashCode`.
17 quater. **PHP → Python : fait (0.15.0)**, voir §2. Pistes pour l'étendre : classes avec propriétés et méthodes
    (→ classes Python, avec la copie des objets par référence), `static` (→ attribut de fonction), références `&`
    (paramètres → valeur rendue, `foreach` par référence → écriture par clé), expressions régulières `preg_*` (motif
    PCRE → `re`, comme `regex.py` de Perl), `json_encode`/`json_decode`, `mb_*` (chaînes UTF-8), `sprintf` avec
    `%e` large, avertissements et dépréciations (aujourd'hui non reproduits), `switch` avec chute, `$f = 'nom'; $f()`.
17 quinquies. **R → Python : fait (0.16.0, `af9e4b1`)**, voir §2. Pistes pour l'étendre : matrices (`matrix`,
    `dim`, `apply`, `%*%` → listes de colonnes ou `_RVec` avec `dim`), facteurs (`factor`, `levels`, `table`),
    `data.frame` simple (liste nommée de colonnes de même longueur, `df$col`, `df[i, ]`, `nrow`, `print` en tableau),
    S3 (`structure(class = …)`, `UseMethod`, `print.maclasse`), environnements et `<<-` (cellules Python), expressions
    régulières complètes (traduction des motifs ERE/PCRE de R vers `re`), `regmatches`/`regexpr`, `Recall`,
    évaluation paresseuse réelle (arguments en fonctions sans paramètre, évaluées à la première lecture), `on.exit`,
    `repeat` avec valeur, `format` de listes, `as.character` des listes de vecteurs (`"c(1, 2)"`).
    Plan initial, gardé pour mémoire :
    - Ce qui attend : tout est vecteur en R (`x <- 5` est un vecteur de longueur 1), indices à partir de 1, `NA`
      distinct de `NULL` et de `NaN`, recyclage des vecteurs dans les opérations, entiers 32 bits (`5L`, débordement
      → `NA` avec avertissement) et doubles par défaut (`5` est un double), division entière `%/%` et modulo `%%`
      (signe du diviseur), `print` et `cat` qui n'affichent pas pareil (`[1]` en tête, 7 chiffres significatifs),
      `if` sur `NA` qui est une erreur, fonctions avec arguments nommés et valeurs par défaut paresseuses, `return`
      implicite, `stop()`/`tryCatch()`, `for (i in seq_len(n))`, `1:0` qui compte à rebours, listes (`list()`,
      `$`, `[[ ]]`), `paste`/`sprintf`/`format`.
    - À écrire : `languages/r/` (lexique : `<-`, `->`, `%op%`, chaînes, nombres `5L`/`1e3`/`0x`, commentaires ;
      analyse : appels avec arguments nommés, blocs, `function`, `if`/`else` comme expressions), abaissement vers
      l'IR, `languages/python/from_r.py` et `rrt.py` (vecteurs, `NA`, recyclage, affichage de `print`), harnais
      `harness.R` (lecture des appels JSON sans paquet externe : `jsonlite` absent de `r-base-core`, donc un petit
      lecteur JSON en R ou un format plus simple), politiques `r-check`/`r-run` (`Rscript --vanilla`), catalogue
      `r_to_python.txt`, tests `test_phase5_r_to_python.py` avec comparaisons différentielles contre `Rscript`.
    - Bloquer d'abord : `data.frame`, facteurs, `apply`/`lapply` sauf cas simples, environnements, S3/S4/R5,
      évaluation non standard (`substitute`, `quote`), graphiques, `library()` hors base.
17 sexies. **MATLAB → Python : fait (0.17.0, `20edb63`)**, voir §2. Pistes pour l'étendre : nombres complexes (paire de
    flottants dans `_MArray`, affichage `1 + 2i` d'Octave), entiers typés (`int32`… : saturation et arrondi de
    MATLAB), tableaux à N dimensions, `classdef` simple (propriétés, méthodes, valeur contre `handle`), fonctions
    imbriquées (variables partagées → cellules Python), `global`/`persistent` (attribut de module), `containers.Map`
    (→ `dict` ordonné par clé comme MATLAB), `\` et `/` matriciels (élimination de Gauss avec pivot partiel ; LAPACK
    donne des arrondis qu'il faudra comparer), `inv`/`det`, `assert(observé, attendu)` (tableau d'erreurs d'Octave),
    `feval` d'un nom littéral connu, texte d'aide après « Invalid call to » (tiré de la documentation d'Octave),
    caractères 128 à 255 (octets bruts sur la sortie, ordre d'octet signé), `fliplr`/`flipud` d'une poignée,
    avertissement « lcm: possible loss of precision » (non reproduit).
17 septies. **C# → Java : fait (0.18.0, `b9a68c1`)**, voir §2. Pistes pour l'étendre : héritage de classes
    (`virtual`/`override` → méthodes Java, `abstract`, `base.M()`) et interfaces (le front Java devra les représenter
    aussi pour Java → Kotlin), `struct` (copie à l'affectation : classe Java avec copie explicite), `enum` → `enum`
    Java (avec `ToString` du nom), `record` → `record`, `Dictionary<K, V>` → `LinkedHashMap` (ordre d'insertion de
    .NET tant qu'on ne supprime pas : à vérifier), `HashSet`, listes de listes, `null` et types nullables, génériques
    simples, lambdas `Func`/`Action` → interfaces fonctionnelles, LINQ simple (`Where`, `Select`, `Sum` → boucles ou
    flux), `out`/`ref` (cellule ou valeur rendue), paramètres optionnels (surcharges générées), `decimal` →
    `BigDecimal` avec les règles d'arrondi de .NET, `Math.Cbrt`/`Log2`, comparaison de chaînes ordinale explicite
    (`StringComparison.Ordinal`), motifs relationnels, `goto case`.
17 octies. **Python → Rust : fait (0.19.0, `6d92844`)**, voir §2. Pistes pour l'étendre : entiers sans limite (type `pyrt::Int`
    à deux représentations, `i64` puis grand entier, au lieu de l'arrêt au débordement), dictionnaires
    (`IndexMap`-like en `pyrt`, ordre d'insertion), classes (struct + `impl`, objets partagés en `Rc<RefCell<…>>`),
    plusieurs blocs `except` (l'IR devra les représenter), `raise` seul, f-strings, méthodes de texte, tranches,
    valeurs par défaut non littérales entre modules (qualifier les constantes : `crate::m::NOM`), variables de module
    calculées (`std::sync::LazyLock`), récursion profonde (`RecursionError` au lieu de l'arrêt par dépassement de
    pile), `print(..., end=...)`.
17 nonies. **Java → Python : fait (0.20.0, `c8b29e3`)**, voir §2. Pistes pour l'étendre : tout ce que
    l'extension du front Java apportera aussi à Kotlin (`null` → `None`, génériques → annotations, interfaces et
    héritage → classes Python, `Map`/`Set` → `dict`/`set` avec l'ordre de `HashMap` à reproduire ou à refuser, `enum`
    → `enum.Enum`, lambdas → `lambda` ou fonctions locales) ; enlever des enveloppes `_j_int` quand l'intervalle des
    valeurs est connu (compteurs de boucle bornés) ; `String.format` avec `%,.2f`, `%g`, `%h`, `%n` au milieu d'une
    largeur ; locale choisie (aujourd'hui C).
17 decies. **C# → Python : fait (0.21.0, `70d0d6e`)**, voir §2. Pistes pour l'étendre : tout ce que l'extension du front C#
    apportera aussi à Java (`null` → `None`, génériques, interfaces, héritage, `struct`, `record`, `enum`,
    `Dictionary` → `dict` (ordre d'insertion de .NET tant qu'on ne retire rien), lambdas, LINQ → compréhensions,
    tuples → tuples Python, paramètres optionnels et nommés → ceux de Python, plus simples qu'en Java), `decimal` →
    `decimal.Decimal` (règles d'arrondi de .NET), entiers non signés ; tables Unicode à revoir à chaque version de
    .NET ou de Python ; traduire un fichier seul sans la règle de Java sur les espaces de noms.
17 bis. **Ensuite, possibles sur cette machine** :
    - Étendre C++ → Rust : `std::string` → `String`, `std::map` → `BTreeMap`, plusieurs constructeurs, `enum class`
      → `enum`, références locales, exceptions → `Result`. Valeurs de test pour les structures et les vecteurs de
      structures (aujourd'hui `rust_driver` les déclare « sans valeur de test » : une fonction comme `perimeter` de
      l'essai n'est vérifiée qu'à travers ses appelants). Écrire un caractère avec une largeur (`%3c`, `setw`) en
      octet brut. Simplifier `let this: T = T { … }; this` en expression directe quand le constructeur n'a pas de
      corps.
    - Étendre C → Rust : `struct` → `struct`, `enum` → constantes ou `enum`, pointeurs en paramètre de sortie →
      `&mut`, chaînes `const char *` → `&str`.
    - Autres langages présents (vérifié le 2026-12-24 par `command -v`, complété depuis) : aucun en dehors de ceux déjà
      traduits ; ni Lua, Go ni Swift (Kotlin installé le 2026-12-24 pour Java → Kotlin, `php-cli` le même jour pour
      PHP → Python, `r-base-core` le 2026-12-25 pour R → Python, Octave le 2026-12-25 pour MATLAB → Python, le SDK
      .NET 10 le 2026-12-26 pour C# → Java). **Chaque langage installé a maintenant au moins un sens.**
    - Nouveaux couples sans installation, entre langages déjà présents : Python → Rust **fait (0.19.0)**,
      Java → Python **fait (0.20.0)**, C# → Python **fait (0.21.0)** ; **Kotlin → Java** proposé ensuite (premier
      analyseur Kotlin ; `kotlinc` est présent pour servir de référence, `javac` pour vérifier), TypeScript →
      JavaScript (retrait des types), Python → Kotlin.
18. **Demandent une installation (avec accord)** : Go → Rust (`golang-go`), Lua → Python (`lua5.4`), Swift (toolchain
    de swift.org, hors dépôts Debian). MATLAB → Python (Octave, 2026-12-25) et C# → Java (SDK .NET, 2026-12-26) sont
    faits. Windows 11 et macOS sont disponibles si un couple l'exige.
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

24 quater. **C++ → Rust** : sous-ensemble sans modèles, héritage, surcharges, pointeurs, `std::string`, conteneurs
    autres que `std::vector`, itérateurs (sauf `sort`/`reverse` sur tout le vecteur), lambdas ni exceptions ; un seul
    constructeur par structure ; `std::cout` sans manipulateurs ; un caractère avec une largeur (`%3c`) au-delà de 127
    s'écrit encore en UTF-8 ; une structure ou un vecteur de structures en paramètre n'a pas de valeurs de test
    (fonction vérifiée à travers ses appelants) ; une structure d'un en-tête sans fichier `.cpp` du même nom est
    refusée ; un fichier C++ nommé `main.cpp` devient `src/main_c.rs` (règle des noms réservés de Rust).

24 quinquies. **Ruby → Python** : sous-ensemble sans classes, modules, hachages, symboles, lambdas ni `yield` ; un
    bloc ne contient qu'une expression (sauf `each`, `times`, `upto`, `downto`, `loop`) ; `sort` et `sort_by` sont
    stables en Python et pas en Ruby : l'ordre d'éléments égaux (`0` et `0.0`) et les deux valeurs nommées par
    l'erreur d'un tri de valeurs incomparables peuvent différer ; `Rational` et `Complex` lèvent une erreur au lieu
    d'être calculés (`2 ** -1`, `(-8) ** 0.5`, avertis) ; une chaîne modifiée sur place par `<<` est refusée,
    `[]=` sur une valeur inconnue est averti ; `RecursionError` et `MemoryError` de Python sont attrapées par
    `rescue => e`, alors que `SystemStackError` et `NoMemoryError` de Ruby ne le sont pas ; un intervalle de chaînes
    n'est pas parcouru ; le code produit est plus long que le source (fonctions `_rb_*`) et moins idiomatique, au
    profit de la fidélité.

24 sexies. **Perl → Python** : sous-ensemble sans hachages, références, objets, `local`, `wantarray`, fichiers ni
    entrée standard (voir §2) ; les avertissements de `use warnings` (« isn't numeric », « uninitialized ») ne sont
    pas écrits par la traduction ; une sub appelée de l'extérieur avec plus d'arguments qu'elle n'en lit lève une
    `TypeError` en Python (les appels internes au projet sont pris en compte : `*_pl_rest`) ; un flottant entier
    ≥ 1e15 déjà lu par un opérateur numérique s'affiche en entier chez Perl (cache IV de la variable), en notation
    `1e+15` dans la traduction ; le code de sortie d'un `die` non rattrapé est toujours 255 (Perl : `$!` s'il est
    non nul) ; le numéro de ligne d'un message de `die` est celui de l'instruction, pas toujours celui que Perl donne
    pour une expression sur plusieurs lignes (non observé dans le catalogue) ; `sort` sans bloc compare comme `cmp`
    mais l'ordre d'éléments égaux suit Python (stable) ; le code produit est plus long que le source (fonctions
    `_pl_*`).

24 septies. **Java → Kotlin** : sous-ensemble sans `null`, génériques (sauf `List<T>`), interfaces, héritage hors
    exceptions, surcharges, lambdas, `Map`/`Set`, `enum`, `record` (voir §2) ; une boucle `for (…; i <= MAX_VALUE; …)`
    qui ne finit jamais en Java devient un intervalle fini en Kotlin (`0..Int.MAX_VALUE`) ; un pas d'intervalle qui
    déborde est refusé à l'exécution par Kotlin ; Kotlin vérifie à l'entrée d'une fonction publique qu'aucun argument
    n'est `null` (Java non : différence seulement visible depuis du code Java extérieur qui passerait `null`) ; une
    expression `switch` dont un cas contient des instructions avant `yield` est refusée ; `getMessage()` d'une
    exception n'est que lu (pas redéfini) ; un tableau d'objets doit avoir un initialiseur ; `toUpperCase()` et
    `toLowerCase()` gardent la langue par défaut de la JVM, comme en Java ; les méthodes d'instance et privées ne sont
    vérifiées qu'à travers leurs appelants.

24 octies. **PHP → Python** : sous-ensemble sans classes à membres, références, `static`, `global`, espaces de noms,
    expressions régulières, JSON ni `mb_*` (voir §2) ; les avertissements et dépréciations de PHP (« Undefined
    variable », « Undefined array key », conversions implicites qui perdent de la précision) ne sont pas écrits par
    la traduction, qui donne la même valeur ; une exception non rattrapée n'affiche pas la pile d'appels (« Stack
    trace: … », sortie d'erreur non comparée) ; les fonctions intégrées restent coercitives même sous
    `strict_types` pour leurs propres paramètres (comme en PHP pour les appels internes, mais leurs `TypeError` ne
    sont pas toutes reproduites) ; un nombre de clés ou une profondeur de tableau très grands sont copiés en entier à
    chaque copie (PHP copie à l'écriture) ; le code produit est plus long que le source (fonctions `_php_*`).

24 nonies. **R → Python** : sous-ensemble sans matrices, `data.frame`, facteurs, classes, environnements, `<<-`,
    métaprogrammation ni expressions régulières complètes (voir §2) ; les arguments sont évalués à l'appel et non à la
    première lecture : un argument à effet que la fonction pourrait ne pas lire est refusé (`LAZY_ARGUMENT`), mais une
    **erreur levée par un opérateur** dans un argument jamais lu (`f(1 + "a")` quand `f` ne lit pas son argument) n'est
    pas détectée : R ne la lèverait pas, la traduction si ; `NA` combiné à `NaN` par `+` ou `*` peut donner l'autre
    des deux que R (non garanti par R lui-même) ; les chaînes sont triées par point de code, comme R sous
    `LC_COLLATE=C` (R sous une autre langue trie selon elle) ; les messages sont ceux de R en anglais ; une erreur non
    rattrapée écrit `Error: message` sans l'appel que R cite (`Error in f(x) :`), sortie d'erreur non comparée ; un
    avertissement est écrit sur la sortie d'erreur dès qu'il est levé, alors que R l'écrit après l'instruction de
    premier niveau qui l'a levé (sortie d'erreur non comparée) ; la profondeur de récursion est celle de Python (environ 1000 appels, R en accepte plus) ; un
    `switch` à plusieurs valeurs sans nom sur une chaîne donne le message des appels compilés par le JIT de R ; le
    code produit est plus long que le source (fonctions `_r_*`).

24 decies. **MATLAB → Python** : la référence est GNU Octave 9.4.0, pas MATLAB : là où les deux diffèrent
    (messages d'erreur, affichage, `"…"`), la traduction suit Octave ; le sous-ensemble refuse ce qui n'existe que dans
    Octave (`#`, `!=`, `++`, `endif`, `printf`…) pour rester du MATLAB. Pas de nombres complexes, d'entiers typés, de
    tableaux à 3 dimensions et plus, de `classdef`, de fonctions imbriquées ni de `global` (voir §2) ; un refus à
    l'exécution (`_MUnsupported`) arrête le programme avec le code 2 ; une erreur non rattrapée écrit `error: message`
    sans la pile d'Octave (sortie d'erreur non comparée) ; le texte d'aide qu'Octave ajoute à « Invalid call to f »
    n'est pas reproduit (règle `OCTAVE_USAGE_TEXT`) ; texte non ASCII refusé dans le code (Octave compte les octets) ;
    `format long` et les autres formats refusés ; arrêt au 254ᵉ appel imbriqué comme Octave
    (`max_recursion_depth exceeded`) ; le code produit est plus long que le source (fonctions `_m_*`).

24 undecies. **C# → Java** : la référence est .NET 10 (culture invariante) ; un programme qui dépend de la culture
    (comparaisons et tris de chaînes) est refusé ou averti. `Math.Sin`, `Exp`, `Log`… peuvent différer sur le dernier
    chiffre (averti, observé une fois dans la suite) ; une exception non rattrapée écrit la première ligne de .NET
    sans la pile (sortie d'erreur non comparée) et sort avec le code 134 ; une propriété devient un champ public (le
    code Java lit `p.x`, pas `p.getX()`) ; le Java produit importe la classe `dotnet.DotNet`, copiée dans le projet ;
    pas d'héritage hors exceptions, pas de `null`, de génériques, de LINQ, de lambdas ni de `Dictionary` (voir §2) ;
    une méthode d'instance n'est vérifiée qu'à travers ses appelants.

24 duodecies. **Python → Rust** : `int` → `i64` (débordement = arrêt du programme, averti) ; récursion trop profonde =
    arrêt par dépassement de pile au lieu de `RecursionError` (averti comme en C++) ; aucune instruction au chargement
    d'un module, variables de module littérales seulement ; valeur par défaut non littérale omise vers un autre module
    refusée ; `rustc` 1.77 au moins. Le harnais compile un pilote par plan : comme en C++, les appels de tous les
    modules d'un projet partagent une compilation.

24 terdecies. **Java → Python** : même sous-ensemble que vers Kotlin (le front est commun : `null`, génériques,
    interfaces, héritage hors exceptions, lambdas, `Map`/`Set`, `enum`, `record` restent refusés) ; `String.format` suit
    la locale C de la sandbox (la locale par défaut de la JVM sur un poste français écrirait `1,01`) ; profondeur de
    récursion : 100 000 appels en Python contre environ 98 000 pour la JVM de la sandbox, mais la pile de Java dépend de
    la taille des cadres, de `-Xss` et du compilateur JIT : une récursion entre quelques dizaines de milliers et
    100 000 appels peut échouer d'un seul côté (averti, `RECURSION_DEPTH`) ; un champ visible d'autres classes qui porte
    le nom d'une méthode est refusé (`NAME_CONFLICT`) ; `catch (Throwable e)` attrape aussi `RecursionError`, mais
    `e.getMessage()` n'existe pas sur elle ; une erreur Python inattendue (`TypeError`…) n'est pas une exception Java et
    n'est rattrapée par aucun `catch` (elle signalerait un défaut du générateur) ; `toUpperCase()`/`toLowerCase()` de
    Python suivent Unicode sans langue (Java : langue par défaut de la JVM, identique pour l'anglais et le français) ;
    imports circulaires acceptés seulement sans héritage d'une classe du cycle ; le code produit est plus long que le
    source (fonctions `_j_`) et plus lent (chaque opération entière est ramenée à sa taille).

24 quaterdecies. **C# → Python** : même sous-ensemble que vers Java (le front est commun), sauf la règle des
    espaces de noms, retirée dans un projet (un fichier traduit seul la garde) ; profondeur de récursion : 250 000
    appels en Python contre environ 260 000 appels d'une petite méthode pour .NET (moins avec de gros cadres) : une
    récursion très profonde peut échouer d'un seul côté (averti, `RECURSION_DEPTH`), et un débordement donne le code
    134 des deux côtés, mais .NET n'écrit `Stack overflow.` qu'avec la pile répétée (non comparée) ; catégories et
    casse des caractères : tables mesurées entre .NET 10 (Unicode 16) et Python 3.13 (Unicode 15.1), à refaire si
    l'un change ; comme en .NET, où un débordement de pile ne se rattrape pas, `catch (Exception e)` n'attrape pas
    `RecursionError` (`_n_run` et le harnais quittent avec 134) ; une erreur Python inattendue n'est attrapée par
    aucun `catch` ; `ToString` d'un objet sans `ToString` → nom qualifié, comme .NET ;
    le code produit est plus long que le source (fonctions `_j_` et `_n_`) et plus lent.

### 5.6 🖥️ Fonctionnalités et plateformes

25. **Fenêtre de bureau** : `apps/desktop` (Tauri 2) n'est qu'un squelette, ni construit ni testé ; il faut
    télécharger les crates Rust (à autoriser). L'application s'ouvre aujourd'hui dans le navigateur.
26. **Sandbox** : uniquement Linux x86-64 (Bubblewrap). Backend Podman sans privilège, puis macOS et Windows.
27. **Interface (suites de la Phase UI 1)** : les polices viennent de Google Fonts (`index.html`), un appel réseau
    externe pour une application locale : les servir depuis le paquet ou passer aux polices du système (à décider).
    La barre de progression d'une traduction de projet part d'un minimum de 3 % affiché (antérieur à la phase).
    `/projects` ne donne pas l'état de traduction d'un projet, l'historique ni durée ni nombre de diagnostics : les
    cartes et la frise ne les montrent donc pas (il faudrait un ajout d'API). À essayer sur de vrais appareils et
    avec un lecteur d'écran.

28. **Interface (suites de la Phase UI 2)** :
    - La référence FastAPI (`backend/`) n'a pas la route `/translation/mapping`.
    - Les correspondances s'arrêtent aux expressions et paramètres exactement retrouvés. Une construction écrite par morceaux non contigus, ou réécrite par une passe d'abaissement, n'est que partielle, ou sans correspondance.
    - Le panneau « Comprendre » n'appelle jamais l'IA ; l'assistance reste dans l'onglet « Assistance » d'un projet. Brancher une explication par IA, avec accord explicite, reste à faire.
    - Le laboratoire n'a que des exemples Python, JavaScript et C. Ses traductions entrent dans l'historique.
    - L'impact dans un projet ne suit que les imports.
    - À essayer avec un lecteur d'écran et sur de vrais appareils.

29. **Mises à jour** :
    - Publié sur swinux-Linux (0.23.0), mais à la main : pour que la synchronisation nocturne le reprenne et que swinux.ch le
      propose, il faudrait l'ajouter aux candidates de swinux.ch, donner au jeton `SOURCE_TOKEN` l'accès au dépôt
      `jeanpierrenouhailler-dot/codetranslator` et publier une version qui ne soit pas une préversion (ou adapter `sync.sh`).
    - La référence FastAPI (`backend/`) n'a pas les routes `/updates`.
    - Seule une notification dans Paramètres et dans le journal du serveur signale une nouvelle version : pas de notification du bureau.

30. **Site public (Cloudflare Pages)** : fait le 2026-12-30 (voir « Site public » au §2). Pas encore déployé : c'est
    à l'utilisateur de créer le projet Cloudflare (préréglage « None », `npm run build:site`, sortie `dist/site`). Pas de
    domaine personnalisé, pas d'image d'aperçu (`og:image`) pour les réseaux sociaux.

### 5.7 🧭 Ordre conseillé des prochaines étapes

0. ✅ **Diagnostics illisibles du graphe d'un projet** : corrigé le 2026-12-30, commité et poussé.
   Voir « Graphe d'un projet : diagnostics lisibles » au §2.
1. ✅ **Java → Kotlin** (0.14.0) fait, commité (`2b62871`) et poussé ; préversion 0.14.0 publiée et essayée.
2. ✅ **PHP → Python** (0.15.0) fait, commité (`cc81a41`, puis correctif des affectations enchaînées) et poussé.
3. ✅ **R → Python** (0.16.0) fait, validé localement, commité (`af9e4b1`) et poussé.
4. ✅ **MATLAB → Python** (0.17.0) fait, validé localement, commité (`20edb63`) et poussé.
5. ✅ **C# → Java** (0.18.0) fait, validé localement, commité (`b9a68c1`) et poussé.
6. ✅ **Python → Rust** (0.19.0) fait, validé localement, commité (`6d92844`) et poussé.
7. ✅ **Préversion 0.19.0 publiée** (seize sens, §5.1 point 1) et installée par l'utilisateur ; reste à essayer les
   cinq sens nouveaux sur le service installé.
8. ✅ **Java → Python** (0.20.0) fait, validé localement, commité (`c8b29e3`) et poussé.
9. ✅ **C# → Python** (0.21.0) fait, validé localement (VALIDÉ, 440 tests, 2095/2095 cas), commité (`70d0d6e`) et poussé ;
   **préversion 0.21.0 publiée** (dix-huit sens), à installer et essayer par l'utilisateur.
10. 🟣 **Kotlin → Java** proposé ensuite (aucune installation : `kotlinc` et `javac` présents ; premier analyseur
   Kotlin, sous-ensemble symétrique de celui de Java → Kotlin) ; puis les autres couples entre langages présents
   (§5.4, point 17 bis), et ceux qui demandent une installation (point 18), un à la fois, avec accord avant chaque
   téléchargement.
11. 📚 **Documentation d'architecture** à rattraper (points 13 à 15), idéalement avant une release.
12. 🔧 **Extensions des sous-ensembles** (points 16 à 17 decies et 19) quand un projet réel en a besoin.

---

## 6. 🔖 Repères

- 🧪 Développement : `npm run dev` (port 3000, configuration `codetranslator-dev` de `.claude/launch.json`).
  Paquet installé : `codetranslator` (port 3210).
- 📦 Paquet : `npm run build:deb` → `release/` (ignoré par git) ; le build déballe, lance et teste le paquet.
  Publication : tag `vX.Y.Z` poussé, `gh release create vX.Y.Z --prerelease` avec le `.deb` et un `SHA256SUMS`
  du seul paquet publié ; corps de la release : installation, outils par sens, nouveautés, vérifications, limites.
- ✅ Validation : `npm run validate` (environ 6 min 40, 472 tests dont 32 de l'interface ; la conformité, dont Java → Kotlin et C#, en prend l'essentiel).
  Conformité seule : `python3 -m engine.conformance.suite` (`--write` pour enregistrer, environ 6 min).
- 🗂️ Catalogues : `engine/conformance/catalog/` ; résultats : `engine/conformance/results/conformance.json` ;
  harnais : `engine/conformance/harness/` (Python, Node, `Harness.java`, `harness.hpp` + `cxx.py`, `native.py` pour C, C++ (vers Rust) et Rust (pilotes `rust_driver` de `native_driver.py` depuis C et C++, `pyrt_driver.py` depuis Python), `harness.rb` pour Ruby, `harness.pl` pour Perl, `harness.php` pour PHP, `harness.R` pour R, `harness.m` pour MATLAB (Octave), `harness.cs` + `csharp.py` pour C# ; `Harness.java` sert aussi à Kotlin et au Java produit depuis C# ; `harness.py` a un mode Java, plan `raw_names`, pour le Python produit depuis Java, et un mode C#, plan `csharp`, pour celui produit depuis C#).
- 📚 Audits : `docs/audit/phase-4.1-*.md`. Feuille de route : `docs/roadmap.md`. Historique : `CHANGELOG.md`.

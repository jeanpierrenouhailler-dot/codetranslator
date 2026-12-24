# 📌 Contexte du projet et reste à faire

Point d'étape au **2026-12-24**, pour reprendre le travail sans rien perdre. À tenir à jour en fin de session.

---

## 1. 🧭 Où en est le projet

| Élément | État |
| --- | --- |
| **Version des sources** | **0.15.0**, non publiée : PHP → Python commité en `cc81a41` ; correction des affectations enchaînées (`$a = $b = [...]`) et documentation dans le commit suivant. Dernière préversion : 0.14.0 (`v0.14.0`). `.claude/` n'est jamais commité. |
| **Dernière préversion publiée** | **0.14.0**, le 2026-12-24 (`v0.14.0` sur GitHub), avec `codetranslator_0.14.0_amd64.deb` et `SHA256SUMS` : les onze sens, chacun vérifié depuis le paquet déballé (traduit, compilé, exécuté en sandbox). Précédente : 0.5.1 (2026-12-21, Python ↔ TypeScript seulement). |
| **Dépôt** | Privé : `jeanpierrenouhailler-dot/codetranslator`, branche unique `main` (on travaille directement dessus). |
| **Phases** | 0 à 4 terminées ; 4.1 terminée, **validée sous réserve** (points ouverts en §5.2) ; **Phase 5 en cours**. |
| **Moteur** | `0.15.0-phase5`, IR v0.3.0 (expressions `conditional` ajoutées en 0.10.0). Moteur Python, bibliothèque standard seule. |
| **Sens disponibles** | 12, tous `experimental` : Python → TypeScript, TypeScript → Python, Python → JavaScript, Python → Java, Python → C++, JavaScript → TypeScript, C → Rust, C++ → Rust, Ruby → Python, Perl → Python, Java → Kotlin, PHP → Python. |
| **Conformité** | 1365/1365 cas conformes à l'attendu, 194,9 s, enregistrés le 2026-12-24 (`engine/conformance/results/conformance.json`). |
| **Dernière validation** | `npm run validate` : **VALIDÉ**, 323 tests en 210 s (2026-12-24), aucun ignoré, ruff et mypy sans signalement (Debian 13, Python 3.13.5, Node 22.24.0, OpenJDK 21.0.13, gcc et g++ 14.2, rustc 1.100.1, ruby 3.3.14, perl 5.40.1, kotlinc 2.5.0, PHP 8.4.29, Bubblewrap 0.12.0). Un premier passage de la 0.15.0 avait échoué une fois : un projet de 12 cas Python → C++ « non comparé » sous la charge de la validation, non reproduit ensuite (seul, sous la même charge, puis dans la validation) ; la suite enregistre désormais la raison d'un cas non comparé (`not_compared`). |
| **Paquet installé sur la machine** | `codetranslator` 0.14.0 (installé le 2026-12-24 par `sudo apt install`, mise à jour depuis 0.5.1 ; service sur le port 3210). |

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
| C++ → Rust | 99 | 63 | 1 | 35 | 547 | `cpp_to_rust.txt` (un projet par cas) |
| Ruby → Python | 113 | 72 | 3 | 38 | 952 | `ruby_to_python.txt` (comparaison stricte : 947 identiques, 5 différents dans les cas avertis) |
| Perl → Python | 118 | 79 | 0 | 39 | 1087 | `perl_to_python.txt` (comparaison stricte + `PERL_NUMBER`, `DIE_EXIT_STATUS` : 1087 identiques) |
| Java → Kotlin | 117 | 76 | 0 | 41 | 722 | `java_to_kotlin.txt` (comparaison stricte : 722 identiques) |
| PHP → Python | 131 | 94 | 0 | 37 | 935 | `php_to_python.txt` (comparaison stricte, paires clé-valeur ordonnées : 935 identiques) |

Un catalogue de couche (`python_to_java.txt`, `python_to_cpp.txt`) garde le **même code** que le catalogue Python et ne
change que l'attente d'un cas (en-tête seul) ou ajoute des cas propres à la cible.

### Connecteurs enregistrés

`python` 0.3.0 · `typescript` 0.3.0 · `javascript` 0.2.0 (source vers TypeScript, cible depuis Python) · `java` 0.1.0 (cible depuis Python, source vers Kotlin) · `cpp` 0.1.0 (cible depuis Python, source vers Rust : analyseur `codetranslator-cpp-subset` 0.1.0) · `c` 0.1.0 (source vers Rust) · `rust` 0.1.0 (cible depuis C et C++) · `ruby` 0.1.0 (source vers Python) · `perl` 0.1.0 (source vers Python) · `kotlin` 0.1.0 (cible depuis Java) · `php` 0.1.0 (source vers Python) · `demo-exp` 0.1.0-exp.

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
| 0.15.0 | PHP → Python | `cc81a41` (+ correctif et doc) | 131 | `test_phase5_php_to_python.py` |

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

---

## 3. 🧰 Méthode pour ajouter un couple (suivie pour JavaScript, Java, C++, JavaScript → TypeScript, C → Rust, C++ → Rust, Ruby → Python, Perl → Python, Java → Kotlin et PHP → Python)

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

### 3 bis. 🆕 En plus, pour un nouveau langage **source** (appris avec JavaScript, C, C++, Ruby, Perl, Java et PHP)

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

1. **Préversion 0.14.0 : publiée** le 2026-12-24 (`v0.14.0`). `npm run build:deb` vérifie maintenant les onze sens
   depuis le paquet déballé (un fichier par sens traduit, compilé et exécuté des deux côtés en sandbox : tous
   `no_difference` sur cette machine) ; installation simulée par `apt-get -s` (mise à jour de 0.5.1 acceptée).
   Corrigé à cette occasion : le lanceur imposait un `PATH` système, le service installé ne trouvait pas le `rustc`
   de rustup ; `~/.cargo/bin` et `~/.local/bin` sont ajoutés après les dossiers du système.
   - **Installé et essayé** le 2026-12-24 : mise à jour 0.5.1 → 0.14.0 par `sudo apt install` (avis sans
     conséquence d'apt : le `.deb` du dossier personnel est lu en root, `_apt` n'y ayant pas accès) ; le service
     systemd reçoit `PATH=/usr/local/bin:/usr/bin:/bin:~/.cargo/bin:~/.local/bin` ; les onze sens passent sur le
     service installé (`no_difference`, outils trouvés : tsc, javac, g++, gcc, rustc, ruby, perl, kotlinc).
   - Petit reste : `/api/v1/health` répond encore `"phase": "4"` (texte figé dans `server.ts`).
1 bis. **Préversion 0.15.0 (PHP → Python) : à faire.** `scripts/build_deb.py` contient déjà l'exemple PHP (douze
   sens vérifiés par `npm run build:deb`), `Suggests: … php-cli` et la description à douze sens. Étapes : `npm run
   build:deb`, vérifier les douze sens depuis le paquet déballé, tag `v0.15.0`, release GitHub avec le `.deb` et
   `SHA256SUMS`, puis `sudo apt install ./release/codetranslator_0.15.0_amd64.deb` par l'utilisateur (après
   `codetranslator stop`) et essai du sens PHP → Python sur le service installé (le `php` du système doit être trouvé
   par le service : `/usr/bin/php`). Mettre à jour le README (section Installation, « dernière : 0.14.0 »).
   - Les sens C → Rust et C++ → Rust demandent les bibliothèques des sanitizers de gcc (`libasan`, `libubsan`) : à
     vérifier sur une machine sans outils de développement. `kotlinc` n'est pas un paquet Debian : documenté dans le
     README (cherché dans `~/.local/opt/kotlinc`, `~/.local/bin`, `/opt/kotlinc`…), pas embarqué.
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
    sens JavaScript, Java, C++, C → Rust, C++ → Rust, Ruby → Python, Perl → Python, Java → Kotlin et PHP → Python
    (non vérifié).
10. **`mypy` non strict** : le corps des fonctions sans annotation n'est pas vérifié.
11. **Divers** : la traduction d'un projet refait l'analyse de l'import ; le message d'une division décimale par zéro
    diffère entre langages (avertissement) ; `bun.lock` est obsolète (`package-lock.json` fait référence) ; le
    workflow GitHub n'a jamais tourné. Un échec isolé de la suite sous la charge de `npm run validate` (Python →
    C++, « non comparé ») n'a pas été expliqué : si la raison enregistrée (`not_compared`) le montre de nouveau,
    regarder les durées et la mémoire des unités C++ pendant les compilations `kotlinc` simultanées.
12. **Durée de la suite** : 194,9 s pour 1365 cas (les 131 cas PHP → Python coûtent environ 5 s seuls) ; 211,2 s pour 1234 cas avant, dont environ 140 s pour les 117 cas Java → Kotlin (chaque cas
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
    Aucun document de `docs/` ne mentionne encore Rust, Ruby, Perl, Kotlin ni PHP.
15. `docs/audit/phase-4.1-conformance.md` décrit la suite à 245 cas (état de l'audit, à garder) : ajouter une page
    ou une section pour la suite actuelle (douze sens, 1365 cas, catalogues de couche).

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
17 quinquies. **R → Python : prochain couple proposé** (après accord pour installer `r-base-core`, qui fournit
    `Rscript` ; l'utilisateur lance `sudo apt install r-base-core`). Même méthode que Ruby, Perl et PHP (§3 et §3 bis) :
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
17 bis. **Ensuite, possibles sur cette machine** :
    - Étendre C++ → Rust : `std::string` → `String`, `std::map` → `BTreeMap`, plusieurs constructeurs, `enum class`
      → `enum`, références locales, exceptions → `Result`. Valeurs de test pour les structures et les vecteurs de
      structures (aujourd'hui `rust_driver` les déclare « sans valeur de test » : une fonction comme `perimeter` de
      l'essai n'est vérifiée qu'à travers ses appelants). Écrire un caractère avec une largeur (`%3c`, `setw`) en
      octet brut. Simplifier `let this: T = T { … }; this` en expression directe quand le constructeur n'a pas de
      corps.
    - Étendre C → Rust : `struct` → `struct`, `enum` → constantes ou `enum`, pointeurs en paramètre de sortie →
      `&mut`, chaînes `const char *` → `&str`.
    - Autres langages présents (vérifié le 2026-12-24 par `command -v`) : aucun en dehors de ceux déjà traduits (Perl 5
      est fait) ; ni Lua, Go, R, Octave ni .NET (Kotlin installé le 2026-12-24 pour Java → Kotlin, `php-cli` le
      même jour pour PHP → Python). Les prochains couples demandent donc une installation.
18. **Demandent une installation (avec accord)** : R → Python (`Rscript`, paquet `r-base-core`), MATLAB → Python
    (Octave), C# → Java (.NET). Windows 11 et macOS sont disponibles si un couple l'exige.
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

### 5.6 🖥️ Fonctionnalités et plateformes

25. **Fenêtre de bureau** : `apps/desktop` (Tauri 2) n'est qu'un squelette, ni construit ni testé ; il faut
    télécharger les crates Rust (à autoriser). L'application s'ouvre aujourd'hui dans le navigateur.
26. **Sandbox** : uniquement Linux x86-64 (Bubblewrap). Backend Podman sans privilège, puis macOS et Windows.

### 5.7 🧭 Ordre conseillé des prochaines étapes

1. ✅ **Java → Kotlin** (0.14.0) fait, commité (`2b62871`) et poussé ; préversion 0.14.0 publiée et essayée.
2. ✅ **PHP → Python** (0.15.0) fait, commité (`cc81a41`, puis correctif des affectations enchaînées) et poussé.
3. 📦 **Préversion 0.15.0** (point 1 bis) si l'utilisateur veut essayer PHP → Python depuis le paquet installé.
4. 📥 **R → Python** (point 17 quinquies), après accord pour installer `r-base-core` ; puis MATLAB → Python
   (Octave) et C# → Java (.NET), un à la fois, en demandant l'accord avant chaque téléchargement.
5. 📚 **Documentation d'architecture** à rattraper (points 13 à 15), idéalement avant une release.
6. 🔧 **Extensions des sous-ensembles** (points 16 à 17 quater et 19) quand un projet réel en a besoin.

---

## 6. 🔖 Repères

- 🧪 Développement : `npm run dev` (port 3000, configuration `codetranslator-dev` de `.claude/launch.json`).
  Paquet installé : `codetranslator` (port 3210).
- 📦 Paquet : `npm run build:deb` → `release/` (ignoré par git) ; le build déballe, lance et teste le paquet.
- ✅ Validation : `npm run validate` (environ 4 min, 323 tests ; la conformité, dont Java → Kotlin, en prend l'essentiel).
  Conformité seule : `python3 -m engine.conformance.suite` (`--write` pour enregistrer, environ 3 min 30).
- 🗂️ Catalogues : `engine/conformance/catalog/` ; résultats : `engine/conformance/results/conformance.json` ;
  harnais : `engine/conformance/harness/` (Python, Node, `Harness.java`, `harness.hpp` + `cxx.py`, `native.py` pour C, C++ (vers Rust) et Rust, `harness.rb` pour Ruby, `harness.pl` pour Perl, `harness.php` pour PHP ; `Harness.java` sert aussi à Kotlin).
- 📚 Audits : `docs/audit/phase-4.1-*.md`. Feuille de route : `docs/roadmap.md`. Historique : `CHANGELOG.md`.

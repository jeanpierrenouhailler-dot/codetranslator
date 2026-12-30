<div align="center">

<img src="src/assets/logo.svg" alt="Logo de CodeTranslator : deux chevrons de code encadrant deux flèches d'échange" width="120" height="120">

# CodeTranslator

**Le code change de langage. Pas d'idée.**<br>
Traduisez votre code, explorez ses transformations et comprenez ce qui se passe réellement derrière chaque ligne.

![Version](https://img.shields.io/badge/version-0.24.1-blue)
![Préversion publiée](https://img.shields.io/badge/pr%C3%A9version-0.24.1-orange)
![Paquet](https://img.shields.io/badge/paquet-.deb%20amd64-A81D33?logo=debian&logoColor=white)
![Conformité](https://img.shields.io/badge/conformit%C3%A9-2095%2F2095%20cas-brightgreen)
![Sens](https://img.shields.io/badge/sens%20de%20traduction-18-blueviolet)
![Validation locale](https://img.shields.io/badge/npm%20run%20validate-VALID%C3%89-success)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-%E2%89%A5%2022.18-339933?logo=nodedotjs&logoColor=white)
![Plateforme](https://img.shields.io/badge/sandbox-Linux%20x86--64-FCC624?logo=linux&logoColor=black)
![Licence](https://img.shields.io/badge/licence-MIT-green)

[📸 Aperçu](#-aperçu) · [📦 Installer le paquet .deb](#-installation-sous-debian-paquet-deb) · [🌀 Installer avec curl](#-installation-depuis-les-sources-curl) · [🔀 Sens de traduction](#-sens-de-traduction) · [🗺️ Feuille de route](#️-feuille-de-route)

</div>

Plateforme open source **local-first** qui traduit du code d'un langage de programmation vers un autre, avec un moteur
déterministe, sans IA obligatoire et sans service distant.

> [!IMPORTANT]
> **Phase 5 en cours.** CodeTranslator traduit un **sous-ensemble** de chaque langage, défini et vérifié par une
> [suite de conformité](docs/audit/phase-4.1-conformance.md) de **2095 cas** exécutés en sandbox, dans **dix-huit sens**. Aucun langage n'est
> pris en charge dans son ensemble. Ce que le moteur ne sait pas traduire fidèlement est **bloqué et expliqué**,
> jamais deviné.
>
> **Un projet exporté n'est pas prouvé équivalent : testez-le.** La comparaison en sandbox décrit ce qui a été observé
> sur les cas exécutés ; elle ne démontre pas l'équivalence.

📍 **Version 0.24.1**, **publiée en préversion** le 2026-12-30 avec un paquet Debian
(`codetranslator_0.24.1_amd64.deb`) : le **logo** de l'application et un correctif d'affichage (diagnostics lisibles
dans le graphe d'un projet), sur les **dix-huit sens**, le nouvel accueil et l'installation `curl … | sh` de 0.24.0.
Préversions précédentes : 0.24.0 (2026-12-29), 0.23.0 (2026-12-28), 0.22.0 et 0.21.0 (2026-12-27), 0.19.0 (2026-12-26), 0.14.0 (2026-12-24), 0.5.1 (2026-12-21).
Ce qu'il reste à faire est détaillé dans [CONTEXT.md](CONTEXT.md) ; l'historique dans [CHANGELOG.md](CHANGELOG.md).

### 🚀 En bref

| | |
| --- | --- |
| 🔀 **Sens de traduction** | 18, tous expérimentaux : Python ↔ TypeScript, Python → JavaScript, Java, C++, Rust ; JavaScript → TypeScript ; C → Rust ; C++ → Rust ; Ruby → Python ; Perl → Python ; Java → Kotlin, Python ; PHP → Python ; R → Python ; MATLAB → Python ; C# → Java, Python |
| 🧪 **Conformité** | 2095/2095 cas conformes à l'attendu, exécutés en sandbox (360 s à la dernière exécution, dont l'essentiel pour `kotlinc` et `csc`) |
| ✅ **Dernière validation locale** | `npm run validate` : VALIDÉ, 440 tests, aucun ignoré (397 s) |
| 🧠 **IA** | Facultative, désactivée par défaut, locale ; jamais à la place de l'analyseur, de l'IR, des générateurs ni des tests |
| 🛡️ **Exécution** | Uniquement dans la sandbox Bubblewrap (Linux x86-64), sans réseau ni accès à vos fichiers |

---

## 📸 Aperçu

Captures prises le 2026-12-29 dans l'application réelle, juste après 0.24.0 (logo compris) : moteur `0.24.0-phase5`, sandbox active, IA désactivée,
écran de 1440 × 900. Le code et les rapports affichés sont ceux que le moteur a produits, sans retouche.

### 🏠 Accueil, en mode clair ou sombre

L'accueil présente le projet sur une vraie traduction du moteur, commentée ligne à ligne. Cette image suit le thème
clair ou sombre de votre GitHub.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/accueil-sombre.webp">
  <img src="docs/assets/screenshots/accueil-clair.webp" alt="Accueil de CodeTranslator dans le thème de GitHub : titre, appels à l'action et exemple de traduction Python vers TypeScript" width="100%">
</picture>

### 📝 Traduire un fichier

Python → Rust, sur l'exemple fourni : les cinq étapes (analyse, IR, génération, validation par `rustc`, résultat), puis
la source et la cible côte à côte. Une construction que le moteur ne sait pas traduire fidèlement serait **bloquée et
expliquée**, jamais devinée.

<img src="docs/assets/screenshots/traduction.webp" alt="Espace de traduction : les cinq étapes réussies, le code Python à gauche, le code Rust produit et accepté par rustc à droite" width="100%">

### 🔎 Comprendre la transformation, ligne par ligne

Une instruction choisie dans la source s'allume dans la cible. Le panneau dit ce que fait le code, ce que le moteur a
réellement écrit et pourquoi, chaque phrase avec sa provenance : **donnée du moteur** ou **explication pédagogique**.

<img src="docs/assets/screenshots/ligne-par-ligne.webp" alt="Comparaison ligne par ligne : raise ValueError en Python et pyrt::raise en Rust surlignés, avec le panneau Gestion d'exception, correspondance exacte" width="100%">

### 🛡️ Comparer les comportements en sandbox

Avec votre accord, la source et la cible s'exécutent dans Bubblewrap, sans réseau ni accès à vos fichiers, avec les
mêmes appels. Ici, 15 cas identiques ; le rapport rappelle qu'il **ne prouve pas l'équivalence** sur toutes les entrées.

<img src="docs/assets/screenshots/validation-sandbox.webp" alt="Rapport de la sandbox : aucune différence observée sur 15 cas comparés, contrôles de syntaxe et de compilation réussis pour la source et la cible" width="100%">

### 🗺️ Tableau de bord

Tout vient de l'API locale : la matrice du moteur, la suite de conformité et la base SQLite. Le graphe montre les
dix-huit sens entre quatorze langages ; ici, Python est sélectionné.

<img src="docs/assets/screenshots/tableau-de-bord.webp" alt="Tableau de bord : moteur prêt, 18 sens de traduction, 2095 cas de conformité sur 2095, 15 connecteurs, et le graphe des langages centré sur Python" width="100%">

### 🕸️ Explorer un projet

Un projet importé (ici la démonstration « Application métier ») montre son graphe de dépendances avant toute
traduction.

<img src="docs/assets/screenshots/projet-dependances.webp" alt="Graphe des dépendances d'un projet Python de démonstration : app/__main__.py importe app/orders.py, qui importe app/invoices.py puis le catalogue" width="100%">

### 📱 Sur téléphone

<p align="center">
  <img src="docs/assets/screenshots/mobile.webp" alt="Accueil sur un téléphone de 390 pixels de large, en mode clair et en mode sombre" width="520">
</p>

---

## 📑 Sommaire

- [📸 Aperçu](#-aperçu)
- [✨ Fonctionnalités](#-fonctionnalités)
- [⚙️ Comment ça marche](#️-comment-ça-marche)
- [🔀 Sens de traduction](#-sens-de-traduction)
- [🔍 Exemple : C++ → Rust](#-exemple--c--rust)
- [🦀 Exemple : Python → Rust](#-exemple--python--rust)
- [🐘 Exemple : PHP → Python](#-exemple--php--python)
- [📈 Exemple : R → Python](#-exemple--r--python)
- [🧮 Exemple : MATLAB → Python](#-exemple--matlab--python)
- [🟪 Exemple : C# → Java](#-exemple--c--java)
- [☕ Exemple : Java → Python](#-exemple--java--python)
- [🟪 Exemple : C# → Python](#-exemple--c--python)
- [🧩 Ce qui est traduit, ce qui est bloqué](#-ce-qui-est-traduit-ce-qui-est-bloqué)
- [🛡️ Sandbox et validation](#️-sandbox-et-validation)
- [🤖 Assistance IA facultative](#-assistance-ia-facultative)
- [📦 Installation sous Debian](#-installation-sous-debian-paquet-deb)
- [🌀 Installation depuis les sources (curl)](#-installation-depuis-les-sources-curl)
- [🌐 Site public (Cloudflare Pages)](#-site-public-cloudflare-pages)
- [🧑‍💻 Développement](#-développement)
- [🗂️ Architecture du monorepo](#️-architecture-du-monorepo)
- [🔐 Accès au serveur](#-accès-au-serveur)
- [📚 Documentation](#-documentation)
- [🗺️ Feuille de route](#️-feuille-de-route)
- [📄 Licence](#-licence)

---

## ✨ Fonctionnalités

| | Fonctionnalité | Détail |
| --- | --- | --- |
| 📝 | **Traduction d'un fichier** | Éditeurs Monaco source et cible, diagnostics, inspecteur de l'IR, vérification du code produit par le vrai compilateur. |
| 📁 | **Migration d'un projet** | Import d'un dossier, d'une archive ZIP, d'un dépôt Git local ou d'un dépôt GitHub public ; graphe de dépendances, traduction annulable et reprenable, comparaison, export dans un nouveau dossier ou en ZIP. Voir [la migration de projets](docs/architecture/projects.md). |
| 🧪 | **Validation en sandbox** | La source et la cible sont exécutées avec les mêmes entrées (fonctions, tests, programmes) ; les différences sont signalées. |
| 📊 | **État du moteur** | Matrice des constructions fondée uniquement sur les résultats enregistrés de la suite de conformité. |
| 🤖 | **Assistance IA** | Facultative, désactivée par défaut, locale (Ollama) ; chaque proposition est vérifiée puis acceptée ou refusée par vous. |
| 💾 | **Local-first** | Projets, réglages et historiques dans SQLite, sur votre machine. |
| 🔔 | **Mises à jour** | Paramètres › Version : version installée et sa date de sortie, dernière vérification, bouton « Vérifier les mises à jour » ; vérification automatique une fois par jour, **désactivée par défaut**. Une seule requête aux publications publiques de [swinux-Linux](https://github.com/nouhailler/swinux-Linux/releases), sans aucune donnée ; rien n'est téléchargé ni installé. |
| 🎓 | **Atelier visuel** | Accueil qui présente le produit (une vraie traduction du moteur commentée ligne à ligne, le fonctionnement en cinq étapes, les sens lus dans le moteur, une FAQ), espace de traduction en cinq étapes (analyse, IR, génération, vérification, résultat), explications tirées des seuls diagnostics du moteur, parcours « Découvrir » sans points ni classement. |
| 🔎 | **Comprendre la transformation** | Comparaison ligne par ligne synchronisée, fondée sur les correspondances que le moteur observe pendant la génération (exactes, partielles, multiples ou absentes, jamais déduites d'un numéro de ligne) ; explorateur de l'IR réelle en trois niveaux ; panneau « Comprendre cette partie » où chaque phrase dit sa provenance. Contrat `translation-mapping` 1.0.0, `POST /api/v1/translation/mapping`. |
| 🧫 | **Laboratoire** | Quatorze petites démonstrations à modifier et traduire avec le vrai moteur (deux refus voulus) ; résultats attendus revérifiés par les tests ; comparaison des comportements par la sandbox seulement. |
| 🕸️ | **Exploration d'un projet** | Dans le graphe, un fichier montre son rôle, ses imports, ceux qui l'importent, ce qui en dépend directement, indirectement ou de façon inconnue, ses symboles et ses diagnostics. |
| 🗺️ | **Tableau de bord** | Graphe des langages et grille de compatibilité construits à partir de la matrice du moteur (cas identiques, avertis, bloqués par sens), activité tirée de l'historique, chaque graphique avec son tableau équivalent. |
| 🌗 | **Interface** | React 19, Tailwind v4, Monaco ; modes clair et sombre ; une couleur par langage ; animations réduites si le système le demande ; graphiques en SVG, sans bibliothèque. |

## ⚙️ Comment ça marche

```mermaid
flowchart LR
    S["📄 Code source"] --> A["🔎 Analyseur<br/>écrit pour chaque langage"]
    A --> IR["📐 IR v0.3.0<br/>typée et versionnée"]
    IR --> R["⚖️ Règles d'équivalence<br/>bloquer plutôt que deviner"]
    R --> G["🏗️ Générateur déterministe"]
    G --> C["🧰 Vrai compilateur<br/>tsc · javac · g++ · rustc · kotlinc · csc · compile de Python"]
    C --> X["🛡️ Sandbox<br/>source et cible exécutées<br/>avec les mêmes entrées"]
    X --> V["📊 Rapport<br/>identique · normalisé · différent"]
```

1. 🔎 **Analyse** : chaque langage source a son analyseur (module `ast` pour Python, analyseurs écrits à la main pour
   TypeScript, JavaScript, C, C++, Ruby, Perl, Java, PHP, R, MATLAB et C#). Une construction hors du sous-ensemble est **bloquée**
   avec un diagnostic.
2. 📐 **IR** : une représentation intermédiaire unique, où les règles implicites du langage source deviennent
   explicites (conversions du C et de Java, références du C++, véracité de Python, copies des tableaux de PHP, recyclage des vecteurs de R, tableaux en ordre de colonnes de MATLAB, divisions et affichage des nombres de .NET…).
3. 🏗️ **Génération** : un générateur déterministe par langage cible ; le même code donne toujours la même sortie.
4. 🧰 **Compilation** : le code produit est vérifié par le compilateur du langage cible, dans la sandbox (pour un
   module Python : `ast.parse` et `compile`, qui ne vérifient pas les types).
5. 🛡️ **Comparaison** : source et cible sont exécutées avec les mêmes appels, tests et programmes ; les écarts sont
   signalés. Un rapport n'est **jamais** une preuve d'équivalence.

### 🧭 Matrice des langages

| Source ↓ · Cible → | 🐍 Python | 🟦 TypeScript | 🟨 JavaScript | ☕ Java | ⚙️ C++ | 🦀 Rust | 🟣 Kotlin |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 🐍 **Python** | — | ✅ | ✅ | ✅ | ✅ | ✅ | ⛔ |
| 🟦 **TypeScript** | ✅ | — | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ |
| 🟨 **JavaScript** | ⛔ | ✅ | — | ⛔ | ⛔ | ⛔ | ⛔ |
| 🔧 **C** | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ | ✅ | ⛔ |
| ⚙️ **C++** | ⛔ | ⛔ | ⛔ | ⛔ | — | ✅ | ⛔ |
| 💎 **Ruby** | ✅ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ |
| 🐪 **Perl** | ✅ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ |
| ☕ **Java** | ✅ | ⛔ | ⛔ | — | ⛔ | ⛔ | ✅ |
| 🐘 **PHP** | ✅ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ |
| 📈 **R** | ✅ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ |
| 🧮 **MATLAB** | ✅ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ | ⛔ |
| 🟪 **C#** | ✅ | ⛔ | ⛔ | ✅ | ⛔ | ⛔ | ⛔ |

✅ disponible (expérimental, sous-ensemble) · ⛔ pas encore. Rust et Kotlin ne sont pas encore des langages source.

## 🔀 Sens de traduction

Dix-huit sens, tous **expérimentaux**. Les chiffres viennent de la dernière exécution enregistrée de la suite
(`engine/conformance/results/conformance.json`) : `same` = comportement identique attendu, `warned` = traduit avec un
avertissement, `blocked` = refus attendu avec un diagnostic précis.

| Sens | Code produit | Vérifié par | Cas | same / warned / blocked |
| --- | --- | --- | ---: | --- |
| 🐍 Python → 🟦 TypeScript | Modules ES, types tirés de Python | `tsc --noEmit --strict` | 130 | 41 / 19 / 70 |
| 🟦 TypeScript → 🐍 Python | Modules Python annotés | `ast.parse`, `compile` | 115 | 32 / 20 / 63 |
| 🐍 Python → 🟨 JavaScript | Modules ES2022, types en commentaires JSDoc | `tsc --checkJs --strict` | 130 | 41 / 19 / 70 |
| 🐍 Python → ☕ Java | Java 21, une classe de méthodes statiques par module | `javac` | 135 | 63 / 5 / 67 |
| 🐍 Python → ⚙️ C++ | C++20, un en-tête par module dans son espace de noms | `g++ -std=c++20` | 142 | 75 / 4 / 63 |
| 🐍 Python → 🦀 Rust | Rust 2021, une bibliothèque Cargo (un module par fichier Python, `src/pyrt.rs`) et ses programmes | `rustc` | 164 | 93 / 5 / 66 |
| 🟨 JavaScript → 🟦 TypeScript | Le même code, avec des types déduits | `tsc --noEmit --strict` | 68 | 41 / 0 / 27 |
| 🔧 C → 🦀 Rust | Rust 2021, une bibliothèque Cargo (un module par fichier C) et ses programmes | `rustc` | 67 | 42 / 1 / 24 |
| ⚙️ C++ → 🦀 Rust | Rust 2021 : emprunts, `Vec`, `struct` + `impl`, un module par fichier C++ | `rustc` | 99 | 63 / 1 / 35 |
| 💎 Ruby → 🐍 Python | Modules Python qui gardent la sémantique de Ruby (fonctions `_rb_*`) | `ast.parse`, `compile` | 113 | 72 / 3 / 38 |
| 🐪 Perl → 🐍 Python | Modules Python qui gardent la sémantique de Perl 5 (fonctions `_pl_*`) | `ast.parse`, `compile` | 118 | 79 / 0 / 39 |
| ☕ Java → 🟣 Kotlin | Kotlin pour la JVM 21 : `object`, `class` + `companion object`, conversions explicites | `kotlinc` | 117 | 76 / 0 / 41 |
| ☕ Java → 🐍 Python | Classes Python qui gardent la sémantique de Java 21 (fonctions `_j_*`) | `javac` (source), `ast.parse`, `compile` | 131 | 89 / 0 / 42 |
| 🐘 PHP → 🐍 Python | Modules Python qui gardent la sémantique de PHP 8.4 (fonctions `_php_*`) | `ast.parse`, `compile` | 131 | 94 / 0 / 37 |
| 📈 R → 🐍 Python | Modules Python qui gardent la sémantique de R 4.5 (fonctions `_r_*`) | `ast.parse`, `compile` | 135 | 105 / 0 / 30 |
| 🧮 MATLAB → 🐍 Python | Modules Python qui gardent la sémantique de MATLAB, comme GNU Octave 9 (fonctions `_m_*`) | `ast.parse`, `compile` | 110 | 91 / 0 / 19 |
| 🟪 C# → ☕ Java | Java 21, un paquet par espace de noms, règles de .NET 10 gardées par la classe `dotnet.DotNet` | `csc` (source), `javac` | 90 | 59 / 2 / 29 |
| 🟪 C# → 🐍 Python | Classes Python qui gardent les noms de C# et la sémantique de .NET 10 (fonctions `_j_*` et `_n_*`) | `csc` (source), `ast.parse`, `compile` | 100 | 69 / 2 / 29 |

- **Java et C++** : les types viennent des annotations Python, obligatoires sur les paramètres. Des fonctions
  utilitaires générées (`__py*` en Java, bibliothèque `pyrt` en C++) reproduisent les règles de Python : division,
  modulo, index négatifs, véracité, égalité, affichage des nombres, `int()`, `float()`, `round()` au pair, messages
  des exceptions. C'est pourquoi ces deux sens ont moins d'avertissements que TypeScript.
- **Python → C++** : l'ordre d'évaluation de Python est respecté là où il se verrait ; `finally` est reproduit ; une
  exception Python garde son nom et sa hiérarchie (`except ArithmeticError` intercepte `ZeroDivisionError`).
- **Python → Rust** : les mêmes règles qu'en C++, reproduites par le module Rust `pyrt` (mêmes messages de CPython
  3.13). Une exception est une valeur : chaque fonction rend un `pyrt::Result`, propagé par `?` ; un bloc `try` est
  une fermeture appelée sur place, et `return`, `break` et `continue` en sortent après le `finally` (`pyrt::Flow`).
  Une liste devient un `pyrt::List<T>` partagé comme en Python (deux noms, une liste) ; un `int` un `i64` dont le
  dépassement arrête le programme (panic, avertissement `INTEGER_PRECISION`) au lieu de rendre un nombre faux. Rust
  n'exécutant rien au chargement d'un module, une instruction de module hors du bloc `__main__` est bloquée et seule
  une variable de module littérale devient une constante ; une valeur par défaut est donnée par l'appel, aussi depuis
  un autre module du projet. Un projet devient une bibliothèque Cargo dont chaque module avec un bloc `__main__` est
  un programme de `src/bin/`.
- **JavaScript → TypeScript** : le code reste celui de JavaScript (`var`, `==`, `i++`, `throw "texte"` sont
  conservés) ; seuls des types sont ajoutés, effacés à l'exécution. Ils viennent de la JSDoc, des valeurs par défaut,
  des usages et des appels, y compris entre modules d'un projet. Un type qui ne peut pas être établi, ou une opération
  que TypeScript strict refuse (`1 == "1"`, `"3" * 2`), bloque la traduction avec l'exemple de JSDoc à ajouter.
- **C → Rust** : chaque règle implicite du C devient explicite (promotions, conversions arithmétiques, `!= 0` des
  tests, conversions vers le type d'arrivée). Les entiers gardent leur taille (`int` → `i32`, `long` → `i64`) ;
  l'arithmétique non signée reboucle (`wrapping_add`…) comme en C. Un tableau en paramètre devient une tranche
  (`&[i32]`, ou `&mut [i32]` si la fonction y écrit), une variable globale modifiée un `Cell` local au thread,
  `printf` un `print!` au texte identique. Un comportement indéfini du C (dépassement d'un entier signé, division
  par zéro, accès hors d'un tableau) arrête le programme Rust : la validation compare les deux arrêts, le C étant
  compilé avec les sanitizers de gcc. Pointeurs, `struct`, `enum`, `typedef`, chaînes hors de `printf`, macros à
  paramètres et `goto` sont bloqués.
- **C++ → Rust** : même analyseur que le C, prolongé. Une référence devient un emprunt (`int&` → `&mut i32`,
  `const T&` → `&T`), `std::vector<T>` un `Vec<T>`, une structure ou une classe sans héritage un `struct` et son
  `impl` (constructeur → `fn new`, méthode `const` → `&self`), `std::cout <<` un `print!` au texte identique (nombres
  décimaux au format du flux C++). La sémantique de valeur est gardée : une copie devient `.clone()`. Ce que Rust
  refuserait est bloqué avant la génération : une variable passée à deux références dont l'une modifiable, un
  élément lu pendant qu'un autre du même vecteur est modifié, un conteneur modifié pendant qu'on le parcourt. Le
  C++ est compilé avec les sanitizers et les assertions de la bibliothèque standard : un indice hors limites ou un
  `pop_back` sur un vecteur vide arrête les deux programmes. Modèles, héritage, surcharges, pointeurs,
  `std::string`, `std::map`, lambdas et exceptions sont bloqués.
- **Ruby → Python** : Ruby est dynamique, Python aussi, mais leurs règles diffèrent partout : seuls `nil` et `false`
  sont faux en Ruby, `a[10]` hors des limites vaut `nil`, `puts [1, 2]` écrit deux lignes, `1e20` s'écrit `1.0e+20`,
  les messages d'erreur ne sont pas ceux de Python. Le Python produit appelle donc, pour chaque opérateur et chaque
  méthode de Ruby, une petite fonction `_rb_*` copiée dans le module (seulement celles qu'il utilise) qui reproduit
  Ruby 3.3, messages d'erreur compris. Ces fonctions sont comparées à l'interpréteur `ruby` par des tests
  différentiels, et la validation compare sans aucune normalisation. Classes, modules, hachages, symboles, lambdas,
  `yield` et chaînes modifiées sur place sont bloqués.
- **Perl → Python** : en Perl, une valeur est à la fois nombre et chaîne (`"3 pommes" + 2` vaut 5, `"10" == 10.0`),
  `undef` vaut 0 ou `""`, les entiers sont sur 64 bits et passent en flottant au-delà, `10/3` s'écrit
  `3.33333333333333`, `$1` survit à la ligne qui l'a capturé et une chaîne sans `use utf8` est faite d'octets. Comme
  pour Ruby, chaque opération passe par une fonction `_pl_*` copiée dans le module, qui suit l'algorithme de
  l'interpréteur (`%` et `**` entiers ou flottants comme `pp_modulo` et `pp_pow`, incrément magique `"aa9"++`,
  `sprintf`, `split`, messages de `die` avec fichier et ligne) ; ces fonctions sont comparées à `perl` par des tests
  différentiels. La valeur implicite d'une sub (dernière instruction, y compris un `if` ou une boucle) et le contexte
  de liste ou scalaire sont reproduits ; une sub appelée dans un contexte que la traduction ne sait pas reproduire
  est refusée (`CONTEXT_UNSUPPORTED`). Perl ne distinguant pas `5` de `5.0`, la validation compare les nombres par
  leur valeur (règle `PERL_NUMBER`) ; le code de sortie d'un `die` non rattrapé, qui dépend de `$!` en Perl, est
  ramené à 255 quand le message est identique (règle `DIE_EXIT_STATUS`). Hachages, références, objets, `local`,
  `wantarray`, fichiers et entrée standard sont bloqués ; les avertissements de `use warnings` ne sont pas reproduits.
- **Java → Kotlin** : les deux langages partagent la JVM, mais Java cache beaucoup de règles que Kotlin demande
  d'écrire : promotions (`byte + byte` est un `int`), affectations composées qui rétrécissent (`b += 100` sur un
  `byte`), arithmétique des `char`, `(long) a * a`, `==` sur des objets (identité, `===` en Kotlin), boucles `for` à
  la C. La traduction les rend explicites (`.toLong()`, `(c.code + 1).toChar()`, `(y + 100).toByte()`) et ne les
  efface que là où Kotlin calcule déjà dans le type élargi ; une boucle devient un intervalle (`0 until n`,
  `n downTo 0 step 3`) seulement si le corps ne touche ni au compteur ni à la borne, sinon un `while` qui refait la
  mise à jour avant chaque `continue`. Une classe de membres statiques devient un `object` (`@JvmStatic`), une
  classe à instances une `class` avec un `companion object`, une exception du projet une `open class` qui étend celle
  de Java. Des expressions tirées au hasard (tous les types primitifs, conversions, décalages, affectations
  composées) sont comparées entre `java` et le Kotlin produit par des tests différentiels. `null`, génériques,
  interfaces, héritage hors exceptions, surcharges, lambdas, `Map`, imports statiques, `switch` qui « tombe » dans
  le cas suivant et `==` entre chaînes sont bloqués.
- **PHP → Python** : PHP a ses propres règles, que Python n'a pas : chaînes d'octets (`strlen("été")` vaut 5),
  chaînes numériques (`"10" == "1e1"` est vrai, `"abc" == 0` est faux depuis PHP 8), entiers de 64 bits qui
  deviennent des flottants (`PHP_INT_MAX + 1`), affichage des flottants (`7 / 2` donne `3.5`, `8 / 2` donne `4`),
  tableaux ordonnés à clés entières ou chaînes, **copiés** à l'affectation et au passage en paramètre (`$b = $a` puis
  `$b[] = 1` ne change pas `$a`). La traduction garde ces règles avec des fonctions `_php_*` et une classe
  `_PhpArray` partagée par tous les modules du programme ; elle écrit du Python direct (`len(t)`, `i += 1`,
  `t[j + 1]`, `a * 2`) quand les types déduits le permettent. Les types déclarés sont vérifiés comme en PHP
  (`declare(strict_types=1)` de l'appelant, coercition sinon, `TypeError` avec le même message, « called in … on
  line N » compris) ; une exception non rattrapée écrit `PHP Fatal error:  Uncaught …` et sort avec le code 255,
  sans la pile d'appels. Les fonctions `_php_*` sont comparées à `php` par des tests différentiels (opérateurs,
  conversions, `sprintf`, `number_format`, affichage de 412 flottants dont 400 tirés au hasard). Classes (hors exceptions),
  références `&`, `global`, `static`, espaces de noms, `include`, expressions régulières, `json_*`, `mb_*`, hasard,
  date, fichiers, générateurs et `switch` qui « tombe » dans le cas suivant sont bloqués ; les avertissements et
  dépréciations de PHP ne sont pas reproduits.
- **R → Python** : en R, tout est vecteur (`5` est un vecteur de longueur 1, de type double ; `5L` un entier de
  32 bits), les opérations recyclent le plus court (avec un avertissement si les longueurs ne se divisent pas), `NA`
  existe pour chaque type et se propage, les noms suivent les valeurs, `print` et `cat` n'écrivent pas pareil, et une
  erreur ou un avertissement a son message exact. La traduction garde ces règles avec des fonctions `_r_*` (vecteurs
  `_RVec`, listes `_RList`, `NA` typés, conditions `_RError`/`_RWarning` partagés par tous les modules) ; un vecteur
  de longueur 1 sans noms reste un nombre ou une chaîne de Python. `tryCatch` (erreur, avertissement, `finally`),
  `try`, `stop`, `warning`, `stopifnot`, `switch`, fermetures, `sapply`/`lapply`/`vapply`/`Map`/`Filter`/`Reduce`,
  arguments nommés, partiels et par défaut sont traduits ; `source()` d'un fichier du projet devient un import.
  Les fonctions `_r_*` sont comparées à `Rscript` par des tests différentiels (opérateurs sur 29 valeurs de tous
  types, fonctions, `sprintf`, `print` et `cat`). Matrices, `data.frame`, facteurs, S3/S4/R5, environnements,
  `eval`/`parse`/`quote`, hasard, fichiers, expressions régulières hors d'un sous-ensemble sûr et paquets hors de la
  base sont bloqués. R évalue les arguments **paresseusement** : la traduction les évalue à l'appel, et refuse un
  argument à effet (`stop`, `cat`…) que la fonction pourrait ne pas lire ; une erreur levée par un opérateur dans un
  argument jamais lu n'est pas détectée. Les chaînes sont triées par point de code (`LC_COLLATE=C`, la sandbox lance
  R ainsi), et les messages de R sont en anglais (`LANGUAGE=en`).
- **MATLAB → Python** : le sous-ensemble de MATLAB que GNU Octave 9 exécute, avec la sémantique d'Octave, qui sert de
  référence (`octave-cli --norc`). En MATLAB, tout nombre est un double et toute valeur un tableau : `3` est une
  matrice 1x1, `'abc'` une ligne de caractères, `[1 2; 3 4]` est rangé par colonnes, `x(5)` lit le 5ᵉ élément dans
  cet ordre, un tableau s'agrandit quand on écrit au-delà de sa fin, et une instruction sans point-virgule affiche sa
  valeur. La traduction garde ces règles avec des fonctions `_m_*` (tableaux `_MArray` de classe double, logical ou
  char, cellules `_MCell`, structures `_MStruct`, poignées `_MFunc`, erreurs `_MError` partagés par tous les
  modules) ; un scalaire reste un `float` ou un `bool` de Python, une ligne de caractères une `str`. L'affichage
  d'Octave est reproduit (`x = 3`, matrices et largeur des colonnes, `Columns 1 through 8`, intervalles, cellules,
  structures, `Diagonal Matrix`), ainsi que `disp`, `fprintf`/`sprintf` (recyclage du format), `num2str`, `mat2str`
  et les messages d'erreur exacts d'Octave (indices hors bornes, dimensions, types : `mod: wrong type argument
  'sq_string'`…). Fonctions à plusieurs sorties, `nargin`/`nargout`, `varargin`/`varargout`, `~` pour une sortie
  ignorée, fonctions anonymes (variables capturées à leur création), poignées, `cellfun`/`arrayfun`,
  `try`/`catch`, `error` avec identifiant, `rethrow`, `assert`, `switch` (nombres, textes, cellules de cas) et
  fichiers de fonctions d'un projet (un appel `stats(v)` désigne `stats.m`) sont traduits. Les tests comparent les
  sorties d'`octave-cli` et du Python produit (exemple, erreur non rattrapée, règles de types : caractères joints à
  des nombres, `[]` qui reste double, logiques, `union`, concaténation de vides, `A ^ 5`, `assert`). `classdef`,
  fonctions imbriquées, `global`, nombres complexes, entiers typés (`int32`…), tableaux à 3 dimensions et plus, objets
  `string` (`"…"`), `containers.Map`, `eval`, `parfor`/`spmd`, `inv`, `det`, `eig`, fichiers, hasard et boîtes à
  outils sont bloqués ; `A \ b` et `b / A` par une matrice (résolution d'un système) sont signalés à l'exécution ; un caractère de code 128 à 255 obtenu d'un nombre est refusé à l'exécution
  (Octave l'écrit comme un octet seul et l'ordonne comme un octet signé).
- **C# → Java** : le sous-ensemble de C# 12 que le SDK .NET 10 compile (`csc` de Roslyn, puis `dotnet`, qui servent
  de référence), traduit en Java 21 pour la même famille de programmes : classes, champs, propriétés, méthodes
  statiques et d'instance, exceptions, tableaux, `List<T>`, `StringBuilder`. Un espace de noms devient un paquet
  (`App.Lib` → dossier `App/Lib/`), une propriété automatique un champ, un membre prend la casse de Java (`Count` →
  `count`, sauf `Main` et les noms qui redéfiniraient une méthode d'`Object`). Ce qui diffère entre les deux
  plateformes est gardé par la classe `dotnet.DotNet`, copiée dans le projet produit : affichage des nombres de .NET
  (`1E+20`, `0.30000000000000004`, `True`), formats standard (`F2`, `N1`, `P0`, `E3`, `D4`, `X`, alignements `{x,6}`),
  analyse de `int.Parse`/`double.Parse` (invariante), `Math.Round` au pair le plus proche, `int.MinValue / -1` qui lève
  `OverflowException`, messages et noms des exceptions de .NET (`System.IndexOutOfRangeException: Index was outside
  the bounds of the array.`), exception non rattrapée → `Unhandled exception. …` et code 134, `Array.Sort` et
  `List.Sort` des doubles (`NaN` d'abord). La classe a été comparée à .NET sur 14 399 valeurs (doubles et floats tirés
  au hasard, formats, analyses) : aucune différence. `Math.Sin`, `Exp`, `Log`… sont traduits avec l'avertissement
  `FLOAT_PRECISION_DIFFERENCE` (la JVM et .NET peuvent différer sur le dernier chiffre) ; `StartsWith`, `IndexOf`…
  sur des chaînes, qui dépendent de la culture en .NET, avec `CULTURE_SENSITIVE_COMPARISON`. Héritage hors
  exceptions, classes abstraites, interfaces, `struct`, `record`, `enum`, `null`, génériques, lambdas et délégués,
  LINQ, `async`, itérateurs (`yield`), `Dictionary`, tuples, paramètres optionnels, `ref`/`out`, `params`,
  attributs, `goto` et comparaisons de chaînes selon la culture (`string.Compare`, `CompareTo`) sont bloqués. Une
  expression constante qui déborde ou une division par la constante zéro sont refusées, comme `csc` les refuse.
- Rust et Kotlin ne sont **pas encore des langages source** ; JavaScript l'est seulement vers TypeScript, C et C++
  le sont vers Rust (C++ l'est aussi comme cible depuis Python), Ruby, Perl, PHP, R et MATLAB vers Python, Java vers
  Kotlin et vers Python, C# vers Java et vers Python (Java l'est aussi comme cible depuis Python).

## 🔍 Exemple : C++ → Rust

Extrait de l'exemple de l'onglet « Traduction », tel que le moteur le produit (rustc l'accepte, les deux programmes
affichent la même chose) :

<table>
<tr><th>⚙️ C++</th><th>🦀 Rust généré</th></tr>
<tr><td>

```cpp
struct Account {
    int balance;
    int operations = 0;

    Account(int initial) : balance(initial) {}

    bool withdraw(int amount) {
        if (amount > balance) return false;
        balance -= amount;
        operations++;
        return true;
    }
};

void normalize(vector<int>& values, int floor = 0) {
    for (auto& v : values) {
        v = max(v, floor);
    }
    sort(values.begin(), values.end());
}
```

</td><td>

```rust
#[derive(Clone, Copy)]
pub struct Account {
    pub balance: i32,
    pub operations: i32,
}

impl Account {
    pub fn new(initial: i32) -> Account {
        let this: Account = Account { balance: initial, operations: 0 };
        this
    }

    pub fn withdraw(&mut self, amount: i32) -> bool {
        if amount > self.balance {
            return false;
        }
        self.balance -= amount;
        self.operations += 1;
        true
    }
}

pub fn normalize(values: &mut Vec<i32>, floor: i32) {
    for v in values.iter_mut() {
        *v = std::cmp::max(*v, floor);
    }
    values.sort();
}
```

</td></tr>
</table>

## 🦀 Exemple : Python → Rust

Un module Python et le Rust que le moteur en tire (dans un projet, `pyrt` est le module `src/pyrt.rs` de la
bibliothèque ; un fichier traduit seul l'emporte avec lui). Les deux programmes écrivent exactement la même chose :
une liste partagée entre deux noms, une exception levée puis rattrapée, l'affichage des flottants de Python, la
division entière et le modulo arrondis vers le bas, la longueur d'un texte en caractères, et pour finir une exception
que rien ne rattrape (trace sur la sortie d'erreur, code 1).

<table>
<tr><th>🐍 Python</th><th>🦀 Rust 2021 généré</th></tr>
<tr><td>

```python
def moyenne(notes: list[float]) -> float:
    if len(notes) == 0:
        raise ValueError("aucune note")
    total = 0.0
    for n in notes:
        total += n
    return total / len(notes)


def mention(m: float) -> str:
    if m >= 16:
        return "très bien"
    elif m >= 12:
        return "bien"
    return "passable"


def bilan(notes: list[float]) -> str:
    try:
        m = moyenne(notes)
        return str(m) + " (" + mention(m) + ")"
    except ValueError as err:
        return "erreur : " + str(err)


if __name__ == "__main__":
    classe = [12.5, 15.0, 17.5]
    classe.append(9.0)
    print("moyenne", bilan(classe))
    print(bilan([]), len("élève"), 7 // -2, -7 % 3)
    print(moyenne([]))
```

</td><td>

```rust
use crate::pyrt;

pub fn moyenne(notes: pyrt::List<f64>) -> pyrt::Result<f64> {
    if pyrt::len(&notes) == 0 {
        return pyrt::raise("ValueError", "aucune note");
    }
    let mut total: f64 = 0.0;
    for n in notes.iter() {
        total += n;
    }
    Ok(pyrt::div(total, (pyrt::len(&notes) as f64))?)
}

pub fn mention(m: f64) -> pyrt::Result<String> {
    if m >= 16.0 {
        return Ok(String::from("très bien"));
    } else if m >= 12.0 {
        return Ok(String::from("bien"));
    }
    Ok(String::from("passable"))
}

pub fn bilan(notes: pyrt::List<f64>) -> pyrt::Result<String> {
    let mut m: f64 = 0.0;
    // try
    let outcome_1_ = (|| -> pyrt::Result<pyrt::Flow<String>> {
        m = moyenne(notes.clone())?;
        return Ok(pyrt::Flow::Return(format!("{} ({})",
            pyrt::str(&m), mention(m)?)));
    })();
    let outcome_1_ = match outcome_1_ {
        Err(err) if err.is("ValueError") =>
            (|| -> pyrt::Result<pyrt::Flow<String>> {
            return Ok(pyrt::Flow::Return(
                format!("erreur : {}", pyrt::str(&err))));
        })(),
        other => other,
    };
    match outcome_1_? {
        pyrt::Flow::Return(value) => return Ok(value),
        _ => {}
    }
    unreachable!("chaque chemin se termine par return ou raise")
}

/// Le bloc __main__ du module Python.
pub fn run_main() -> pyrt::Result<()> {
    let classe: pyrt::List<f64> = pyrt::list(vec![12.5, 15.0, 17.5]);
    classe.append(9.0);
    println!("moyenne {}", bilan(classe.clone())?);
    println!("{} {} {} {}", bilan(pyrt::list::<f64>(Vec::new()))?,
        pyrt::len("élève"), pyrt::floordiv(7, -2)?, pyrt::modulo(-7, 3)?);
    println!("{}", pyrt::str(&moyenne(pyrt::list::<f64>(Vec::new()))?));
    Ok(())
}
```

</td></tr>
</table>

Sortie des deux programmes (`python3 notes.py` et `cargo run --release --bin notes`) :

```text
moyenne 13.5 (bien)
erreur : aucune note 5 -4 2
```

et sur la sortie d'erreur, après `Traceback (most recent call last):`, la même dernière ligne `ValueError: aucune note`,
avec le code de sortie 1.

## 🐘 Exemple : PHP → Python

Un fichier PHP et le Python que le moteur en tire (sans les fonctions `_php_*` copiées en tête du module). Les deux
programmes écrivent exactement la même chose ; à noter : `$copie` reçoit **une copie** du tableau, comme en PHP, et
`strlen("été")` compte 5 octets.

<table>
<tr><th>🐘 PHP 8.4</th><th>🐍 Python généré</th></tr>
<tr><td>

```php
<?php
declare(strict_types=1);

function compte(array $mots): array {
    $c = [];
    foreach ($mots as $mot) {
        $c[$mot] = ($c[$mot] ?? 0) + 1;
    }
    arsort($c);
    return $c;
}

function moyenne(array $notes): float {
    if (count($notes) === 0) {
        throw new InvalidArgumentException(
            "aucune note");
    }
    return array_sum($notes) / count($notes);
}

$copie = $notes = [12, 17];
$copie[] = 20;
print_r(compte(explode(" ",
    "le chat et le chien")));
echo moyenne($notes), " ", count($notes),
    " ", strlen("été"), "\n";
```

</td><td>

```python
def compte(mots):
    c = _PhpArray()
    for mot in mots.values():
        c[_php_key(mot)] = _php_add(
            c[_php_key(mot)] if c[_php_key(mot)] is not None else 0, 1)
    _php_arsort(c)
    return c


def moyenne(notes):
    if len(notes) == 0:
        raise InvalidArgumentException("aucune note")
    return _php_return(_php_div(_php_array_sum(notes), len(notes)),
                       "float", "moyenne", True)


_php_sys.excepthook = _php_uncaught
copie = (notes := _PhpArray([12, 17])).copy()
copie.append(20)
_php_print_r(compte(_php_explode(" ", "le chat et le chien")))
_php_echo(moyenne(notes), " ", len(notes), " ",
          len(_php_b("été")), "\n")
```

</td></tr>
</table>

Sortie des deux programmes : le tableau `[le] => 2, [chat] => 1, [et] => 1, [chien] => 1` écrit par `print_r`, puis
`14.5 2 5`. Les appels sont vérifiés comme en PHP : `moyenne("12")` lèverait la même `TypeError`, au même message.

## 📈 Exemple : R → Python

Un script R et le Python que le moteur en tire (sans les fonctions `_r_*` copiées en tête du module). Les deux
programmes écrivent exactement la même chose : vecteurs nommés, `NA` qui se propage, `mean(…, na.rm = TRUE)`, `%/%`
et `%%` de R, affichage de `print` (noms alignés, `[1]`) et de `cat`.

<table>
<tr><th>📈 R 4.5</th><th>🐍 Python généré</th></tr>
<tr><td>

```r
moyenne <- function(notes) {
  if (length(notes) == 0) stop("aucune note")
  mean(notes, na.rm = TRUE)
}

compte <- function(mots) {
  n <- integer(0)
  for (m in mots) {
    n[m] <- if (is.na(n[m])) 1L else n[m] + 1L
  }
  sort(n, decreasing = TRUE)
}

notes <- c(Ana = 12, Leo = NA, Zoe = 17)
print(compte(strsplit("le chat et le chien", " ")[[1]]))
print(notes * 2)
cat(moyenne(notes), 7 %/% 2, -7 %% 3, 1:3 / 2, "\n")
r <- tryCatch(moyenne(c()), error = function(e) conditionMessage(e))
print(r)
```

</td><td>

```python
def moyenne(notes):
    if _r_if(_r_eq(_r_length(notes), 0.0)):
        _r_stop("aucune note")
    return _r_mean(notes, na_rm=True)


def compte(mots):
    n = _r_integer(0.0)
    for m in _r_iter(mots):
        n = _r_set_index(n, m, 1 if _r_if(_r_is_na(_r_index(n, m)))
                         else _r_add(_r_index(n, m), 1))
    return _r_sort(n, True)


_r_sys.excepthook = _r_uncaught
notes = _r_c(Ana=12.0, Leo=_NA, Zoe=17.0)
_r_print(compte(_r_get2(_r_strsplit("le chat et le chien", " "), 1.0)))
_r_print(_r_mul(notes, 2.0))
_r_cat(moyenne(notes), _r_idiv(7.0, 2.0), _r_mod(-7.0, 3.0),
       _r_div(_r_colon(1.0, 3.0), 2.0), "\n")
try:
    r = moyenne(_r_c())
except _RError as erreur1:
    r = _r_conditionMessage(erreur1)
_r_print(r)
```

</td></tr>
</table>

Sortie des deux programmes :

```text
   le  chat    et chien
    2     1     1     1
Ana Leo Zoe
 24  NA  34
14.5 3 2 0.5 1 1.5
[1] "aucune note"
```

## 🧮 Exemple : MATLAB → Python

Un fichier de fonctions MATLAB et le Python que le moteur en tire (sans les fonctions `_m_*` copiées en tête du
module ; lignes coupées ici pour la lecture). Les deux programmes écrivent exactement la même chose : affichage des
valeurs d'Octave quand une ligne n'a pas de point-virgule, cellules dans une structure, `max` à deux sorties dont la
première est ignorée (`~`), puissance d'une matrice et message d'erreur d'Octave pour un indice hors bornes.

<table>
<tr><th>🧮 MATLAB (comme Octave 9)</th><th>🐍 Python généré</th></tr>
<tr><td>

```matlab
function notes()
  classe = struct('nom', {{'Ana', 'Leo', 'Zoe'}}, ...
                  'notes', [12 17 8.5; 18 11 16; 9 7 10]);
  moyennes = mean(classe.notes, 2)'
  for k = 1:numel(classe.nom)
    fprintf('%-4s %5.2f %s\n', classe.nom{k}, ...
            moyennes(k), mention(moyennes(k)));
  end
  [~, qui] = max(moyennes);
  meilleure = classe.nom{qui}
  A = [2 1; 1 3];
  A ^ 2
  try
    classe.notes(4, 1)
  catch err
    disp(err.message)
  end
end

function m = mention(x)
  if x >= 14
    m = 'bien';
  elseif x >= 10
    m = 'passable';
  else
    m = 'insuffisant';
  end
end
```

</td><td>

```python
def notes(*, nargout=1):
    classe = _m_struct("nom", _m_cellarray([[_m_cellarray(
        [["Ana", "Leo", "Zoe"]])]]), "notes", _m_cat([[12.0, 17.0, 8.5],
        [18.0, 11.0, 16.0], [9.0, 7.0, 10.0]]))
    moyennes = _m_transpose(_m_mean(_m_field(classe, "notes"), 2.0), op="'")
    _m_show("moyennes", moyennes)
    for k in _m_iter(_m_range(1.0, None, _m_numel_b(_m_field(classe, "nom")))):
        _m_fprintf("%-4s %5.2f %s\\n", *_m_csl(_m_field(classe, "nom"), "classe", k),
                   _m_paren(moyennes, "moyennes", k),
                   mention(_m_paren(moyennes, "moyennes", k)))
    sorties1 = _m_max(moyennes, nargout=2)
    qui = _m_nth(sorties1, 1, 2)
    meilleure = _m_brace(_m_field(classe, "nom"), "classe", qui)
    _m_show("meilleure", meilleure)
    A = _m_cat([[2.0, 1.0], [1.0, 3.0]])
    _m_show("ans", _m_mpower(A, 2.0))
    try:
        _m_show("ans", _m_paren(_m_field(classe, "notes"), "classe", 4.0, 1.0,
                                nargout=0))
    except (_MError, RecursionError) as erreur2:
        err = _m_caught(erreur2)
        _m_disp(_m_field(err, "message"))
    return _m_outs("notes", nargout)


def mention(x, *, nargout=1):
    m = _M_UNDEF
    if _m_true(_m_ge(x, 14.0)):
        m = "bien"
    elif _m_true(_m_ge(x, 10.0)):
        m = "passable"
    else:
        m = "insuffisant"
    return _m_outs("mention", nargout, m)


if __name__ == "__main__":
    _m_main()
    notes(nargout=0)
```

</td></tr>
</table>

Sortie des deux programmes :

```text
moyennes =

   12.5000   15.0000    8.6667

Ana  12.50 passable
Leo  15.00 bien
Zoe   8.67 insuffisant
meilleure = Leo
ans =

    5    5
    5   10

classe(4,_): out of bound 3 (dimensions are 3x3)
```

## 🟪 Exemple : C# → Java

Un programme C# et le Java que le moteur en tire (lignes coupées ici pour la lecture ; la classe `dotnet.DotNet` est
copiée à côté). Les deux programmes écrivent exactement la même chose : alignements et formats de .NET, `switch` à
plusieurs valeurs, exception levée puis rattrapée, affichage des doubles et des floats de .NET, arrondi au pair,
division entière, et pour finir un indice hors bornes que rien ne rattrape.

<table>
<tr><th>🟪 C# 12 (.NET 10)</th><th>☕ Java 21 généré</th></tr>
<tr><td>

```csharp
using System;
using System.Collections.Generic;
using System.Text;

namespace Ecole
{
    public class Eleve
    {
        public string Nom { get; }
        public List<double> Notes { get; } = new List<double>();

        public Eleve(string nom)
        {
            Nom = nom;
        }

        public double Moyenne()
        {
            if (Notes.Count == 0)
            {
                throw new InvalidOperationException($"{Nom} n'a aucune note");
            }
            double somme = 0;
            foreach (double n in Notes)
            {
                somme += n;
            }
            return somme / Notes.Count;
        }
    }

    public static class Program
    {
        public static string Mention(double moyenne) => ((int)moyenne / 2) switch
        {
            7 or 8 or 9 or 10 => "bien",
            5 or 6 => "passable",
            _ => "insuffisant",
        };

        public static void Main(string[] args)
        {
            var classe = new List<Eleve> { new Eleve("Ana"), new Eleve("Léo"), new Eleve("Zoé") };
            double[][] notes = { new[] { 12, 17, 8.5 }, new[] { 18.0, 11, 16 }, new double[0] };
            for (int i = 0; i < classe.Count; i++)
            {
                classe[i].Notes.AddRange(notes[i]);
            }
            foreach (Eleve e in classe)
            {
                try
                {
                    double m = e.Moyenne();
                    Console.WriteLine($"{e.Nom,-4}|{m,6:F2}|{Mention(m)}");
                }
                catch (InvalidOperationException ex)
                {
                    Console.WriteLine("Erreur : " + ex.Message);
                }
            }
            var sb = new StringBuilder();
            for (int k = 1; k <= 3; k++)
            {
                sb.Append(k / 3.0).Append(' ');
            }
            Console.WriteLine(sb.ToString().TrimEnd());
            Console.WriteLine($"{1e15} {1e16} {0.1 + 0.2} {(float)(1 / 3.0)} {Math.Round(2.5)} {-7 / 2} {-7 % 2}");
            Console.WriteLine($"{12345.678:N1} {0.256:P0} {255:X4} {int.Parse(" 42 ") * 2}");
            int[] tableau = { 3, 1, 2 };
            Console.WriteLine(tableau[3]);
        }
    }
}
```

</td><td>

```java
package Ecole;

import dotnet.DotNet;
import java.util.ArrayList;
import java.util.List;

public class Program {
    public static String mention(double moyenne) {
        return switch ((int) moyenne / 2) {
            case 7, 8, 9, 10 -> "bien";
            case 5, 6 -> "passable";
            default -> "insuffisant";
        };
    }

    public static void Main(String[] args) {
        List<Eleve> classe = new ArrayList<Eleve>(List.of(
            new Eleve("Ana"), new Eleve("L\u00e9o"), new Eleve("Zo\u00e9")));
        double[][] notes = new double[][] {{12.0, 17.0, 8.5},
            {18.0, 11.0, 16.0}, new double[0]};
        for (int i = 0; i < classe.size(); i++) {
            DotNet.addAll(DotNet.get(classe, i).notes, notes[i]);
        }
        for (Eleve e : classe) {
            try {
                double m = e.moyenne();
                System.out.println(DotNet.align(e.nom, -4) + "|"
                    + DotNet.align(DotNet.format(m, "F2"), 6) + "|" + mention(m));
            } catch (IllegalStateException
                     | java.util.ConcurrentModificationException ex) {
                System.out.println("Erreur : " + DotNet.message(ex));
            }
        }
        StringBuilder sb = new StringBuilder();
        for (int k = 1; k <= 3; k++) {
            sb.append(DotNet.str((double) k / 3.0)).append(' ');
        }
        System.out.println(DotNet.trimEnd(sb.toString()));
        System.out.println(DotNet.str(1e15) + " " + DotNet.str(1e16) + " "
            + DotNet.str(0.1 + 0.2) + " " + DotNet.str((float) (1.0 / 3.0))
            + " " + DotNet.str(Math.rint(2.5)) + " " + -7 / 2 + " " + -7 % 2);
        System.out.println(DotNet.format(12345.678, "N1") + " "
            + DotNet.format(0.256, "P0") + " " + DotNet.format(255, "X4") + " "
            + DotNet.parseInt(" 42 ") * 2);
        int[] tableau = new int[] {3, 1, 2};
        System.out.println(tableau[3]);
    }

    public static void main(String[] args) {
        DotNet.run(() -> Main(args));
    }
}

class Eleve {
    public String nom;
    public List<Double> notes = new ArrayList<>();

    public Eleve(String nom) {
        this.nom = nom;
    }

    public double moyenne() {
        if (notes.size() == 0) {
            throw new IllegalStateException(nom + " n'a aucune note");
        }
        double somme = 0.0;
        for (double n : notes) {
            somme += n;
        }
        return somme / (double) notes.size();
    }

    @Override
    public String toString() {
        return getClass().getName();
    }
}
```

</td></tr>
</table>

Sortie commune (`dotnet` et `java`) :

```text
Ana | 12.50|passable
Léo | 15.00|bien
Erreur : Zoé n'a aucune note
0.3333333333333333 0.6666666666666666 1
1000000000000000 10000000000000000 0.30000000000000004 0.33333334 2 -3 -1
12,345.7 26 % 00FF 84
```

Puis, des deux côtés, `Unhandled exception. System.IndexOutOfRangeException: Index was outside the bounds of the
array.` sur la sortie d'erreur et le code de sortie 134 (.NET y ajoute la pile d'appels, qui n'est pas comparée).

## ☕ Exemple : Java → Python

Un programme Java et le Python que le moteur en tire (l'en-tête qui copie les fonctions `_j_` utilisées est abrégé
ici). Les deux programmes écrivent exactement la même chose : `String.format` de Java, surcharge choisie par le
nombre d'arguments, `int` qui reboucle à 32 bits, `char` qui avance d'un caractère, division entière tronquée, `float`
sur 32 bits, message de `NumberFormatException`, et pour finir un indice hors bornes que rien ne rattrape.

<table>
<tr><th>☕ Java 21</th><th>🐍 Python généré</th></tr>
<tr><td>

```java
import java.util.ArrayList;
import java.util.List;

public class Caisse {
    static final int TVA = 20;
    private static int tickets = 0;

    static long ttc(long centimes) {
        return centimes + centimes * TVA / 100;
    }

    static String ligne(String article, int quantite, long prix) {
        return String.format("%-8s x%d %8.2f €", article, quantite, ttc(prix * quantite) / 100.0);
    }

    static String ligne(String article, long prix) {
        return ligne(article, 1, prix);
    }

    public static void main(String[] args) {
        List<String> lignes = new ArrayList<>();
        lignes.add(ligne("pain", 3, 125));
        lignes.add(ligne("café", 899));
        for (String l : lignes) {
            System.out.println(l);
            tickets++;
        }
        int grand = Integer.MAX_VALUE;
        char c = 'a';
        c += 2;
        System.out.println(tickets + " tickets, " + (grand + 1) + " " + c + " " + (c + 1) + " " + 7 / 2 + " " + 0.1f * 3);
        try {
            System.out.println(Integer.parseInt("12x"));
        } catch (NumberFormatException e) {
            System.out.println("refusé : " + e.getMessage());
        }
        int[] t = new int[2];
        t[2] = 1;
    }
}
```

</td><td>

```python
# --- Sémantique de Java 21, reproduite par la traduction (codetranslator) ---
# (les fonctions _j_ utilisées : _j_long, _j_ldiv, _j_format, _j_print…)
# --- Fin de la sémantique de Java ---


class Caisse:
    TVA = 20
    tickets = 0

    @staticmethod
    def ttc(centimes: int) -> int:
        return _j_long(centimes + _j_ldiv(_j_long(centimes * Caisse.TVA), 100))

    @staticmethod
    def ligne_2(article: str, prix: int) -> str:
        return Caisse.ligne(article, 1, prix)

    @staticmethod
    def ligne_3(article: str, quantite: int, prix: int) -> str:
        return _j_format("%-8s x%d %8.2f €", article, quantite, float(Caisse.ttc(_j_long(prix * quantite))) / 100.0)

    @staticmethod
    def ligne(*args):
        """ligne(article, prix), ligne(article, quantite, prix) : Java choisit selon le nombre d'arguments."""
        if len(args) == 2:
            return Caisse.ligne_2(*args)
        return Caisse.ligne_3(*args)

    @staticmethod
    def main(args: list[str]) -> None:
        lignes = []
        lignes.append(Caisse.ligne("pain", 3, 125))
        lignes.append(Caisse.ligne("café", 899))
        for l in lignes:
            _j_print(l)
            Caisse.tickets = _j_int(Caisse.tickets + 1)
        grand = 2147483647
        c = "a"
        c = _j_chr(_j_int(ord(c) + 2))
        _j_print(f"{Caisse.tickets} tickets, {_j_int(grand + 1)} {c} {_j_int(ord(c) + 1)} {_j_idiv(7, 2)} {_j_fstr(_j_f32(_j_f32(0.1) * 3.0))}")
        try:
            _j_print(str(_j_parse_int("12x")))
        except NumberFormatException as e:
            _j_print(f"refusé : {_j_nstr(e.getMessage())}")
        t = [0] * 2
        t[_j_ix(t, 2)] = 1


if __name__ == "__main__":
    _j_main(Caisse.main, sys.argv[1:])
```

</td></tr>
</table>

Sortie des deux programmes (`java -cp out Caisse` et `python3 caisse.py`) :

```text
pain     x3     4.50 €
café     x1    10.78 €
2 tickets, -2147483648 c 100 3 0.3
refusé : For input string: "12x"
```

puis, des deux côtés, `Exception in thread "main" java.lang.ArrayIndexOutOfBoundsException: Index 2 out of bounds
for length 2` sur la sortie d'erreur et le code de sortie 1 (Java y ajoute la pile d'appels, qui n'est pas comparée).

## 🟪 Exemple : C# → Python

Un programme C# et le Python que le moteur en tire (l'en-tête qui copie les fonctions `_j_` et `_n_` utilisées est
abrégé ici). Les noms de C# sont gardés (`Ttc`, `Main`) ; les deux programmes écrivent exactement la même chose :
alignement et format `N2` d'une chaîne interpolée, exception du projet rattrapée, `int` qui reboucle à 32 bits,
division et reste tronqués, `1e16` et `0.1 + 0.2` écrits comme .NET, `float` sur 32 bits, `Math.Round` au pair,
formats `X4`, `P1` et `N1`, `int.Parse` qui tolère les espaces, `True`, et pour finir un `int.Parse("12x")` que rien
ne rattrape.

<table>
<tr><th>🟪 C# 12 (.NET 10)</th><th>🐍 Python généré</th></tr>
<tr><td>

```csharp
using System;
using System.Collections.Generic;
using System.Text;

namespace Boutique
{
    public class StockEpuise : Exception
    {
        public StockEpuise(string article) : base($"plus de {article} en stock") { }
    }

    public static class Facture
    {
        const int Tva = 20;
        static int lignes;

        static long Ttc(long centimes) => centimes + centimes * Tva / 100;

        static string Ligne(string article, int quantite, long prix)
        {
            lignes++;
            if (quantite == 0)
            {
                throw new StockEpuise(article);
            }
            return $"{article,-8}x{quantite} {Ttc(prix * quantite) / 100.0,9:N2} €";
        }

        public static int Main(string[] args)
        {
            var sb = new StringBuilder();
            var articles = new List<string> { "pain", "café", "thé" };
            int[] quantites = { 3, 0, 2 };
            for (int i = 0; i < articles.Count; i++)
            {
                string article = articles[i];
                try
                {
                    sb.AppendLine(Ligne(article, quantites[i], 1250));
                }
                catch (StockEpuise e)
                {
                    sb.AppendLine("refusé : " + e.Message);
                }
            }
            Console.Write(sb.ToString());
            int grand = int.MaxValue;
            Console.WriteLine($"{lignes} lignes, {grand + 1}, {7 / 2}, {-7 % 3}, {1e16}, {0.1 + 0.2}, {2.5f / 3}, {Math.Round(2.5)}");
            Console.WriteLine($"{255:X4} {0.256:P1} {1234567.891:N1} {int.Parse(" 42 ") * 2} {true}");
            return int.Parse("12x");
        }
    }
}
```

</td><td>

```python
# --- Sémantique de .NET 10, reproduite par la traduction (codetranslator) ---
# (les fonctions _j_ et _n_ utilisées : _n_align, _n_format, _n_dstr, _n_parse_int, _n_run…)
# --- Fin de la sémantique de .NET ---


class Facture:
    Tva = 20
    lignes = 0

    @staticmethod
    def Ttc(centimes: int) -> int:
        return _j_long(centimes + _j_ldiv(_j_long(centimes * Facture.Tva), 100))

    @staticmethod
    def Ligne(article: str, quantite: int, prix: int) -> str:
        Facture.lignes = _j_int(Facture.lignes + 1)
        if quantite == 0:
            raise StockEpuise(article)
        return _n_align(article, -8) + "x" + str(quantite) + " " + _n_align(_n_format(float(Facture.Ttc(_j_long(prix * quantite))) / 100.0, "N2", "double"), 9) + " €"

    @staticmethod
    def Main(args: list[str]) -> int:
        sb = StringBuilder()
        articles = ["pain", "café", "thé"]
        quantites = [3, 0, 2]
        i = 0
        while i < len(articles):
            article = _n_get(articles, i)
            try:
                _n_append_line(sb, Facture.Ligne(article, quantites[_j_ix(quantites, i)], 1250))
            except StockEpuise as e:
                _n_append_line(sb, f"refusé : {_n_message(e)}")
            i = _j_int(i + 1)
        _n_print(sb.toString(), end="")
        grand = 2147483647
        _n_print(f"{Facture.lignes} lignes, {_j_int(grand + 1)}, {_j_idiv(7, 2)}, {_j_rem(-7, 3)}, {_n_dstr(1e16)}, {_n_dstr(0.1 + 0.2)}, {_n_fstr(_j_f32(2.5 / 3.0))}, {_n_dstr(_j_rint(2.5))}")
        _n_print(_n_format(255, "X4", 32) + " " + _n_format(0.256, "P1", "double") + " " + _n_format(1234567.891, "N1", "double") + " " + str(_j_int(_n_parse_int(" 42 ") * 2)) + " " + _n_bool(True))
        return _n_parse_int("12x")


class StockEpuise(RuntimeException):
    _java_name = "Boutique.StockEpuise"

    def __init__(self, article: str):
        super().__init__(f"plus de {article} en stock")


if __name__ == "__main__":
    _n_run(Facture.Main, _n_args(sys.argv[1:]))
```

</td></tr>
</table>

Sortie des deux programmes (`dotnet Facture.dll` et `python3 facture.py`) :

```text
pain    x3     45.00 €
refusé : plus de café en stock
thé     x2     30.00 €
3 lignes, -2147483648, 3, -1, 10000000000000000, 0.30000000000000004, 0.8333333, 2
00FF 25.6 % 1,234,567.9 84 True
```

puis, des deux côtés, `Unhandled exception. System.FormatException: The input string '12x' was not in a correct
format.` sur la sortie d'erreur et le code de sortie 134 (.NET y ajoute la pile d'appels, qui n'est pas comparée).

## 🧩 Ce qui est traduit, ce qui est bloqué

Le détail par construction est dans l'onglet **État du moteur**, calculé à partir des résultats enregistrés de la suite.

### 🐍 Depuis Python, TypeScript et JavaScript

✅ **Traduit** (selon le sens) : fonctions typées et valeurs par défaut ; entiers, flottants, textes, booléens,
listes ; `if` / `elif` / `else`, `while`, `for` sur `range()` ou sur une liste, `break`, `continue` ; `try` /
`except` / `finally`, `raise`, `assert` ; imports entre modules du projet ; `print`, `len`, `str`, `int`, `float`,
`round`, `abs`, `min`, `max`, `math.sqrt`, `math.floor`, `math.ceil` ; docstrings et commentaires. Depuis
JavaScript : types déduits de la JSDoc, des valeurs, des usages et des appels.

⛔ **Bloqué, avec un diagnostic** : classes et héritage, dictionnaires et ensembles, compréhensions, lambdas,
générateurs, `async`, décorateurs, f-strings et méthodes de texte, tranches, plusieurs blocs `except`, `global`,
affectations multiples, `match`, `with`, bibliothèques externes, noms réservés du langage cible, et toute construction
dont le comportement changerait dans la cible. Vers Rust en plus : code exécuté au chargement d'un module, variable de
module dont la valeur n'est pas littérale, variable locale qui porte le nom d'une constante du module, valeur par
défaut non littérale omise dans un appel vers un autre module.

### 🔧 Depuis C et C++ (vers Rust)

✅ **Traduit** : fonctions et prototypes, récursion ; entiers de taille fixe, `char`, `bool`, flottants ; variables
locales et globales, constantes, `#define` de valeurs ; `if`, `switch`, ternaire, `while`, `do … while`, `for`,
`break`, `continue` ; tableaux fixes (une ou deux dimensions) ; `printf`, `puts`, `putchar`, `math.h` / `<cmath>`,
`exit`. En C++ en plus : références en paramètre, `std::vector` (imbriqués compris), structures et classes avec
champs, méthodes et un constructeur, `for` sur un conteneur, `auto`, initialisation `{}`, arguments par défaut,
`static_cast`, `std::cout` / `std::cerr`, `std::sort`, `std::reverse`, `std::swap`, `std::min`, `std::max`.

⛔ **Bloqué, avec un diagnostic** : pointeurs, `new` / `delete`, `union`, `enum`, `typedef`, `goto`, macros à
paramètres, tableaux de taille variable, chaînes hors de l'affichage, `std::string`, `std::map` et les autres
conteneurs, itérateurs, modèles, héritage et méthodes virtuelles, surcharges, plusieurs constructeurs, destructeurs,
opérateurs surchargés, lambdas, exceptions, espaces de noms déclarés, manipulateurs de flux, et ce que Rust
refuserait (deux références à une même variable dont l'une modifiable, emprunts en conflit, conteneur modifié pendant
son parcours).

### 💎 Depuis Ruby (vers Python)

✅ **Traduit** : méthodes au niveau du fichier (valeurs par défaut, dernière expression rendue implicitement),
constantes, entiers, flottants, chaînes et interpolation, tableaux, intervalles, `if` / `elsif` / `unless`,
modificateurs, `case` / `when`, `while`, `until`, `for`, `loop`, `times`, `each`, `each_with_index`, `upto`, `downto`,
`map`, `select`, `reject`, `count`, `any?`, `all?`, `find`, `sum`, `sort_by`, `inject` (bloc d'une expression),
`begin` / `rescue` / `ensure`, `raise`, `puts`, `print`, `p`, `require_relative` entre fichiers du projet.

⛔ **Bloqué, avec un diagnostic** : classes, modules, `Struct`, hachages, symboles, procs et lambdas, `yield`, blocs de
plusieurs instructions hors des boucles, chaînes modifiées sur place, variables globales, filtrage par motifs,
`require` de bibliothèques et gems, `format`, `Set`, threads.

### 🐪 Depuis Perl 5 (vers Python)

✅ **Traduit** : `use strict`, `use warnings`, `use constant`, subs (paramètres par `my (...) = @_`, `shift`,
`shift // défaut`, signatures de `use v5.36`, `@reste`), valeur implicite de la dernière instruction, scalaires,
tableaux (`push`, `pop`, `shift`, `unshift`, `splice`, `reverse`, `sort` avec ou sans bloc, `$#t`, indices négatifs),
listes et intervalles, interpolation, `if` / `elsif` / `unless`, modificateurs, `while`, `until`, `for` à la C,
`foreach`, `last`, `next`, `map`, `grep`, `join`, `split`, `sprintf`, `printf`, `print`, `say`, chaînes (`lc`, `uc`,
`substr`, `index`, `x`, `.`, `chomp`…), nombres (`int`, `abs`, `sqrt`, `hex`, `oct`…), motifs `m//`, `s///` (`/g`,
`/i`, `/r`, captures `$1`…), `eval { }` et `die` (`$@`), `List::Util` (`sum`, `max`, `first`, `reduce`, `uniq`…),
`POSIX` (`floor`, `ceil`, `fmod`), modules `.pm` du projet (`use lib`, `use Module qw(...)`, `Exporter`,
appels `Module::f`), `main() unless caller;`.

⛔ **Bloqué, avec un diagnostic** : hachages, références et structures imbriquées, objets (`bless`, `->`), héritage,
subs anonymes et fermetures, `local`, `our`, `wantarray`, alias de `@_` et de la variable de `foreach`, `++` dans une
expression, opérateurs binaires, tranches, étiquettes de boucle, `do { } while`, `eval "chaîne"`, fichiers et
entrée standard, documents « ici », `tr///`, motifs construits depuis une variable ou à `/e`, `rand`, `require`,
modules hors du projet (sauf `List::Util`, `POSIX`, `Exporter`), chaînes non ASCII sous `use utf8`, threads.

### ☕ Depuis Java 21 (vers Kotlin et vers Python)

✅ **Traduit** : paquets et `import` entre fichiers du projet, `java.util.List`/`ArrayList`/`Arrays`/`Collections` ;
classes de membres statiques (→ `object`), classes à instances (champs, `final`, constructeurs, `this(...)`,
`toString`), exceptions du projet (`extends RuntimeException`…, `super(message)`) ; types primitifs, `String`,
tableaux, `List<T>` ; toutes les conversions implicites de Java rendues explicites ; `if`, `while`, `do … while`,
`for` à la C (intervalle ou `while`), `for` sur un tableau ou une liste, `break` et `continue` (avec étiquettes),
`switch` (instruction à `case …:` sans chute, flèches `->`, expression avec `yield`) → `when`, ternaire,
`try`/`catch`/`finally`, `throw`, `StringBuilder`, méthodes courantes de `String` et de `Math`,
`System.out.println`/`print`, `main(String[] args)`.

⛔ **Bloqué, avec un diagnostic** : `null`, classes et méthodes génériques, interfaces, classes abstraites, héritage
hors exceptions, surcharges (même nom, même nombre de paramètres), `equals`/`hashCode`, lambdas et références de
méthodes, classes internes et anonymes, `enum`, `record`, `Map`/`Set`, `Optional`, flux (`stream()`), imports
statiques, `switch` avec chute ou `break` au milieu d'un cas, `==` entre chaînes, `instanceof`, tableaux d'objets
sans initialiseur, entrée standard, fichiers, threads.

Vers Python, le même sous-ensemble devient des classes Python (membres statiques → attributs de classe et
`@staticmethod`, appelés `Classe.membre`) ; les fonctions `_j_` copiées dans chaque module gardent les règles de
Java 21 : `int` et `long` ramenés à 32 et 64 bits, division tronquée et `/ by zero`, décalages, `float` arrondi à
32 bits, `Double.toString`/`Float.toString`, `String.format` (locale C, celle de la sandbox), chaînes en unités UTF-16,
tableaux et listes avec les exceptions et messages de Java (`List.of` non modifiable, `Arrays.asList` de taille fixe),
exceptions de Java (`Exception` et `AssertionError` s'appellent `JavaException` et `JavaAssertionError` dans le code),
exception non rattrapée → `Exception in thread "main" …` et code 1. Surcharges → une méthode qui choisit selon le
nombre d'arguments ; `break`/`continue` étiquetés → drapeaux ; `do … while` → `while True`. Une méthode récursive
porte la limite de récursion de Python à 100 000 appels, avec l'avertissement `RECURSION_DEPTH`. Bloqué en plus : un
champ visible d'autres classes qui porte le nom d'une méthode (`NAME_CONFLICT` ; un champ `private` est renommé
`nom_`), un `String.format` dont le format n'est pas constant ou que Java refuserait, un `split` dont le motif n'est
pas une expression régulière que Python lit comme Java.

### 🐘 Depuis PHP 8 (vers Python)

✅ **Traduit** : `<?php`, `declare(strict_types=1)`, `const` et `define` littéral, fonctions (paramètres typés,
nullables `?int`, unions `int|float`, valeurs par défaut, `...$reste`, type de retour vérifié), fonctions anonymes
et fléchées (`use` par valeur, appel par `$f(...)`), noms de fonctions passés en rappel (`array_map('trim', $t)`),
variables, tableaux
(`[]`, clés, `$t[] = …`, création implicite de tableaux imbriqués, `unset`, `list()` et `[$a, $b] = …`, `...` dans
un tableau), chaînes (interpolation `"$x"` et `"{$t['k']}"`, `.`, `.=`, indices `$s[0]` et `$s[-1]` en lecture),
opérateurs (`==` et `===`, `<=>`, `??`, `??=`, `?:`, `**`, `%`, `intdiv`, `and`/`or`/`xor`), conversions `(int)`,
`(float)`, `(string)`, `(bool)`, `(array)`, `if`/`elseif`/`else`, `while`, `do … while`, `for`, `foreach` (valeurs
ou clés et valeurs), `break`, `continue`, `switch` sans chute, `match` (avec `UnhandledMatchError`), `try`/`catch`
(plusieurs types, sans variable)/`finally`, `throw` (aussi en expression), exceptions de PHP et classes d'exception
du projet (`class E extends RuntimeException {}`), `getMessage()`, `getCode()`, `echo`, `print`, `printf`,
`sprintf`, `print_r`, `var_dump`, `var_export`, une centaine de fonctions de chaînes, de nombres et de tableaux
(`str_*`, `substr`, `explode`, `implode`, `array_*`, `sort`/`usort`/`ksort`…, `range`, `min`, `max`, `round`,
`number_format`…), `require_once`/`require` d'un fichier du projet (chemin littéral ou `__DIR__ . '/x.php'`),
`exit(n)` au niveau du programme.

⛔ **Bloqué, avec un diagnostic** : classes avec membres, objets, interfaces, traits, `enum`, `readonly`, attributs,
références `&` (paramètres, `foreach`, affectations), `global`, `static`, variables variables (`$$x`), `namespace` et
`use`, `include`, chemins de `require` calculés, HTML hors des balises PHP, documents `<<<`, `@`, générateurs
(`yield`), fibres, `goto`, `switch` qui tombe dans le cas suivant ou à `break` au milieu d'un cas, `break 2`,
modification d'un caractère de chaîne (`$s[0] = 'x'`), appel d'une fonction par un nom rangé dans une variable
(`$f = 'nom'; $f()`), `++` dans une expression, `exit` dans une fonction, fonctions
inconnues ou non reproduites (expressions régulières `preg_*`, `json_*`, `mb_*`, `rand`, `shuffle`, `time`, `date`,
fichiers, entrée standard, `array_walk`, `call_user_func`, `compact`/`extract`…), nombre d'arguments incorrect.

### 📈 Depuis R 4.5 (vers Python)

✅ **Traduit** : vecteurs logiques, entiers, doubles et chaînes (`c()`, `:`, `seq`, `seq_len`, `rep`, indices
positifs, négatifs, logiques et par nom, `[`, `[[`, `$`, affectations `x[i] <- v`, `names(x) <- …`), `NA` et ses
types, `NULL`, `Inf`, `NaN`, listes nommées, fonctions (arguments nommés, partiels, par défaut, `...`, `return`
implicite, valeur invisible), fermetures et fonctions passées en argument, `if`/`else` comme valeur, `for`, `while`,
`repeat`, `break`, `next`, `switch` (avec repli et valeur par défaut), `tryCatch` (erreur, avertissement, `finally`),
`try`, `stop`, `warning`, `stopifnot`, `suppressWarnings`, `invisible`, près de 170 fonctions de la base
(`length`, `sum`, `mean`, `median`, `var`, `sd`, `range`, `cumsum`, `sort`, `order`, `rev`, `unique`, `which`,
`any`, `all`, `ifelse`, `match`, `%in%`, `paste`, `sprintf`, `format`, `formatC`, `nchar`, `substr`, `strsplit`,
`toupper`, `gsub` et `grepl` sur un sous-ensemble sûr de motifs, `sapply`, `lapply`, `vapply`, `Map`, `Filter`,
`Reduce`, `do.call`, `as.*`, `is.*`, `identical`, `all.equal`, `bitwAnd`…), `print`, `cat`, `message`,
`writeLines`, `library()` des paquets de base, `base::`, `stats::`, `utils::`, `source()` d'un fichier du projet,
`quit(status = n)`.

⛔ **Bloqué, avec un diagnostic** : nombres complexes, matrices et tableaux (`matrix`, `apply`, `mapply`…),
`data.frame`, facteurs et `table`, attributs et classes (`structure`, S3 `UseMethod`, S4 `setClass` et `@`, R5),
environnements (`new.env`, `assign`, `get`, `<<-`), `eval`, `parse`, `quote`, `substitute`, hasard, dates, fichiers et
entrée standard, expressions régulières hors du sous-ensemble sûr (`|` sans `perl = TRUE`, références arrière, classes
POSIX de casse…), paquets hors de la base, appel d'une fonction par un nom calculé, argument à effet que la fonction
pourrait ne pas lire (évaluation paresseuse), variable locale qui porte le nom d'une fonction du programme.

### 🧮 Depuis MATLAB, comme GNU Octave 9 (vers Python)

✅ **Traduit** : doubles, logiques et caractères en tableaux à deux dimensions (`[…]`, `;`, `:`, `end`, indices
linéaires, par lignes et colonnes, logiques, `x(:)`, agrandissement par affectation, suppression `x(i) = []`), cellules
(`{…}`, `c{i}`, listes séparées par des virgules), structures (`s.a`, `s.(nom)`, `struct`, `fieldnames`, `isfield`,
`rmfield`…), scripts et fichiers de fonctions (fonctions locales, sorties multiples, `[~, i] = …`, `nargin`,
`nargout`, `varargin`, `varargout`, `return`), fonctions anonymes et poignées (`@f`, `@(x) …`, `feval`, `func2str`),
`if`/`elseif`/`else`, `for` (sur un intervalle, les colonnes d'une matrice, une cellule), `while`, `break`, `continue`,
`switch`, `try`/`catch err`, `error` (avec identifiant), `warning`, `rethrow`, `assert(cond)` et `assert(cond, msg, …)`,
l'affichage d'Octave (sans point-virgule, `disp`), `fprintf`, `sprintf`, `num2str`, `mat2str`, `int2str`,
185 fonctions (opérations élément par élément et matricielles, `A ^ n` pour une matrice carrée, `sum`, `prod`,
`cumsum`, `mean`, `median`, `mode`, `std`, `var`, `max`/`min` à deux sorties, `sort`, `unique`, `find`, `any`, `all`,
`union`, `intersect`, `setdiff`, `ismember`, `zeros`, `ones`, `eye`, `repmat`, `reshape`, `linspace`, `cat`,
`round`/`fix`/`floor`/`ceil` (avec `-0`), `mod`, `rem`, `strsplit`, `strjoin`, `strrep`, `strtrim`, `strcmp`,
`regexp`/`regexprep` sur un sous-ensemble sûr de motifs, `upper`, `isletter`, `cellfun`, `arrayfun`, `num2cell`,
`isa`, `class`, `size`, `numel`…), avec les règles de types et les messages d'erreur d'Octave.

⛔ **Bloqué, avec un diagnostic** : `classdef` et classes `handle`, fonctions imbriquées, `global` et `persistent`,
nombres complexes (`2i`, `sqrt(-1)` à l'exécution), entiers typés (`int32`, `uint8`…) et littéraux `0x…`, tableaux à 3
dimensions et plus, chaînes `"…"` (objets `string`), texte non ASCII dans le code, `containers.Map`, `eval`,
`str2func`, `parfor`, `spmd`, `inv`, `det`, `eig`, `format`, `display`, syntaxe de commande (`hold on`), `addpath`,
`tic`/`toc`, hasard, fichiers, entrée standard, graphiques, boîtes à outils ; signalés à l'exécution : `feval` d'un
nom calculé, `A \ b` et `b / A` par une matrice, `assert(observé, attendu)`, un caractère de code 128 à 255 obtenu
d'un nombre ; une
fonction de script dans un script (`SCRIPT_FUNCTIONS`), un cycle d'appels entre fichiers (`IMPORT_CYCLE`).

### 🟪 Depuis C# 12, comme .NET 10 (vers Java et vers Python)

✅ **Traduit** : espaces de noms (en bloc ou `namespace X;`) et `using` de `System`, `System.Collections.Generic`,
`System.Text` et du projet ; instructions de premier niveau ; classes `static` et classes à instances (champs,
`const`, `readonly`, propriétés automatiques et calculées `=>`, constructeurs, `this(...)`, `ToString`), exceptions du
projet (`: Exception`, `base(message)`) ; `int`, `long`, `short`, `sbyte`, `byte`, `char`, `bool`, `double`, `float`,
`string`, tableaux (y compris en escalier `int[][]`), `List<T>` (`Add`, `Insert`, `Remove`, `RemoveAt`, `Contains`,
`IndexOf`, `Sort`, `Reverse`, `AddRange`, `ToArray`, indexeur), `StringBuilder` ; `var`, `const` locales, plusieurs
déclarations par ligne ; `if`, `while`, `do … while`, `for`, `foreach`, `break`, `continue`, `switch` (instruction
sans chute, `case a or b`, `switch` d'expression, sur des nombres, caractères ou chaînes), ternaire ; `try`/`catch`
(plusieurs, sans variable)/`finally`, `throw;`, exceptions de .NET (`ArgumentException`, `ArgumentOutOfRangeException`,
`InvalidOperationException`, `FormatException`, `OverflowException`, `DivideByZeroException`,
`IndexOutOfRangeException`, `NotSupportedException`, `NotImplementedException`…) avec leurs messages et leurs noms
(`e.GetType().Name`, `FullName`) ; chaînes interpolées (`$"{x,6:F2}"`), `string.Format`, `ToString("N2")`,
`Console.WriteLine`/`Write` (avec format composite), `Console.Error`, `Environment.Exit`, `int.Parse`, `long.Parse`,
`double.Parse`, `bool.Parse`, `Convert.ToInt32`/`ToInt64`/`ToDouble`/`ToString`, méthodes courantes de `string`, de
`char` et de `Math` (`Abs`, `Max`, `Min`, `Sign`, `Round` avec chiffres et `MidpointRounding`, `Floor`, `Ceiling`,
`Truncate`, `Sqrt`), `Array.Sort`, `Array.Reverse`, `Array.IndexOf`, `nameof`.

⛔ **Bloqué, avec un diagnostic** : héritage hors exceptions (`virtual`, `override`), classes abstraites, interfaces,
`struct`, `record`, `enum`, `null` et types nullables, génériques, lambdas, délégués et événements, LINQ, `async`/`await`,
itérateurs (`yield`), `Dictionary`, `HashSet` et listes de listes, tuples, paramètres optionnels et nommés, `ref`/`out`,
`params`, attributs, surcharges de même arité, opérateurs et indexeurs, méthodes d'extension, classes imbriquées,
`partial`, `dynamic`, `decimal`, entiers non signés (`uint`, `ulong`), `checked`, `unsafe`, `goto` et étiquettes,
motifs relationnels (`> 0`), filtres d'exception (`when`), `using` de ressources, comparaisons de chaînes selon la
culture (`string.Compare`, `CompareTo`), expressions régulières, hasard et horloge, fichiers, entrée standard, threads,
réflexion ; deux membres dont les noms Java seraient identiques (`count` et `Count` → `NAME_CONFLICT`) ; une classe
utilisée depuis un autre espace de noms sans être dans son propre fichier (vers Java seulement) ; une expression
constante qui déborde (CS0220) ou une division par la constante zéro (CS0020), refusées comme `csc` les refuse.

Vers Python, le même sous-ensemble devient des classes Python qui gardent les noms de C# (`Total`, `Add` ; un nom que
Python réserve prend un `_` final) ; les fonctions copiées dans chaque module gardent les règles de .NET 10 : celles
que C# partage avec Java (`int` et `long` sur 32 et 64 bits, division tronquée, conversions, chaînes en unités UTF-16)
par les fonctions `_j_` de Java → Python, et ce que .NET définit par les fonctions `_n_` de `dnrt.py`, réponse Python
de la classe `dotnet.DotNet` : affichage des nombres (`1E+17`, `0.30000000000000004`, `True`), formats standard et
alignements, `int.Parse`/`double.Parse`/`bool.Parse`, `Convert`, `Math.Round` et ses modes, `int.MinValue / -1`,
méthodes de `string`, `char` (catégories Unicode de .NET 10, Unicode 16), `StringBuilder` et `List<T>` avec les
exceptions et les messages de .NET, console en UTF-8 (une moitié de paire isolée devient U+FFFD), exception non gérée
→ `Unhandled exception. …` et code 134, débordement de pile → code 134. `dnrt.py` a été comparé au `dotnet` de la
machine sur 1 977 opérations pendant sa mise au point ; les tests le comparent à chaque validation sur 1 532
nombres (doubles et floats tirés au hasard, formats, analyses) et 28 opérations sur les chaînes, listes et caractères :
aucune différence. Une
méthode récursive porte la limite de récursion de Python à 250 000 appels (`RECURSION_DEPTH`). Toute classe d'un
fichier peut servir depuis un autre espace de noms : un module Python les exporte toutes.

## 🛡️ Sandbox et validation

- 🐧 **Linux x86-64 uniquement** : Bubblewrap, espaces de noms, filtre seccomp, limites cgroup relues dans le noyau,
  auto-test d'isolation avant chaque usage. **Ailleurs, l'exécution est refusée.**
- 🚫 Sans réseau, sans accès à vos fichiers ; chaque exécution part d'une copie.
- 🔁 Chaque exécution est répétée pour repérer les résultats variables (horloge, hasard).
- 📄 Rapport de conformité en JSON et Markdown, joint aux exports. Il ne conclut jamais à l'équivalence.

Voir [la sandbox](docs/architecture/security.md) et [SECURITY.md](SECURITY.md).

## 🤖 Assistance IA facultative

Désactivée par défaut. Un modèle **local** Ollama peut proposer du code pour les éléments bloqués d'un projet
(Python → TypeScript et TypeScript → Python uniquement pour l'instant). Chaque proposition est contrôlée (noms, dépendances, syntaxe,
compilation, tests, comportement), puis vous l'acceptez ou la refusez. Aucun envoi distant sans confirmation
explicite ; les secrets sont masqués. L'IA ne remplace jamais l'analyseur, l'IR, les générateurs, les validateurs ni
les tests. Voir [l'assistance IA](docs/architecture/ai.md).

## 📦 Installation sous Debian (paquet .deb)

Le paquet `codetranslator_<version>_amd64.deb` est joint aux
[releases](https://github.com/jeanpierrenouhailler-dot/codetranslator/releases) (dernière : **0.24.1**, avec `SHA256SUMS`) et à la
publication [`codetranslator` de swinux-Linux](https://github.com/nouhailler/swinux-Linux/releases/tag/codetranslator).
Il demande **Node.js >= 22.18**, plus récent que celui de Debian 13 : installez-le d'abord, par exemple depuis NodeSource.

```bash
sha256sum -c SHA256SUMS
```

```bash
sudo apt install ./codetranslator_0.24.1_amd64.deb
```

> [!TIP]
> ⬆️ **Mise à jour depuis une préversion précédente (0.24.0, 0.23.0, 0.22.0…)** : arrêtez d'abord le serveur en marche (`codetranslator stop`), sinon il
> garde l'ancien code ; `sudo apt install` remplace ensuite la version installée. Vos projets sont conservés.

Lancez ensuite CodeTranslator depuis le menu des applications, ou dans un terminal :

| Commande | Effet |
| --- | --- |
| ▶️ `codetranslator` | Démarre le serveur local si besoin et ouvre `http://localhost:3210` dans le navigateur. |
| ⏹️ `codetranslator stop` | Arrête le serveur. Fermer l'onglet ne l'arrête pas. |
| ℹ️ `codetranslator status` | Dit s'il est en marche. |
| 🖥️ `codetranslator serve` | Le lance dans le terminal, pour voir ses messages. |

- ⚙️ Réglages : `~/.config/codetranslator/env`, une ligne `NOM=valeur` par variable, par exemple `PORT=3300`.
- 💾 Données : `~/.local/share/codetranslator`. `sudo apt remove codetranslator` ne les supprime pas.
- 🔄 Mise à jour : arrêtez le serveur (`codetranslator stop`) avant d'installer la nouvelle version. Paramètres › Version dit si une
  version plus récente est publiée sur [swinux-Linux](https://github.com/nouhailler/swinux-Linux/releases) (à la demande, ou une fois par
  jour si vous l'activez) ; l'application ne télécharge ni n'installe rien elle-même.
- 🌐 L'éditeur de code et les polices sont chargés depuis Internet ; sans réseau, une zone de texte simple remplace l'éditeur.
- 🧰 Le paquet 0.24.1 contient les dix-huit sens, ceux de 0.22.0, vérifiés depuis le paquet déballé avant la publication de 0.22.0. Chacun demande les outils de ses
  deux langages, que le paquet ne fournit pas : JDK 21 (Java, Kotlin), `g++` et `gcc` (C, C++), `rustc` (Rust, par
  rustup), `ruby`, `perl`, `php` (paquet `php-cli`), `Rscript` (paquet `r-base-core`), `octave-cli` (paquet `octave`), `kotlinc` et le SDK .NET 10 (paquet `dotnet-sdk-10.0` du dépôt de Microsoft). Ils sont
  cherchés dans les dossiers du système, puis dans `~/.cargo/bin` et `~/.local/bin` ; `kotlinc` aussi dans
  `~/.local/opt/kotlinc`. Le SDK .NET (C#) est cherché dans `/usr/share/dotnet`. Sans eux, la traduction reste
  possible mais n'est pas vérifiée, et le résultat le dit.

## 🌀 Installation depuis les sources (curl)

Sans paquet ni droits d'administrateur, une commande installe la dernière version publiée depuis ses sources :

```bash
curl -fsSL https://raw.githubusercontent.com/jeanpierrenouhailler-dot/codetranslator/main/install.sh | sh
```

Pour lire le script avant de l'exécuter :

```bash
curl -fsSL https://raw.githubusercontent.com/jeanpierrenouhailler-dot/codetranslator/main/install.sh -o install.sh
```

```bash
sh install.sh
```

[`install.sh`](install.sh) demande **Node.js >= 22.18**, **Python >= 3.11**, `curl` et `tar`. Il télécharge l'archive du tag
publié (`v0.24.1`), lance `npm ci` (versions exactes de `package-lock.json`) et `npm run build`, installe l'application dans
`~/.local/opt/codetranslator/app` et la commande `codetranslator` dans `~/.local/bin` (`codetranslator`, `stop`, `status`,
`serve`, comme le paquet, mais sans service systemd). Réglages et données sont ceux du paquet : `~/.config/codetranslator/env`,
`~/.local/share/codetranslator`. Variables facultatives : `CODETRANSLATOR_VERSION`, `CODETRANSLATOR_HOME`, `CODETRANSLATOR_BIN`.

| Système | État |
| --- | --- |
| 🐧 Linux x86-64 | ✅ Essayé sous Debian 13 : installation, traduction validée par `tsc` dans la sandbox Bubblewrap, arrêt. |
| 🍎 macOS | 🧪 Pas encore essayé. Bubblewrap n'existe que sous Linux : sans sandbox, les traductions ne sont pas vérifiées, et le résultat le dit. |
| 🪟 Windows | ⛔ Pas encore pris en charge : le script s'arrête. WSL 2 est une piste, non essayée. |

Si le paquet Debian est installé, le script s'arrête : mettez à jour par `apt`. Désinstallation : `codetranslator stop`, puis
supprimez `~/.local/opt/codetranslator` et `~/.local/bin/codetranslator` (vos projets restent).

## 🌐 Site public (Cloudflare Pages)

L'accueil de l'application existe aussi en **site statique**, à publier sur un hébergeur comme Cloudflare Pages : la
même page, sans serveur local derrière elle.

- 📊 Les sens de traduction viennent de [`src/site/snapshot.json`](src/site/snapshot.json), relevé dans le moteur par
  `python3 scripts/site_snapshot.py`. Un test vérifie qu'il correspond toujours au moteur et à la version publiée.
- 📥 Les boutons qui ouvriraient un écran de l'application mènent à l'installation ; le site n'appelle aucune API.
- 🏗️ Construction : `npm run build:site` écrit le site dans `dist/site/` (entrée [`site.html`](site.html), code dans
  [`src/site/`](src/site)).

| ☁️ Réglage Cloudflare Pages | Valeur |
| --- | --- |
| Framework preset | `None` |
| Build command | `npm run build:site` |
| Build output directory | `dist/site` |
| Root directory | vide |
| Node.js | lu dans [`.nvmrc`](.nvmrc) (22.24.0) ; sinon, variable `NODE_VERSION` = `22.24.0` |

## 🧑‍💻 Développement

### Prérequis

| Outil | Rôle | Version essayée |
| --- | --- | --- |
| Node.js | Serveur, interface, `tsc` | 22.24 (>= 22.18 requis, voir `.nvmrc`) |
| Python | Moteur (bibliothèque standard seule) | 3.13.5 |
| Bubblewrap | Sandbox | 0.12.0 |
| OpenJDK | Sens Python → Java, Java → Kotlin et C# → Java | 21.0.13 |
| g++ | Sens Python → C++ | 14.2 |
| rustc | Sens Python → Rust (1.77 ou plus récent) | 1.100.1 (rustup) |
| gcc, rustc | Sens C → Rust (gcc avec `-fsanitize=address,undefined`) | 14.2, 1.100.1 (rustup) |
| g++, rustc | Sens C++ → Rust (g++ avec les sanitizers et `-D_GLIBCXX_ASSERTIONS`) | 14.2, 1.100.1 |
| ruby | Sens Ruby → Python (lancé avec `--disable-gems`) | 3.3.14 |
| perl | Sens Perl → Python (modules du cœur seulement : `JSON::PP`, `List::Util`, `POSIX`) | 5.40.1 |
| php | Sens PHP → Python (paquet `php-cli`, lancé avec `-n` : extensions du cœur seulement, sans `php.ini`) | 8.4.29 |
| Rscript | Sens R → Python (paquet `r-base-core` sans les recommandés ; paquets de base seulement, lancé avec `--vanilla`, `LANG=C.UTF-8`, `LC_COLLATE=C`, `LANGUAGE=en`) | 4.5.0 |
| octave-cli | Sens MATLAB → Python (paquet `octave` sans les recommandés ; lancé avec `--norc --quiet --no-history`, dans la sandbox avec ses bibliothèques BLAS et LAPACK) | 9.4.0 |
| SDK .NET | Sens C# → Java et C# → Python (paquet `dotnet-sdk-10.0` du dépôt de Microsoft, dans `/usr/share/dotnet` ; `csc` de Roslyn lancé directement, puis `dotnet` ; télémétrie coupée par `DOTNET_CLI_TELEMETRY_OPTOUT=1`, culture invariante, messages en anglais) | 10.0.405 (runtime 10.0.16) |
| kotlinc | Sens Java → Kotlin (compilateur lancé par le `java` du système ; cherché dans `PATH`, `~/.local/opt/kotlinc`, `/usr/local/lib/kotlinc`, `/opt/kotlinc` ou `CODETRANSLATOR_KOTLIN_HOME`) | 2.5.0 |
| ruff, mypy | Contrôles de `npm run validate` | 0.8.6, 2.5.0 (`uv tool install`) |

> [!NOTE]
> Sans JDK, g++, gcc, rustc, ruby, perl, php, Rscript, octave-cli, kotlinc ou SDK .NET, le sens concerné ne peut pas être vérifié : le résultat le
> dit, il n'est jamais présenté comme vérifié. `rustc` installé par rustup est trouvé dans `~/.rustup`.

### Commandes

```bash
# Dépendances, aux versions exactes de package-lock.json
npm ci

# Serveur de développement Web + API SQLite : http://localhost:3000, accessible depuis cette machine seulement
npm run dev

# ✅ Validation complète avant un commit : tous les contrôles en parallèle (environ 7 minutes).
# Il n'y a pas de CI distante. ruff et mypy en font partie s'ils sont installés :
#   uv tool install ruff==0.8.6 && uv tool install mypy==2.5.0
npm run validate

# Paquet Debian amd64, construit puis testé : release/codetranslator_<version>_amd64.deb
npm run build:deb

# Vérification TypeScript
npm run lint

# Build frontend
npm run build

# Site public (accueil seul, statique) : dist/site/, après python3 scripts/site_snapshot.py si le moteur a changé
npm run build:site

# Tests automatisés Python
npm run test:python

# Tests de sécurité du serveur local (adresse, jeton, origines, fichiers servis)
npm run test:server

# Tests de l'interface (logique des écrans, confrontée à la matrice réelle du moteur)
npm run test:frontend

# Suite de conformité : dix-huit sens, 2095 cas, projets traduits en parallèle (environ 6 min, sandbox requise)
# --write enregistre les résultats ; obligatoire après tout changement du moteur, des langages ou du catalogue
python3 -m engine.conformance.suite
python3 -m engine.conformance.suite --write

# Mesures de performance
python3 scripts/benchmark_engine.py

# API FastAPI de référence (si FastAPI et Uvicorn sont installés)
uvicorn backend.api.main:app --reload --port 8000
```

`npm run validate` rend un verdict : **VALIDÉ** (tout a tourné et réussi), **INCOMPLET** (des tests ont été ignorés)
ou **ÉCHEC**. Dernier verdict : VALIDÉ, 472 tests (dont 32 de l'interface), aucun ignoré, conformité 2095/2095 (Debian 13).

## 🗂️ Architecture du monorepo

```text
├── src/                 🖥️  Interface React + TypeScript + Tailwind v4 + Monaco
├── server.ts            🚪 Serveur Express + node:sqlite (/api/v1), appelle le moteur Python
├── engine/              ⚙️  Moteur Python sans dépendance frontend ni IA
│   ├── ir/              │   IR versionnée v0.3.0
│   ├── explain/         │   correspondances source → cible (contrat translation-mapping)
│   ├── analysis/        │   analyse, graphe de dépendances
│   ├── project/         │   import, traduction, export de projets
│   ├── validation/      │   règles d'équivalence sémantique
│   └── conformance/     │   suite de conformité, catalogues, harnais (Python, Node, Java/Kotlin, C++, natif C/C++/Rust, Ruby, Perl, PHP, R, MATLAB, C#)
├── languages/           🔤 Connecteurs : python, typescript, javascript, java (cible et source), cpp (cible et source), c, rust, ruby, perl, php, r, matlab, csharp, kotlin, demo-exp
├── sandbox/             🛡️  Bubblewrap, seccomp, cgroups, politiques par langage
├── ai/                  🤖 Assistance IA facultative : fournisseurs, protection des données, contrôles
├── backend/             🐍 Référence FastAPI + SQLite
├── apps/desktop/        🪟 Squelette Tauri 2 (ni construit ni testé)
├── deb/                 📦 Lanceur, service et entrée de menu du paquet Debian
├── shared/schemas/      📐 Schémas JSON versionnés
├── examples/projects/   🧪 Cinq projets de démonstration multi-fichiers
├── tests/               ✅ Tests unitaires, sécurité, IR, connecteurs, sandbox, conformité, interface (tests/frontend)
├── scripts/             🔧 validate.py, build_deb.py, benchmark_engine.py
└── docs/                📚 Architecture, audits, ADR, feuille de route
```

Chaque langage implémente `LanguageAdapter` (`languages/base.py`). Le moteur Python est la source de vérité unique :
le serveur Express l'appelle (`python3 -m engine.cli`), comme la référence FastAPI.

## 🔐 Accès au serveur

Le serveur écoute sur `127.0.0.1` : il n'est accessible que depuis cette machine, et refuse les autres sites (en-têtes
`Host` et `Origin`).

| Variable | Effet |
| --- | --- |
| `CODETRANSLATOR_HOST` | Adresse d'écoute. Une adresse non locale (`0.0.0.0`, adresse du réseau) exige un jeton. |
| `CODETRANSLATOR_ACCESS_TOKEN` | Jeton d'accès (24 à 200 caractères `A-Z a-z 0-9 . _ ~ -`). Sans lui, un jeton aléatoire est affiché au démarrage. |
| `CODETRANSLATOR_REQUIRE_SANDBOX=1` | Sans sandbox, ne lance pas les compilateurs (`tsc`, `javac`, `g++`, `rustc`, `kotlinc`) sur la machine : la compilation reste « non vérifiée ». |

Même avec le jeton, l'import d'un dossier local et l'exécution restent réservés à la machine elle-même. Voir
[SECURITY.md](SECURITY.md) et [l'audit de sécurité](docs/audit/phase-4.1-security.md).

## 📚 Documentation

| Sujet | Document |
| --- | --- |
| 🏗️ Vue d'ensemble | [docs/architecture/overview.md](docs/architecture/overview.md) |
| 🔤 Connecteurs de langages | [docs/architecture/language-adapters.md](docs/architecture/language-adapters.md) |
| 📐 IR | [docs/architecture/ir.md](docs/architecture/ir.md) |
| 📁 Projets | [docs/architecture/projects.md](docs/architecture/projects.md) |
| 🛡️ Sandbox | [docs/architecture/security.md](docs/architecture/security.md) |
| 🤖 IA | [docs/architecture/ai.md](docs/architecture/ai.md) |
| 🌐 API | [docs/architecture/api.md](docs/architecture/api.md) |
| 🔎 Audit Phase 4.1 | [audit](docs/audit/phase-4.1-audit.md) · [conformité](docs/audit/phase-4.1-conformance.md) · [sécurité](docs/audit/phase-4.1-security.md) · [performances](docs/audit/phase-4.1-performance.md) |
| 🧭 Décisions | [docs/decisions/](docs/decisions/) (ADR 001 à 005) |
| 📌 État et reste à faire | [CONTEXT.md](CONTEXT.md) |

## 🗺️ Feuille de route

| Phase | État |
| :--- | :--- |
| 0 · Fondations (IR, contrats, SQLite, API, interface) | ✅ terminée |
| 1 · Moteur réel Python ↔ TypeScript | ✅ terminée |
| 2 · Projets multi-fichiers | ✅ terminée |
| 3 · Sandbox et validation comportementale | ✅ terminée |
| 4 · Assistance IA facultative | ✅ terminée |
| 4.1 · Consolidation, conformité, paquet Debian, préversion 0.5.1 | ✅ terminée, validée sous réserve |
| 5 · Tous les couples de langages que la machine permet, un à la fois | 🚧 en cours |

**Phase 5** — un couple à la fois, chacun avec son catalogue de conformité :

| Couple | Version | État |
| --- | --- | --- |
| 🐍 Python → 🟨 JavaScript | 0.6.0 | ✅ fait |
| 🐍 Python → ☕ Java | 0.7.0 | ✅ fait |
| 🐍 Python → ⚙️ C++ | 0.8.0 | ✅ fait |
| 🟨 JavaScript → 🟦 TypeScript | 0.9.0 | ✅ fait |
| 🔧 C → 🦀 Rust | 0.10.0 | ✅ fait |
| ⚙️ C++ → 🦀 Rust | 0.11.0 | ✅ fait |
| 💎 Ruby → 🐍 Python | 0.12.0 | ✅ fait |
| 🐪 Perl → 🐍 Python | 0.13.0 | ✅ fait |
| ☕ Java → 🟣 Kotlin | 0.14.0 | ✅ fait (`kotlinc` 2.5.0 installé dans `~/.local/opt`) |
| 🐘 PHP → 🐍 Python | 0.15.0 | ✅ fait (`php-cli` 8.4 installé par apt) |
| 📈 R → 🐍 Python | 0.16.0 | ✅ fait (`r-base-core` 4.5 installé par apt) |
| 🧮 MATLAB → 🐍 Python | 0.17.0 | ✅ fait (`octave` 9.4 installé par apt) |
| 🟪 C# → ☕ Java | 0.18.0 | ✅ fait (SDK .NET 10 installé depuis le dépôt de Microsoft) |
| 🐍 Python → 🦀 Rust | 0.19.0 | ✅ fait, publié en préversion avec le paquet `.deb` |
| ☕ Java → 🐍 Python | 0.20.0 | ✅ fait (aucune installation), publié avec la préversion 0.21.0 |
| 🟪 C# → 🐍 Python | 0.21.0 | ✅ fait (aucune installation), publié en préversion avec le paquet `.deb` |

### 🔜 Prochains couples

| Couple | Ce qu'il faut | État |
| --- | --- | --- |
| 🟣 Kotlin → ☕ Java | Rien à installer (`kotlinc` présent) ; premier analyseur Kotlin | 👉 proposé ensuite |
| 🟦 TypeScript → 🟨 JavaScript | Rien à installer ; retrait des types | ⏳ à faire |
| 🐍 Python → 🟣 Kotlin | Rien à installer | ⏳ à faire |
| 🐹 Go → 🦀 Rust | 📥 `golang-go` | ⏳ à faire |
| 🌙 Lua → 🐍 Python | 📥 `lua5.4` | ⏳ à faire |
| 🐦 Swift | 📥 toolchain de swift.org (hors dépôts Debian) | ⏳ à faire |

📥 = installation à autoriser d'abord. Windows 11 et macOS sont disponibles si un couple l'exige.

Détails : [docs/roadmap.md](docs/roadmap.md) et [CONTEXT.md](CONTEXT.md).

## 📄 Licence

MIT — voir [LICENSE](LICENSE).

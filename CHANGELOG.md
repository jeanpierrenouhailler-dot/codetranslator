# Changelog

## Non publié

### Ajouté
- **Tutoriel vidéo dans l'accueil** (application et site public) : section « Tutoriel vidéo » après « Comment ça marche »,
  avec les huit chapitres de la vidéo (9 min 51), chacun lançant la lecture à son début, et un lien « Ouvrir sur
  YouTube ». Jusqu'au clic, le lecteur est une affiche locale : la page ne demande rien à YouTube et l'application reste
  utilisable hors ligne. Le lecteur vient de `youtube-nocookie.com`, sans le paramètre de partage `si`. Test dans
  `landing.test.ts`.
- **Site public** : l'accueil en site statique, pour un hébergeur comme Cloudflare Pages (`npm run build:site`, sortie
  `dist/site/`, entrée `site.html`, code dans `src/site/`). Les mêmes composants que l'accueil de l'application :
  - en mode `PublicSite`, ils lisent les sens dans `src/site/snapshot.json`, relevé dans le moteur par
    `scripts/site_snapshot.py` (sens déclarés et connecteurs seulement), avec la version publiée et sa date ;
  - les boutons qui ouvriraient un écran de l'application mènent à l'installation ;
  - les sens ne sont plus des boutons, et « Voir le détail par sens » mène au README.
  Le site n'appelle aucune API (le client de l'API n'est pas dans son bundle, 293 kB contre 588 kB). En-tête avec le logo,
  GitHub, Installer et le thème (celui du système par défaut). `tests/frontend/public-site.test.ts` (7 tests) vérifie
  l'instantané contre le moteur, le bundle, les actions et le rendu.
- L'accueil de l'application est composé par `Landing.tsx`, commun aux deux ; le pied de page prend le logo.

## 0.24.1 — 2026-12-30, préversion (logo et diagnostics lisibles)

Préversion publiée avec `codetranslator_0.24.1_amd64.deb` et `SHA256SUMS` : les dix-huit sens et l'accueil de 0.24.0,
avec le logo de l'application et un correctif d'affichage (commits `33ee035` et `90e7a7e`).

### Publication
- Version 0.24.1, moteur `0.24.1-phase5` : seul le numéro change, le moteur de traduction est celui de 0.22.0.
- `install.sh` installe 0.24.1 par défaut (tag `v0.24.1`) ; l'exemple du hero est donné comme sortie du moteur 0.24.1, revérifiée par les tests.
- Conformité réécrite (la version du moteur fait partie de l'empreinte) : 2095/2095 cas conformes à l'attendu, 285,3 s.
- `npm run build:deb` : paquet de 9,8 Mo, déballé et lancé avec un dossier personnel vide : moteur `0.24.1-phase5`, sandbox disponible, un fichier par sens traduit, compilé et exécuté des deux côtés, `no_difference` dans les dix-huit sens ; `release.json` : 0.24.1, 2026-12-30 ; icône du paquet : `src/assets/logo.svg`.
- Lint, tests de l'interface (91) et du serveur (23) ; `npm run validate` complet non relancé depuis le nouvel accueil (VALIDÉ, 549 tests).
- Installation simulée par `apt-get -s` : mise à jour 0.24.0 → 0.24.1 acceptée.
- Empreinte du `.deb` (`SHA256SUMS`) : `a6542211b17b205c21ce1788c26a1ea38b56243a52016b1c944d8bdb41e10107`.
- Publié aussi sur swinux-Linux (publication `codetranslator`, le `.deb` de 0.24.0 remplacé) : la vérification des mises à jour d'une installation 0.24.0 propose 0.24.1.
- Installation curl de `v0.24.1` essayée depuis le dépôt public : moteur `0.24.1-phase5`, exemple du hero validé par `tsc` dans Bubblewrap.

### Corrigé
- Graphe d'un projet : dans le panneau latéral, les messages de diagnostic d'un module s'écrivaient une syllabe par
  ligne. Ils passent maintenant sur leur propre ligne quand la place manque. Même correctif pour la liste
  « Diagnostics du moteur » de l'espace de traduction, sur téléphone. Test : `tests/frontend/diagnostics-layout.test.ts`.

### Ajouté
- Logo de l'application (`src/assets/logo.svg`) : chevrons de code et flèches d'échange sur le dégradé indigo → violet de
  l'interface. Il sert de favicon, de marque dans la barre latérale et d'icône du paquet Debian, à la place de
  `deb/codetranslator.svg`.
- README : en-tête centré avec le logo, et une section « 📸 Aperçu » : huit captures de l'application réelle, en WebP
  dans `docs/assets/screenshots/`. On y voit l'accueil clair et sombre, une traduction Python → Rust, la comparaison
  ligne par ligne, le rapport de sandbox, le tableau de bord, le graphe d'un projet et l'accueil sur téléphone.

## 0.24.0 — 2026-12-29, préversion (nouvel accueil et installation curl)

Préversion publiée avec `codetranslator_0.24.0_amd64.deb` et `SHA256SUMS` : les dix-huit sens de 0.23.0, un nouvel accueil
et l'installation depuis les sources en une commande (commits `1dc4e3f` et `96a5f73`, version `6413cc6`).

### Publication
- Version 0.24.0, moteur `0.24.0-phase5` : seul le numéro change, le moteur de traduction est celui de 0.22.0.
- `install.sh` installe 0.24.0 par défaut (tag `v0.24.0`) ; l'exemple du hero est donné comme sortie du moteur 0.24.0, revérifiée par les tests.
- Conformité réécrite (la version du moteur fait partie de l'empreinte) : 2095/2095 cas conformes à l'attendu, 328,4 s.
- `npm run build:deb` : paquet de 9,8 Mo, déballé et lancé avec un dossier personnel vide : moteur `0.24.0-phase5`, sandbox disponible, un fichier par sens traduit, compilé et exécuté des deux côtés, `no_difference` dans les dix-huit sens ; `release.json` : 0.24.0, 2026-12-29.
- `npm run validate` complet : VALIDÉ (549 tests) sur le nouvel accueil ; ensuite, pour l'installation curl et le numéro de version, lint, tests de l'interface (89) et du serveur (23).
- Installation simulée par `apt-get -s` : mise à jour 0.23.0 → 0.24.0 acceptée.
- `SHA256SUMS` : `81170fc5dbdffa312dca59b8a26afb23acf2693c77a8b042a335fe93b9f1958d`.
- Publié aussi sur swinux-Linux (publication `codetranslator`, le `.deb` de 0.23.0 remplacé) : la vérification des mises à jour d'une installation 0.23.0 propose 0.24.0.

### Ajouté
- **Nouvel accueil**, à la place de l'ancien (même écran `home`, navigation et autres vues inchangées), dans `src/components/landing/` :
  - hero « Le code change de langage. Pas d'idée. », bouton « Essayer CodeTranslator » (ouvre la traduction) et « Découvrir comment ça marche » (défile jusqu'au fonctionnement et y place le focus) ;
  - illustration source/cible : une **vraie traduction du moteur** (`moyenne.py` → `moyenne.ts`, acceptée par `tsc --noEmit --strict`, avec l'avertissement `ZERO_DIVISION_MESSAGE`), figée dans `src/lib/landing.ts`, avec ses cinq correspondances lues dans `translation_mapping` ; un seul passage automatique, puis au choix du visiteur ; la fonction `__pyDivisor` ajoutée par le moteur s'affiche à la demande ;
  - fonctionnement en cinq étapes (horizontal si la place le permet, vertical sinon, détails techniques repliés), quatre expériences (Traduire, Comprendre, Expérimenter, Explorer) qui ouvrent chacune leur écran, trois engagements, langages, publics, open source et local-first, FAQ de sept questions, pied de page avec la version lue dans `/api/v1/updates` ;
  - langages : sens, langages et statut **lus dans la matrice du moteur** (courbes sources → cibles, un bouton par sens qui ouvre la traduction avec ce sens), avec états de chargement et « Moteur indisponible » sans chiffre de remplacement ;
  - liens officiels : dépôt, installation (README), `docs/`, licence MIT, publication swinux-Linux ;
  - apparitions au défilement une seule fois, rien en boucle ; tout est désactivé avec `prefers-reduced-motion`.
- **Installation depuis les sources en une commande** : `curl -fsSL https://raw.githubusercontent.com/jeanpierrenouhailler-dot/codetranslator/main/install.sh | sh`. `install.sh` (POSIX sh, sans droits d'administrateur) vérifie Node.js >= 22.18 et Python >= 3.11, télécharge l'archive du tag publié, lance `npm ci` et `npm run build`, installe l'application dans `~/.local/opt/codetranslator/app` et une commande `codetranslator` (`stop`, `status`, `serve`) dans `~/.local/bin`, avec les réglages et données du paquet. Essayé sous Linux x86-64 ; macOS pas encore essayé (sans Bubblewrap, traductions non vérifiées) ; Windows refusé (WSL 2, piste non essayée) ; refusé aussi si le paquet Debian est installé. Présenté sur l'accueil (section open source) avec un bouton Copier, la façon de lire le script d'abord et l'état de chaque système ; README, section « Installation depuis les sources (curl) ».
- `tests/frontend/landing.test.ts` (28 tests) : l'exemple retraduit par le moteur doit donner exactement le code affiché, ses correspondances doivent être celles du moteur ; rendu HTML de la page (esbuild + `react-dom/server`) : titres, actions et écran ouvert par chacune, liens, FAQ, états chargement et indisponible, accessibilité du balisage, couleurs liées au thème, mouvement réduit ; `install.sh` : même commande que la page, sh valide, version de `package.json` dont le tag existe, arrêt sous Windows avant tout téléchargement.

### Modifié
- `src/index.css` : classes de l'accueil (`ct-reveal`, `ct-step-link`, `ct-tok-*`, `ct-hero-glow`, `ct-grid-dots`), toutes sur les variables du thème.
- Le bundle passe de 540,6 à 587,6 kB (l'avertissement de Vite au-delà de 500 kB existait déjà).

## 0.23.0 — 2026-12-28, préversion (Paramètres : version et mises à jour)

Préversion publiée avec `codetranslator_0.23.0_amd64.deb` et `SHA256SUMS` : les dix-huit sens et l'interface de 0.22.0,
avec la section Version des paramètres et la vérification des mises à jour (commit `953ddb2`, version `d6d12cc`).

### Publication
- Version 0.23.0, moteur `0.23.0-phase5` : seul le numéro change, le moteur de traduction est celui de 0.22.0.
- Conformité réécrite (la version du moteur fait partie de l'empreinte) : 2095/2095 cas conformes à l'attendu, 293,7 s.
- `npm run build:deb` : paquet de 9,8 Mo, déballé et lancé avec un dossier personnel vide. `/api/v1/updates` y renvoie la version 0.23.0, sortie le 2026-12-28, source `package`, vérification automatique désactivée ; une traduction Python → TypeScript passe la vérification.
- **Non relancés pour cette version**, à la demande de l'utilisateur, puisque le moteur ne change pas : `npm run validate` complet (arrêté après ses premiers contrôles, tous réussis) et les dix-huit sens dans la sandbox depuis le paquet. La dernière validation complète (VALIDÉ, 526 tests) porte sur le commit `953ddb2`, avant le changement de numéro.
- Installation simulée par `apt-get -s` : mise à jour 0.22.0 → 0.23.0 acceptée.
- `SHA256SUMS` : `37919540040fc124079b3b14f15f15afd7852465c339fa301f57d93fe4a4212e`.


### Ajouté
- Paramètres › « Version » : version installée et sa **date de sortie**, date de la **dernière vérification**, bouton « Vérifier les mises à jour », dernière version publiée avec un lien vers sa publication, et commandes d'installation quand une version plus récente existe.
- Vérification automatique **une fois par jour**, **désactivée par défaut**. On l'active dans Paramètres, depuis l'ordinateur qui exécute CodeTranslator seulement (403 `LOCAL_ONLY` sinon). Le serveur regarde une minute après son démarrage, puis toutes les heures, si un jour s'est écoulé depuis la dernière vérification.
- Source des versions : les publications publiques de `github.com/nouhailler/swinux-Linux`, où chaque application a sa publication.
  - On y cherche un paquet `codetranslator_<version>_*.deb` ; les brouillons sont ignorés.
  - Une seule requête GET à `api.github.com`, avec un User-Agent générique (`CodeTranslator-update-check`), sans cookie, jeton ni donnée de l'utilisateur ou de ses projets.
  - Délai de 10 s ; hors ligne, le résultat dit « Vérification impossible » sans rien bloquer.
  - Rien n'est téléchargé ni installé.
  - Tant que CodeTranslator n'est pas publié sur swinux-Linux, le résultat dit « Pas encore publié ».
- Date de sortie : le titre daté de `CHANGELOG.md` (`## <version> — AAAA-MM-JJ`).
  - `scripts/build_deb.py` la recopie dans le paquet (`release.json`) et refuse de construire sans elle ; il vérifie aussi `/api/v1/updates` sur le paquet déballé.
  - Depuis les sources, elle est lue dans `CHANGELOG.md` ; une version sans titre daté est dite « non publiée ».
- `server/updates.ts` ; routes `GET /api/v1/updates` et `POST /api/v1/updates/check` ; réglage `update_check_automatic`. Variables de test `CODETRANSLATOR_UPDATE_URL` et `CODETRANSLATOR_UPDATE_FIRST_CHECK_MS`.
- Tests :
  - `tests/server/updates.test.ts` (8, faux `fetch`) ;
  - deux suites dans `tests/server/access.test.ts`, avec le vrai serveur et un faux GitHub local : rien n'est demandé tant que c'est désactivé ; le bouton fait une requête sans cookie ni jeton ; la vérification automatique se fait une fois par jour ;
  - `tests/frontend/updates.test.ts` (3).

### Modifié
- `/api/v1/health` : `network_calls_allowed` vaut aussi `true` quand la vérification automatique est activée.
- Validation locale : `npm run validate` VALIDÉ, 526 tests (511 + 15), aucun ignoré.

## 0.22.0 — 2026-12-27, préversion (interface : Phases UI 1 et 2)

Préversion publiée avec `codetranslator_0.22.0_amd64.deb` et `SHA256SUMS` : les dix-huit sens de 0.21.0 et la
nouvelle interface (Phases UI 1 et 2 ci-dessous). Commits `13f4b76`, `76530e1`, version `b098646`.

### Publication
- Version 0.22.0, moteur `0.22.0-phase5` ; conformité réécrite : 2095/2095 cas conformes à l'attendu.
- `npm run build:deb` : paquet de 9,8 Mo, déballé et lancé avec un dossier personnel vide (sandbox disponible) ; la route des correspondances répond ; dans chacun des dix-huit sens, un fichier est traduit, compilé et exécuté des deux côtés en sandbox : `no_difference` partout. `scripts/build_deb.py` vérifie désormais aussi `/api/v1/translation/mapping`.
- Installation simulée par `apt-get -s` : mise à jour 0.21.0 → 0.22.0 acceptée.
- `npm run validate` : VALIDÉ, 511 tests, aucun ignoré.
- `SHA256SUMS` : `261e6dd535dc77adf23acae2218a696f878497c1ec3c104c555ee467cedd8d17`.

### Phase UI 2 (commit `76530e1`) : comprendre le code, de la traduction à la découverte

Interface surtout, plus un ajout au moteur, versionné et testé : le contrat `translation-mapping` 1.0.0, pour les
correspondances source → cible que le moteur ne donnait pas. Moteur de traduction, IR, connecteurs, conformité,
sandbox, validation, IA et historique inchangés ; aucune API existante modifiée ; aucune dépendance ajoutée.

#### Ajouté
- Contrat `translation-mapping` 1.0.0 (`engine/explain/mapping.py`, schéma `shared/schemas/translation-mapping.v1.0.0.schema.json`), action `translation_mapping` de `engine.cli` et route `POST /api/v1/translation/mapping` (mêmes contrôles que l'aperçu, rien n'est écrit dans l'historique).
  - Méthode : le moteur traduit normalement, puis refait l'analyse et la génération en observant les méthodes des générateurs. Pour chaque appel qui reçoit un nœud de l'IR, il note le texte produit et le retrouve mot pour mot dans le code final, à l'intérieur de la partie trouvée pour l'appel parent.
  - Un texte trouvé une seule fois donne une correspondance **exacte**. Trouvé à plusieurs endroits distincts, il donne **multiple**. Non retrouvé alors que son parent est situé, il donne **partielle** (la partie englobante). Sinon : **indisponible**.
  - Les fragments (expressions, paramètres) ne sont gardés que s'ils sont exacts.
  - Le code observé doit être identique à la traduction, sinon aucune correspondance n'est donnée. Les générateurs sont restaurés quoi qu'il arrive.
  - Les identifiants de nœuds d'une analyse refaite sont ramenés à ceux de la traduction. C'est nécessaire parce que le front Java les numérote avec un compteur. L'appariement n'est gardé que si les deux IR sont identiques à leurs identifiants près.
  - Mesuré sur l'exemple de chacun des dix-huit sens : correspondances disponibles partout, presque toutes exactes.
    - 1 partielle en C → Rust, en C++ → Rust (le `return 0` de `main`, que Rust n'écrit pas) et en Perl → Python.
    - 1 multiple en C# → Java et en C# → Python (`Main` et l'enveloppe `main` générée).
- Espace de traduction, section « Comprendre la transformation », chargée à la demande :
  - « Ligne par ligne » : deux éditeurs Monaco en lecture seule, sélection synchronisée (clic dans la source ou dans la cible, Précédent / Suivant / Réinitialiser) et mise en évidence de l'élément, de ses parties et de ses fragments.
  - Le badge d'état reprend les états du contrat, plus « Code non encore traduit » et « Erreur de traduction ». Un clic sur une ligne sans correspondance affiche « Correspondance précise non disponible » : rien n'est relié par numéro de ligne.
  - Explication de l'élément : ce que fait ce code, ce que le moteur a fait, ce qui a changé, ce qui est conservé, pourquoi, limites et conséquences (diagnostics situés, résultat de la vérification). Chaque phrase porte sa provenance.
  - Les diagnostics situés mènent à l'élément qui les contient ; un tableau texte reprend toutes les correspondances.
- Explorateur de l'IR (`src/components/IRExplorer.tsx`, `src/lib/irTree.ts`) :
  - arbre ARIA (`tree`, flèches, Début/Fin, Entrée), enfants construits à la demande et affichés par 100 ;
  - trois niveaux : simple, structurée, experte ;
  - détails du nœud : version, identifiant, champ, emplacement source, état dans la cible, propriétés, provenance du module, JSON en vue experte ;
  - passage dans les deux sens avec la comparaison ;
  - IR vide, inconnue ou d'une autre version : dite, pas dessinée.
- Panneau « Comprendre cette partie » (`src/components/Understand.tsx`, `src/lib/understand.ts`) :
  - ouvert depuis l'explication d'un élément, un nœud de l'IR, chaque diagnostic (espace de traduction, laboratoire, projets), la grille de compatibilité (« Comprendre ce sens ») et les limitations des connecteurs (« Comprendre ces limites ») ;
  - catégories : code, transformation, diagnostic, blocage, limitation, différence de langages ;
  - chaque phrase dit sa provenance : donnée du moteur, lu dans le code produit, explication pédagogique, documentation du projet ou proposition de l'IA ; le panneau indique aussi la certitude ;
  - une solution de rechange n'est proposée que si le moteur en donne une (`hint`) ;
  - l'IA n'y produit rien ; le panneau dit si elle est désactivée, ou qu'elle n'existe que dans un projet, avec accord préalable.
- Laboratoire (`src/views/LabView.tsx`, `src/lib/lab.ts`, navigation « Atelier ») : quatorze démonstrations courtes.
  - Thèmes : variables, types, fonctions, paramètres, conditions, boucles, listes, dictionnaires, opérations, retours.
  - Sources : Python, JavaScript et C. Deux refus voulus : un dictionnaire, une classe.
  - Chaque exemple donne son objectif, un niveau indicatif, une explication et le résultat réel du moteur pour chaque cible ; les tests revérifient ce résultat.
  - On peut modifier le code, changer de cible, traduire avec le vrai moteur, comparer et restaurer l'exemple. La comparaison des comportements ne passe que par la sandbox existante, avec un appel proposé.
  - Chaque traduction du laboratoire figure dans l'historique (`laboratoire/…`).
- Projets, onglet « Dépendances » : un fichier sélectionné montre son langage, ses lignes, son statut d'analyse et de traduction et son rôle (point d'entrée, tests, cycle, inutilisé, module utilisé).
  - Il montre aussi ses imports (ligne et symboles), externes et introuvables compris, et ceux qui l'importent.
  - « Si ce fichier change » : les fichiers qui en dépendent directement, indirectement (avec le fichier par lequel) et ceux dont la relation est inconnue (un import non résolu). Le panneau précise que c'est d'après les imports seulement.
  - Il montre enfin les symboles, les diagnostics avec « Comprendre », et permet de passer d'un fichier à l'autre (`src/lib/impact.ts`, `src/components/ProjectFileInsight.tsx`).
- Parcours « Découvrir » en trois temps (Comprendre, Explorer, Approfondir), neuf étapes.
  - Nouvelles réussites : « Une transformation suivie », « Un diagnostic décortiqué », « Une expérience au laboratoire ».
  - On peut masquer ou reprendre le parcours ; une suggestion part de ce qui est déjà fait.
  - Une note « Nouvelle découverte », discrète et fermable, apparaît après une étape ; elle disparaît quand le parcours est masqué.
  - Tout reste dans le navigateur, sans points ni classement.
- Tests :
  - `tests/test_explain_mapping.py` (12) ;
  - `tests/frontend/understanding.test.ts` (26 : correspondances sur les dix-huit sens, exactes, partielles, multiples, absentes, navigation ; IR réelle, vide, inconnue, grand arbre ; provenance des explications et IA ; laboratoire confronté au moteur pour chaque cible ; absence d'`eval` et de `new Function` ; impact direct, indirect, inconnu, grand projet ; parcours) ;
  - route ajoutée à `tests/server/access.test.ts`.

#### Modifié
- `CodeSurface` : mises en évidence, position du curseur et défilement vers une ligne, tous facultatifs ; la molette fait défiler la page quand l'éditeur est au bout de son contenu.
- Statuts de fichier de projet partagés (`src/lib/fileStatus.ts`).
- Imports de `src/lib/understand.ts` avec extension `.ts`, comme le reste de `src/lib`.
- `parseProgress` ne crée les champs `hidden` et `noticed` que s'ils ont été enregistrés : un état ancien se relit à l'identique.
- Validation locale : `npm run validate` VALIDÉ, 511 tests (472 + 39), aucun ignoré, ruff et mypy sans signalement.

### Phase UI 1 (commit `13f4b76`) : un atelier visuel et pédagogique

Interface seulement : moteur, IR, connecteurs, conformité, sandbox, validation et IA inchangés ; aucune API modifiée,
aucune dépendance ajoutée (graphiques en SVG natif). Pas de nouveau numéro de version.

#### Ajouté
- Identité visuelle : palette centralisée en variables CSS (`src/index.css`, clair et sombre ; indigo pour les actions, violet pour la transformation, teal pour le succès, ambre pour les avertissements, rouge pour les vraies erreurs), une couleur par langage (`src/lib/languages.ts`), focus visible, animations réduites sous `prefers-reduced-motion`.
- Accueil : « Le code change de langage. Pas d'idée. », trois actions (traduire, explorer un projet, comprendre une traduction), schéma animé Source → Analyse → Transformation → Cible → Vérification, sens groupés par cible lus dans la matrice du moteur (plus de liste codée en dur), chaque sens ouvrant l'espace de traduction réglé.
- Tableau de bord : compteurs tirés des API (sens, conformité réussis/cas avec date, connecteurs, projets et historique) ; graphe des langages (liens pointillés pour les sens expérimentaux, sélection, connecteurs sans sens) ; grille de compatibilité sources × cibles (cas identiques, avertis = cas − identiques − bloqués, bloqués ; détail par construction, résultats périmés signalés, « Essayer ce sens ») ; anneau des sens par cible ou par source (« pas une mesure d'usage ») ; activité des 14 derniers jours tirée de l'historique, état vide sinon. Chaque graphique a un titre, une légende, des infobulles, ses états vide/chargement/erreur et un tableau équivalent.
- Espace de traduction : sélecteurs de langages visuels (un sens indisponible est barré et dit pourquoi), étapes réelles Analyse → IR → Génération → Vérification → Résultat déduites de la réponse du moteur, sans pourcentage ; explications regroupées (syntaxe, hors sous-ensemble, comportement, cible, import, types) à partir des seuls diagnostics, messages du moteur conservés et diagnostics bruts disponibles ; exemples par sens (`src/lib/samples.ts`) et exemple refusé.
- Page « Découvrir » : parcours en six étapes, « petites réussites » gardées dans le navigateur (`localStorage`, jamais envoyées), sans points ni classement ; portée de chaque sens.
- Projets en cartes ; graphe de dépendances avec zoom (boutons, Ctrl+molette, + − 0), déplacement (souris, flèches), « Tout afficher », « Taille réelle », panneau de sélection (imports, importé par) et liste des cycles.
- Historique en frise par jour, recherche (y compris par nom de langage), filtres statut / sens / origine, détails à la demande, « Rouvrir le sens ».
- État du moteur en cartes (moteur, conformité, sandbox, IA, données locales, réseau) et connecteurs ; « Détails techniques » garde toutes les informations précédentes (tableau, sandbox, matrice, limites).
- Tests `tests/frontend/ui-logic.test.ts` (32, `node --test`, `npm run test:frontend`) : logique des écrans confrontée à la matrice réelle du moteur, aux couples de `languages/registry.py` et aux totaux de `conformance.json` ; ajoutés à `npm run validate` (« tests de l'interface »).

#### Modifié
- Navigation en deux groupes (Atelier, Suivi), lien d'évitement, menu mobile fermé par Échap.
- Import de projet : cibles proposées lues dans la matrice (étaient codées en dur).
- Écrans sans débordement horizontal à 375 px (essayé en émulation).
- Validation locale : `npm run validate` VALIDÉ, 472 tests (440 + 32 de l'interface), aucun ignoré, ruff et mypy sans signalement.

## 0.21.0 — 2026-12-27, préversion (Phase 5 : C# → Python)

Préversion publiée avec `codetranslator_0.21.0_amd64.deb` et `SHA256SUMS` : elle réunit les deux sens ajoutés depuis
0.19.0 (Java → Python 0.20.0, C# → Python 0.21.0), soit **dix-huit sens** en tout.

### Publication
- `npm run build:deb` : paquet de 9,7 Mo, déballé et lancé avec un dossier personnel vide (moteur `0.21.0-phase5`, sandbox disponible) ; dans chacun des dix-huit sens, un fichier est traduit, compilé et exécuté des deux côtés en sandbox : `no_difference` partout.
- Installation simulée par `apt-get -s` : mise à jour 0.19.0 → 0.21.0 acceptée, dépendances inchangées.
- `SHA256SUMS` : `f28c43ae8353b7f12a7709c44eb61174f8fc7060a671fa51b3d2ea4bf6639945`.


### Ajouté
- C# → Python, pour un fichier ou un projet, sans installation : le front C# de C# → Java est réutilisé. Générateur `languages/python/from_csharp.py` (`CSharpPythonGenerator`, sous-classe de `JavaPythonGenerator`), choisi par le connecteur Python quand l'IR vient de C#. Les noms de C# sont gardés (`Total`, `Add`, `Main`) ; un nom que Python réserve prend un `_` final.
- Module `languages/python/dnrt.py` : les règles de .NET 10 en Python (préfixe `_n_`), copiées avec celles de `jrt.py` que C# partage avec Java (entiers sur 32 et 64 bits, division tronquée, conversions, chaînes en unités UTF-16), seulement les définitions utilisées : affichage des doubles et des floats (forme la plus courte, `1E+17`, `0.30000000000000004`, `True`), formats standard (`F`, `N`, `P`, `E`, `D`, `X`, `G`, `R`) et alignements des chaînes interpolées et de `string.Format`, `int.Parse`/`long.Parse`/`double.Parse`/`bool.Parse`, `Convert`, `Math.Round` et `MidpointRounding`, `int.MinValue / -1` → `OverflowException`, méthodes de `string`, de `char` (catégories et casse invariantes de .NET 10, Unicode 16, alors que Python 3.13 suit Unicode 15.1), `StringBuilder`, `List<T>`, `Array.Sort`, exceptions de .NET avec leurs noms et leurs messages (`ParamName` compris), exception non gérée → `Unhandled exception. Espace.Type: message` et code 134, débordement de pile → `Stack overflow.` et code 134. Mis au point contre le `dotnet` de la machine sur 1 977 opérations : aucune différence.
- Classes : comme Java → Python (attributs de classe, `@staticmethod`, surcharges par arité) ; `Main` → `_n_run(Classe.Main, …)` ; un objet sans `ToString` s'écrit avec son nom qualifié, comme en .NET. Méthode récursive : limite de récursion portée à 250 000 appels (la pile de .NET en tient environ 260 000 pour une petite méthode), avertissement `RECURSION_DEPTH`.
- Projets : chemins `Espace/Classe.py`, `run.py` (`python run.py Program`, lancé depuis `dotnet run (Program.cs)`), `run_tests.py`, `pyproject.toml` ; dépendances `("csharp", "python")` démontrées. Toute classe d'un fichier peut servir depuis un autre espace de noms : la règle de Java (une classe publique par fichier) ne s'applique pas vers Python (`CsPythonLowerer`).
- Sandbox : mode C# du harnais Python (plan `csharp`) : mode Java, plus les noms et messages des exceptions de .NET, débordement de pile → code 134.
- Suite de conformité : sens `csharp->python` = `csharp_to_java.txt` + `csharp_to_python.txt` (10 cas propres à Python : noms réservés, chaînes UTF-16, textes des nombres, messages des exceptions, récursion profonde, accolades et guillemets, initialisation statique, `ToString` par défaut avec espace de noms, débordement de pile, classes secondaires d'un autre espace de noms) : 100 cas (69 identiques attendus, 2 avertis, 29 bloqués ; 707 exécutions comparées, toutes identiques). 2095 cas en tout, conformes à l'attendu ; les autres sens n'ont pas changé.
- Validation locale : `npm run validate` VALIDÉ, 440 tests, aucun ignoré, ruff et mypy sans signalement.
- Interface : cible « Python (depuis TypeScript, Ruby, Perl, PHP, R, MATLAB, Java ou C#) » pour une source C#, bouton d'exemple C# → Python, ligne C# → Python sur l'accueil ; projets C# vers Java ou Python.
- Tests `tests/test_phase5_csharp_to_python.py` (21) : exemple et programmes exécutés par `dotnet` et par Python (sortie et code), `dnrt` comparé à .NET sur 1 532 nombres (doubles et floats tirés au hasard, formats, analyses) et 28 opérations de chaînes, listes et caractères, noms, refus, récursion, projet (espaces de noms, `run.py`), sandbox, catalogue.
- README : exemple C# → Python (code, Python produit, sortie commune), section « Depuis C# 12 » complétée, matrice et feuille de route.

### Modifié
- `JavaPythonGenerator` : points d'extension `RUNTIME_FILES`, `RUNTIME_TITLE`, `RECURSION_LIMIT`, `recursion_warning`, `caught` (sortie de Java → Python inchangée) ; `runtime_code` lit plusieurs fichiers de runtime.
- Front C# : `parse_csharp_project(…, target)` et `CSharpAdapter.parse_project_to_ir(…, target)` choisissent les règles de la cible ; un fichier traduit seul garde celles de Java.
- Paquet Debian : exemple C# → Python ajouté aux vérifications de `npm run build:deb`, description à dix-huit sens (construit et vérifié pour la préversion, voir « Publication »).
- Moteur `0.21.0-phase5`.

### Corrigé
- Projets traduits vers Python (tous les sens) : `run.py` laissait le nom du point d'entrée dans `sys.argv`, que le programme voyait comme son premier argument ; il est retiré avant de lancer le module.
- Harnais C# : la sortie capturée passe par UTF-8 comme sur une vraie console (une moitié de paire de substitution isolée devient U+FFFD) ; avant, le rapport de la suite ne pouvait pas s'écrire.
- Essai dans l'application (avant commit) : un projet `Geo/Compte.cs` + `Program.cs` était refusé par la règle des espaces de noms propre à Java ; ajouté au catalogue (`secondary_classes`).

## 0.20.0 — 2026-12-27, commitée (`c8b29e3`), publiée avec la préversion 0.21.0 (Phase 5 : Java → Python)

### Ajouté
- Java → Python, pour un fichier ou un projet, sans installation : le front Java de Java → Kotlin (`languages/java/source/`) est réutilisé tel quel. Générateur `languages/python/from_java.py` (`JavaPythonGenerator`), choisi par le connecteur Python quand l'IR vient de Java.
- Module `languages/python/jrt.py` : les règles de Java 21 en Python, copiées dans chaque module traduit (seulement les définitions utilisées, comme `rbrt.py` pour Ruby) : `int`/`long`/`short`/`byte` ramenés à leur taille (`_j_int`, `_j_long`…), division et reste tronqués avec `/ by zero`, décalages sur 5 ou 6 bits, `>>>`, `Math.*Exact` (`integer overflow`), `float` arrondi à 32 bits (`_j_f32`), conversions saturées (`(int) 1e20`), `Double.toString` et `Float.toString` (chiffres les plus courts de Java, notation `1.0E7`), `String.format`/`printf` (locale C, celle de la sandbox : `%d %x %o %f %e %s %c %b`, largeur, `-`, `0`, `+`, `,`), `Integer.parseInt`/`Double.parseDouble` avec leurs messages, chaînes en unités UTF-16 (une paire de substitution reste deux caractères, comme en Java, et redevient un caractère à l'affichage), `hashCode`, `compareTo`, `split` (vides de fin retirés), `trim`, `Character.*`, `StringBuilder`, tableaux (`_j_ix` : `Index 3 out of bounds for length 3`), `Arrays.*`, listes (`ArrayList` → `list`, `List.of` → tuple non modifiable, `Arrays.asList` de taille fixe, `Collections.*`), et les exceptions de Java (`ArithmeticException`, `NumberFormatException`… ; `Exception` et `AssertionError` s'appellent `JavaException` et `JavaAssertionError` dans le code, leur nom de classe reste celui de Java ; `toString` → `java.lang.X: message`), partagées par tous les modules d'un programme.
- Classes : chaque classe Java devient une classe Python ; membres statiques → attributs de classe et `@staticmethod` (`Classe.membre` partout) ; champs initialisés dans les constructeurs ; surcharges (méthodes et constructeurs) → une méthode qui choisit selon le nombre d'arguments (`f_1`, `f_2`, `_init_0`…) ; `this(...)` et `super(message)` ; exceptions du projet avec leur nom qualifié pour `toString`. Un champ `private` du nom d'une méthode de sa classe devient `nom_` ; visible d'ailleurs, il est refusé (`NAME_CONFLICT`). Noms réservés de Python (`def`, `print`, `len`, `self`…) suivis de `_`.
- Instructions : `switch` → `match` (ou `if`/`elif`), expression `switch` → expressions conditionnelles, `break`/`continue` étiquetés → drapeaux, `do … while` → `while True`, `for` à la C → `range` ou `while` (mise à jour rejouée avant chaque `continue`), `++`/`--` et affectations composées dans les expressions (`:=`, `_j_bump_item`), ordre d'évaluation de Java dans `a[i] = …` (index avant la valeur, bornes vérifiées après), concaténation en f-strings, `main(String[] args)` → bloc `__main__` (`_j_main` : exception non rattrapée → `Exception in thread "main" …` sur la sortie d'erreur, code 1), `System.exit`. Méthode récursive : limite de récursion de Python portée à 100 000 appels (la pile de la JVM de la sandbox en tient environ 98 000), avertissement `RECURSION_DEPTH`. Imports circulaires (classes qui s'appellent l'une l'autre) placés après les définitions.
- Refusés en plus de ce que refuse le front Java : `String.format` dont le format n'est pas constant ou que Java refuserait (`%d` d'un double, argument manquant), motif de `split` que Python ne lit pas comme Java.
- Projets : dossiers des paquets avec `__init__.py`, `run.py` (`python run.py app/Main`, lancé depuis `javac -d out … && java -cp out app.Main`), `run_tests.py` (méthodes `test…` de la classe), `pyproject.toml` ; dépendances `("java", "python")` démontrées.
- Sandbox : mode Java du harnais Python (plan `raw_names`) : fonction cherchée dans la classe nommée par le plan, arguments en unités UTF-16 et entiers convertis pour un paramètre `double`, `RecursionError` → `StackOverflowError`, listes de taille fixe encodées comme des tableaux, tests = méthodes statiques `test…` triées comme `Harness.java`.
- Suite de conformité : sens `java->python` = `java_to_kotlin.txt` + `java_to_python.txt` (14 cas propres à Python : noms réservés, entiers aux limites, `float` cumulés, UTF-16, accolades et guillemets dans une concaténation, sauts étiquetés, effets de bord dans les indices, champ statique calculé, multi-`catch`, surcharges de constructeurs, classes mutuelles entre fichiers, exception d'un autre fichier, champ du nom d'une méthode) : 131 cas (89 identiques attendus, 42 bloqués).
- Interface : cible « Python (depuis TypeScript, Ruby, Perl, PHP, R, MATLAB ou Java) » pour une source Java, exemple Java → Python, ligne Java → Python sur l'accueil ; projets Java vers Python.
- Tests `tests/test_phase5_java_to_python.py` (19) : exemple et programme « bibliothèque » (analyses, tableaux, chaînes, listes, `StringBuilder`, `Math`, formats, affichage des nombres, avec les messages des exceptions) exécutés par `java` et par Python, programme aléatoire de 600 lignes (promotions, débordements, conversions) identique à Java, surcharges, noms, refus, récursion, helpers de `jrt` contre les valeurs mesurées sur Java 21, projet (paquets, `run.py`), sandbox, catalogue.
- README : exemple Java → Python (code, Python produit, sortie commune), section « Depuis Java 21 » complétée, matrice et feuille de route.

### Modifié
- `tests/test_phase5_java_to_kotlin.py` et `tests/test_phase5_java.py` : Java → Python n'est plus « indisponible » (les tests vérifient maintenant Java → Rust et Java → TypeScript).
- Paquet Debian : exemple Java → Python ajouté aux vérifications de `npm run build:deb`, description à dix-sept sens (paquet pas encore construit en 0.20.0).
- Moteur `0.20.0-phase5`.

### Corrigé (avant commit)
- Essai dans l'application : une classe avec un champ statique `ouverts` et une méthode `ouverts()` (permis en Java) donnait une classe Python où la méthode remplaçait le champ : le programme s'arrêtait. Le champ `private` est maintenant renommé ; ajouté au catalogue (`field_named_like_a_method`, `public_field_named_like_a_method_refused`).

## 0.19.0 — 2026-12-26, préversion (Phase 5 : Python → Rust)

Préversion publiée avec `codetranslator_0.19.0_amd64.deb` et `SHA256SUMS` : première préversion depuis 0.14.0, elle
réunit les cinq sens ajoutés depuis (PHP → Python 0.15.0, R → Python 0.16.0, MATLAB → Python 0.17.0, C# → Java 0.18.0,
Python → Rust 0.19.0), soit **seize sens** en tout.

### Publication
- `npm run build:deb` : paquet de 9,7 Mo, déballé et lancé avec un dossier personnel vide (moteur `0.19.0-phase5`, sandbox disponible) ; dans chacun des seize sens, un fichier est traduit, compilé et exécuté des deux côtés en sandbox : `no_difference` partout.
- Installation simulée par `apt-get -s` : mise à jour 0.14.0 → 0.19.0 acceptée, dépendances inchangées (`nodejs >= 22.18`, `python3 >= 3.11`, `bubblewrap`, `systemd`, `util-linux`, `xdg-utils`), outils des langages en `Suggests`.
- README : badge et section Installation à 0.19.0 (vérification `sha256sum -c SHA256SUMS`, mise à jour depuis 0.14.0), tableau des prochains couples.


### Ajouté
- Python → Rust, pour un fichier ou un projet, sans installation (rustc était déjà là pour C → Rust). Générateur `languages/rust/from_python.py` (`PythonRustGenerator`), choisi par le connecteur Rust quand l'IR vient de Python ; il réutilise le front Python et les règles du générateur C++ (exceptions, analyse des chemins de retour), sans les copier.
- Module Rust `pyrt` (`languages/rust/pyrt.py`), qui reproduit les règles de Python avec les messages de CPython 3.13, comme le `pyrt` de C++ dont il reprend les tables Unicode : exceptions (`pyrt::Exception`, nom, message et hiérarchie de Python), `pyrt::Result<T>`, listes partagées (`pyrt::List<T>` = `Rc<RefCell<Vec<T>>>`, index négatifs, `IndexError`), division, `//` et `%` arrondis vers le bas (entiers et flottants), puissance, `range`, longueur et index en points de code, véracité, égalité, `str`/`repr`/`print` (flottants au plus court, comme Python), `int()`/`float()` (chiffres Unicode, espaces, `_`), `round()` au pair, `sqrt`/`floor`/`ceil` avec leurs exceptions, `min`/`max`. Un fichier traduit seul emporte les blocs qu'il utilise (`pub mod pyrt { … }`) ; un projet les partage dans `src/pyrt.rs`.
- Exceptions comme valeurs : chaque fonction rend un `pyrt::Result`, propagé par `?` ; un bloc `try` est une fermeture appelée sur place, `except` un `match` sur le type (avec la hiérarchie : `except LookupError` intercepte `KeyError`), `finally` s'exécute après ; `return`, `break` et `continue` sortent du bloc par `pyrt::Flow` (un `return` dans `finally` compris, comme en Python). Exception non rattrapée → `Traceback (most recent call last):` puis `Type: message` sur la sortie d'erreur et code 1 (`pyrt::run_program`).
- Types : `int` → `i64` (débordement = arrêt du programme, aussi en release : `overflow-checks = true` ; avertissement `INTEGER_PRECISION`), `float` → `f64`, `str` → `String`, `bool`, `list[T]` → `pyrt::List<T>`, `None` implicite → `Option<T>`. Mots-clés de Rust écrits `r#nom` ; `self`, `Self`, `super`, `crate`, `_` et les noms du code généré (`pyrt`, `run_main`, `Ok`, `Err`, `Some`, `None`) refusés (`RESERVED_NAME`).
- Variables de module littérales → constantes Rust (`pub const`, `&str` pour un texte) ; une variable locale qui porterait le nom d'une constante est refusée (`NAME_COLLISION` : Rust la lirait comme un motif). Valeurs par défaut données par l'appel, dans le module et depuis un autre module du projet (le générateur lit les signatures des autres modules) ; une valeur par défaut non littérale omise dans un appel vers un autre module est refusée. Une liste littérale, `[]` compris, passée à une fonction du projet prend le type de son paramètre.
- Bloqués, en plus de ce que Python bloque déjà : code exécuté au chargement d'un module (Rust n'exécute rien à l'import), variable de module non littérale.
- Projets : bibliothèque Cargo (`src/lib.rs`, un module par fichier Python, `src/pyrt.rs`) et un programme `src/bin/<nom>.rs` par module qui a un bloc `__main__` (`python -m paquet` compris) ; lanceur `python3 main.py` → `cargo run --release --bin main` ; `main.py` devient `src/main_c.rs`, un module `pyrt.py` est renommé ; `BUILD-rust.md`. Table de dépendances démontrées (`math.sqrt`/`floor`/`ceil` → `pyrt::…`, `typing.List`).
- Sandbox : harnais `engine/conformance/pyrt_driver.py` (un `driver.rs` par plan : arguments convertis vers les types des paramètres, valeurs par défaut omises données par le module, valeurs encodées comme `harness.py`, fonctions `test_*` des fichiers de test) lancé par `native.py`, qui sait maintenant rapporter les tests et les appels impossibles d'un pilote Rust.
- Suite de conformité : sens `python->rust`, sur le catalogue Python, les cas de `python_to_cpp.txt` (même sémantique de `pyrt`) et la couche `python_to_rust.txt` (3 attentes redéfinies pour Rust et 22 cas : `try` avec `break`/`continue`/`return` dans `finally`, `try` imbriqués, constantes, valeurs par défaut entre modules, ordre d'évaluation des affectations d'éléments, programme avec exception non rattrapée…) : 164 cas (93 identiques attendus, 5 avertis, 66 bloqués ; 776 exécutions comparées : 761 identiques, 10 après normalisation, 5 différentes dans les cas avertis — débordements d'`i64` et récursion profonde). 1864 cas en tout, conformes à l'attendu.
- Validation locale : `npm run validate` VALIDÉ, 400 tests, aucun ignoré, ruff et mypy sans signalement.
- Interface : cible « Rust (depuis C, C++ ou Python) » pour une source Python, exemple Python → Rust, ligne Python → Rust sur l'accueil ; projets Python vers Rust.
- Tests `tests/test_phase5_python_to_rust.py` (15) : exemple compilé par `rustc` et exécuté à côté de Python (sortie et code), exception non rattrapée, débordement, refus, erreurs de `rustc`, blocs de `pyrt`, `pyrt` comparé à Python sur l'affichage et l'analyse des nombres, noms, pilote, projet Cargo, sandbox, catalogue.
- README : exemple Python → Rust (code, Rust produit, sortie commune), matrice, badges et chiffres à jour (seize sens).

### Modifié
- `validate_rust_code` vérifie aussi le programme d'un fichier traduit depuis Python (`run_main`).
- Échafaudage Cargo : commentaires, `BUILD-rust.md` et racine de bibliothèque selon la source (C, C++ ou Python) ; `rustc` 1.77 au moins depuis Python (`f64::round_ties_even`).
- Paquet Debian : exemple Python → Rust ajouté aux vérifications de `npm run build:deb`, description à seize sens ; construit et vérifié pour la préversion (voir « Publication »).
- Moteur `0.19.0-phase5`.

### Corrigé (avant publication)
- Essai dans l'application : `bilan([])` (liste vide passée à une fonction) était refusé faute de type d'élément ; le type vient maintenant du paramètre. Ajouté au catalogue (`rust_empty_list_argument`).
- Le projet de démonstration appelait une fonction d'un autre module sans sa valeur par défaut : `rustc` le refusait. Le générateur lit maintenant les signatures des autres modules du projet.

## 0.18.0 — Non publiée (Phase 5 : C# → Java)

### Ajouté
- C# → Java, pour un fichier ou un projet. Nouveau connecteur source `languages/csharp/` (`lexer.py`, `parser.py`, `lower.py`, `names.py`, `frontend.py`, `adapter.py`) : sous-ensemble de C# 12 tel que le SDK .NET 10 le compile, analyseur `codetranslator-csharp-subset`, écrit par **sous-classes** de l'analyseur et de l'abaissement Java (points d'extension `primary()` et `exception_base()` ajoutés au front Java). Générateur `languages/java/from_csharp.py`, choisi par le connecteur Java quand l'IR vient de C#.
- Demande le SDK .NET 10 (10.0.405, runtime 10.0.16, installé depuis le dépôt de Microsoft), qui sert de référence : `csc` de Roslyn lancé directement (sans MSBuild), puis `dotnet`. Télémétrie coupée (`DOTNET_CLI_TELEMETRY_OPTOUT=1`, `DOTNET_NOLOGO=1`), culture invariante, messages en anglais, sur la machine comme dans la sandbox.
- Traduits : espaces de noms (→ paquets Java, `App.Lib` → `App/Lib/`), `using` de `System`, `System.Collections.Generic`, `System.Text` et du projet, instructions de premier niveau, classes `static` et à instances (champs, `const`, `readonly`, propriétés automatiques et calculées, constructeurs, `this(...)`, `ToString`), exceptions du projet et de .NET (noms, messages, `GetType().Name`/`FullName`), types numériques signés, `char`, `bool`, `string`, tableaux (y compris en escalier), `List<T>`, `StringBuilder`, `switch` d'instruction et d'expression (`or`), boucles, `try`/`catch`/`finally`, `throw;`, chaînes interpolées avec alignement et format, `string.Format`, `Console.WriteLine`/`Write`/`Error`, `Environment.Exit`, analyses et conversions (`int.Parse`, `double.Parse`, `Convert`), méthodes courantes de `string`, `char`, `Math` et `Array`.
- Classe `languages/java/dotnet/DotNet.java` (paquet `dotnet`, copiée dans le projet produit) : affichage des nombres de .NET, formats standard (`F`, `N`, `P`, `E`, `D`, `X`), alignements, analyses invariantes, `Math.Round` au pair, `MinValue / -1` → `OverflowException`, tris de doubles, méthodes de chaînes et de listes avec les exceptions et messages de .NET, exception non rattrapée → `Unhandled exception. System.X: message` et code 134. Comparée à .NET sur 14 399 valeurs (doubles et floats au hasard, formats, analyses) : aucune différence.
- Avertis : fonctions transcendantes de `Math` (`FLOAT_PRECISION_DIFFERENCE`), `StartsWith`/`EndsWith`/`IndexOf` de chaînes (`CULTURE_SENSITIVE_COMPARISON`).
- Bloqués, avec un diagnostic : héritage hors exceptions, classes abstraites, interfaces, `struct`, `record`, `enum`, `null`, génériques, lambdas, délégués, événements, LINQ, `async`, itérateurs, `Dictionary`, `HashSet`, listes de listes, tuples, paramètres optionnels et nommés, `ref`/`out`, `params`, attributs, surcharges de même arité, opérateurs, indexeurs, méthodes d'extension, classes imbriquées, `dynamic`, `decimal`, entiers non signés, `checked`, `unsafe`, `goto`, étiquettes, motifs relationnels, filtres d'exception, `using` de ressources, comparaisons de chaînes selon la culture, expressions régulières, hasard, horloge, fichiers, entrée standard, threads, réflexion ; deux membres dont les noms Java se confondraient (`NAME_CONFLICT`) ; expression constante qui déborde (CS0220) et division par la constante zéro (CS0020), comme `csc`.
- Projets C# (`.cs`) : classes trouvées par leur nom complet dans tout le projet, bibliothèque standard `System…`/`Microsoft…`, lanceur `dotnet run (Program.cs)` → `java -cp out App.Program`, `BUILD-java.md`.
- Sandbox : outil `csharp` (lanceur `engine/conformance/harness/csharp.py`, SDK monté depuis `/usr/share/dotnet`), politiques `csharp-check` et `csharp-run` (60 s, 1 Go, 128 processus). Harnais `harness.cs` ; `Harness.java` rend le nom et le message .NET des exceptions en mode C#.
- Suite de conformité : sens `csharp->java` (90 cas, catalogue `csharp_to_java.txt` : 59 identiques attendus, 2 avertis, 29 bloqués ; 630 exécutions comparées, 629 identiques, 1 différente dans le cas averti `FLOAT_PRECISION_DIFFERENCE`). 1700 cas en tout, conformes à l'attendu.
- Validation locale : `npm run validate` VALIDÉ, 385 tests, aucun ignoré, ruff et mypy sans signalement.
- Interface : source « C# 12 (sous-ensemble, comme .NET 10) » (cible Java, coloration C# de Monaco), exemple C# → Java, ligne C# → Java sur l'accueil ; C# dans les projets ; le serveur accepte `csharp`.
- Tests `tests/test_phase5_csharp_to_java.py` (14) : exemple compilé par `csc` et `javac` et exécuté des deux côtés, différentiel de `DotNet.java` contre .NET, noms, refus, projet, sandbox, catalogue.
- README : exemple C# → Java (code, Java produit, sortie commune), section « Depuis C# », matrice, badges et chiffres à jour (quinze sens), SDK .NET dans les outils.

### Modifié
- Front Java : points d'extension `primary()` et `exception_base()`, abaissement paramétrable (`make=Lowerer`) pour le réutiliser par sous-classe.
- Validateur Java : ajoute `dotnet/DotNet.java` à la compilation quand un fichier l'importe.
- Paquet Debian : `dotnet-sdk-10.0` suggéré, exemple C# ajouté aux vérifications de `npm run build:deb` (pas encore construit en 0.18.0), description à quinze sens.
- Moteur `0.18.0-phase5`.

### Corrigé (avant publication)
- `liste[i] += n` sur un élément de `List<T>` ou de `StringBuilder` faisait échouer le générateur (trouvé par `mypy`) ; vérifié contre .NET et ajouté au catalogue.

## 0.17.0 — Non publiée (Phase 5 : MATLAB → Python)

### Ajouté
- MATLAB → Python, pour un fichier ou un projet. Nouveau connecteur source `languages/matlab/` (`lexer.py`, `parser.py`, `names.py`, `builtins.py`, `lower.py`, `frontend.py`, `adapter.py`, `octave_functions.txt`) : sous-ensemble de MATLAB tel que GNU Octave 9 l'exécute, analyseur `codetranslator-matlab`. Générateur `languages/python/from_matlab.py` et fonctions de sémantique `languages/python/mrt.py`.
- Demande `octave-cli` (GNU Octave 9.4.0, installé par `sudo apt install --no-install-recommends octave`), qui sert de référence : MATLAB lui-même n'est pas utilisé. La sandbox lance `octave-cli --norc --quiet --no-history` avec `/usr/share/octave` et les `libblas`/`liblapack` choisis par Debian.
- Traduits : doubles, logiques et caractères en tableaux à deux dimensions rangés par colonnes (`[…]`, `:`, `end`, indices linéaires, par lignes et colonnes, logiques, agrandissement par affectation, suppression `x(i) = []`), cellules et listes séparées par des virgules, structures (`s.a`, `s.(nom)`), scripts et fichiers de fonctions (sous-fonctions, sorties multiples, `~`, `nargin`, `nargout`, `varargin`, `varargout`), fonctions anonymes et poignées, `if`, `for`, `while`, `break`, `continue`, `switch`, `try`/`catch err`, `error` avec identifiant, `warning`, `rethrow`, `assert(cond)` et `assert(cond, msg, …)`, 185 fonctions de la base ; affichage d'Octave (`x = …` sans point-virgule, `disp`, `format short`, colonnes coupées, `Diagonal Matrix`), `fprintf`/`sprintf`, `num2str`, `mat2str`, et les messages d'erreur d'Octave selon le type des arguments.
- Règles d'Octave gardées par les fonctions `_m_*` : un double 1x1 reste un `float`, un logique 1x1 un `bool`, une ligne de caractères une `str` ; `_MArray`, `_MCell`, `_MStruct`, `_MFunc`, `_MError` partagés par tous les modules ; tailles de concaténation de `dim_vector::hvcat`, classes des affectations indexées, nombres joints à des caractères (modulo 256), `char()` et son avertissement, `A ^ n` par carrés successifs, `-0` de `ceil`/`floor`, `union`/`intersect`/`setdiff`/`unique` portés depuis les m-files d'Octave, `gcd` (fonction interne) et `lcm` (`lcm.m`) avec leurs contrôles, erreur rattrapée vue comme une `struct`, arrêt au 254ᵉ appel imbriqué ; erreur non rattrapée → `error: message` sur la sortie d'erreur et code 1.
- Signalé à l'exécution, sans jamais rendre une valeur fausse : nombre complexe produit, `A \ b` et `b / A` par une matrice, `feval` d'un nom calculé, `assert(observé, attendu)`, caractère de code 128 à 255 obtenu d'un nombre. Ces refus sont des `_MUnsupported`, qu'aucun `catch` du programme ne rattrape : le programme s'arrête avec le code 2.
- Bloqués, avec un diagnostic : `classdef`, fonctions imbriquées, `global`/`persistent`, nombres complexes, entiers typés, `single`, tableaux à 3 dimensions et plus, chaînes `"…"`, syntaxe propre à Octave, texte non ASCII, `containers.Map`, `eval`, `str2func`, `parfor`, `spmd`, `inv`/`det`/`eig`, `format`, `display`, syntaxe de commande, `addpath`, `tic`/`toc`, hasard, fichiers, entrée standard, graphiques, fonction définie dans un script, cycle d'appels entre fichiers.
- Projets MATLAB (`.m`) : un appel `stats(v)` désigne le fichier de fonctions `stats.m` du dossier racine (import du module `stats.py`) ; les fonctions de MATLAB ont le statut d'import `builtin` (ni arête ni dépendance externe) ; lanceur `octave-cli main.m` → `python run.py main`.
- Sandbox : outil `octave`, politiques `matlab-check` (30 s, 768 Mo) et `matlab-run` (20 s de CPU, 768 Mo). Harnais `harness.m` (JSON en Octave, `__parse_file__`, appels, tests) ; type de valeur `mval` (classe, taille, éléments) ; comparaison stricte avec la règle `OCTAVE_USAGE_TEXT` (texte d'aide d'Octave après « Invalid call to »).
- Suite de conformité : sens `matlab->python` (110 cas, catalogue `matlab_to_python.txt` : 91 identiques attendus, 19 bloqués ; 705 exécutions comparées, toutes identiques). 1610 cas en tout, conformes à l'attendu.
- Validation locale : `npm run validate` VALIDÉ, 371 tests, aucun ignoré, ruff et mypy sans signalement.
- Interface : source « MATLAB (sous-ensemble, comme Octave 9) » (cible Python, éditeur en texte simple : Monaco n'a pas de mode MATLAB), exemple MATLAB → Python, ligne MATLAB → Python sur l'accueil ; MATLAB dans les projets ; le serveur accepte `matlab`.
- Tests `tests/test_phase5_matlab_to_python.py` (26) : sorties d'`octave-cli` et du Python produit comparées (exemple, erreur non rattrapée, règles de types, `assert`), refus, noms, valeurs et messages du runtime, refus non rattrapable par `catch`, harnais, projet, sandbox, catalogue.
- README : exemple MATLAB → Python (code, Python produit, sortie commune), section « Depuis MATLAB », badges et chiffres à jour (quatorze sens), `octave-cli` dans les outils.

### Modifié
- La suite de conformité compte aussi les programmes (scripts, `main`) d'un cas parmi les exécutions comparées.
- Paquet Debian : `octave` suggéré, exemple MATLAB ajouté aux vérifications de `npm run build:deb` (pas encore construit en 0.17.0), description à quatorze sens.
- Moteur `0.17.0-phase5`.

## 0.16.0 — Non publiée (Phase 5 : R → Python)

### Ajouté
- R → Python, pour un fichier ou un projet. Nouveau connecteur source `languages/r/` (`lexer.py`, `parser.py`, `names.py`, `builtins.py`, `lower.py`, `frontend.py`, `adapter.py`) : sous-ensemble de R 4.5, analyseur `codetranslator-r`. Générateur `languages/python/from_r.py` et fonctions de sémantique `languages/python/rrt.py`.
- Demande `Rscript` (R 4.5.0, installé par `sudo apt install --no-install-recommends r-base-core` : paquets de base seulement, sans `jsonlite`). La sandbox lance l'exécutable de R (`/usr/lib/R/bin/exec/R --vanilla --no-echo`) avec `LANG=C.UTF-8`, `LC_COLLATE=C` et `LANGUAGE=en` : messages en anglais et chaînes triées par point de code, quelle que soit la langue du système.
- Traduits : vecteurs logiques, entiers (`5L`, 32 bits, débordement → `NA` et avertissement), doubles et chaînes ; `NA` de chaque type, `NULL`, `Inf`, `NaN` ; noms ; listes nommées ; indices positifs, négatifs, logiques et par nom (`[`, `[[`, `$`), affectations de remplacement (`x[i] <- v`, `x[[k]] <- v`, `x$a$b <- v`, `names(x) <- v`) ; recyclage avec son avertissement ; fonctions (arguments nommés, partiels, par défaut — y compris calculés à partir des autres paramètres —, `...`, `return` implicite, valeur invisible), fonctions locales, fermetures, fonctions passées en valeur et opérateurs comme fonctions ; `if`/`else` comme valeur, `for`, `while`, `repeat`, `break`, `next`, `switch` (repli, valeur par défaut, messages d'erreur de R) ; `tryCatch` (erreur, avertissement, `finally`), `try`, `stop`, `warning`, `stopifnot`, `suppressWarnings`, `invisible` ; près de 170 fonctions de la base (nombres, statistiques, chaînes, `sprintf`, `format`, `formatC`, `paste`, `strsplit`, `gsub`/`grepl`/`sub` sur un sous-ensemble sûr de motifs, `sapply`, `lapply`, `vapply`, `Map`, `Filter`, `Reduce`, `do.call`, `as.*`, `is.*`, `identical`, `all.equal`, `bitwAnd`…) ; `print`, `cat`, `message`, `writeLines` ; `library()` et `base::`/`stats::`/`utils::` des paquets de base ; `quit(status = n)`.
- Règles de R gardées par les fonctions `_r_*` : un vecteur de longueur 1 sans noms reste un nombre ou une chaîne de Python, les autres sont des `_RVec`, les listes des `_RList` ; `_RVec`, `_RList`, les `NA` et les conditions `_RError`/`_RWarning` sont partagés par tous les modules d'un programme (`sys.modules["_r_values"]`). Affichage de `print` (largeur commune, `[1]`, noms alignés, 7 chiffres significatifs, listes `[[1]]`/`$a`) et de `cat` (séparateurs, `NULL` et vecteurs vides comme `do_cat`), conversions et leurs avertissements, `%%` et `%/%` calculés en `long double` comme R sur x86-64, `NA` contre `NaN` comme le code scalaire de R, messages d'erreur et d'avertissement exacts, erreur non rattrapée → `Error: message` puis `Execution halted` sur la sortie d'erreur (sans l'appel que R cite dans `Error in f(x) :`, sortie d'erreur non comparée) et code 1.
- Bloqués, avec un diagnostic : nombres complexes, matrices et `apply`/`mapply`, `data.frame`, facteurs et `table`, attributs et classes (`structure`, S3, S4 et `@`, R5), environnements et `<<-`, `eval`/`parse`/`quote`/`substitute`, hasard, dates, fichiers, entrée standard, expressions régulières hors du sous-ensemble sûr, paquets hors de la base, appel d'une fonction par un nom calculé, variable locale qui porte le nom d'une fonction du programme (`NAME_CLASH`), argument à effet qu'une fonction pourrait ne pas lire (`LAZY_ARGUMENT` : R évalue les arguments paresseusement, la traduction à l'appel), argument manquant, fonction appelée avant d'être définie.
- Projets R (`.R`, `.r`) : `source("lib/x.R")` (chemin littéral, depuis la racine du projet) devient un import des fonctions et des variables du fichier chargé et de ceux qu'il charge ; un fichier chargé ne doit contenir que des définitions ; cycles refusés ; `lib/outils.R` → `lib/outils.py`, lanceur `Rscript main.R` → `python run.py main`, découpage en éléments (`_r_spans`).
- Sandbox : outil `rscript`, politiques `r-check` (30 s, 512 Mo) et `r-run` (20 s, 512 Mo). Harnais `harness.R` (lecteur et écrivain JSON en R de base, `parse()` de chaque fichier, appels de fonctions, tests) ; le harnais Python convertit les valeurs en valeurs de R ; types de valeur `rvec` et `rlist` dans la comparaison, stricte pour R (5 et 5L diffèrent, les noms comptent).
- Suite de conformité : sens `r->python` (135 cas, catalogue `r_to_python.txt` : 105 identiques attendus, 30 bloqués ; 849 exécutions comparées, toutes identiques). 1500 cas en tout, conformes à l'attendu.
- Interface : source « R 4.5 (sous-ensemble) » (cible Python), exemple R → Python, coloration R ; ligne R → Python sur l'accueil ; R dans les projets.
- Tests `tests/test_phase5_r_to_python.py` (22) : sorties de `Rscript` et du Python produit comparées sur l'exemple et sur une erreur non rattrapée ; opérateurs sur 29 valeurs de tous types (paire par paire), 33 fonctions, `sprintf` et l'affichage de `print` et `cat` comparés entre `rrt.py` et `Rscript` ; refus, noms, matrice, valeurs du harnais, projet, sandbox, catalogue.
- README : exemple R → Python (code R, Python produit, sortie commune), section « Depuis R 4.5 », badges et chiffres à jour (treize sens), `Rscript` dans les outils.

### Modifié
- Paquet Debian : `r-base-core` suggéré, exemple R ajouté aux vérifications de `npm run build:deb` (pas encore construit en 0.16.0), description à treize sens.
- Moteur `0.16.0-phase5`.

## 0.15.0 — Non publiée (Phase 5 : PHP → Python)

### Ajouté
- PHP → Python, pour un fichier ou un projet. Nouveau connecteur source `languages/php/` (`lexer.py`, `parser.py`, `names.py`, `lower.py`, `frontend.py`, `adapter.py`) : sous-ensemble de PHP 8.4, analyseur `php-recursive-descent`. Générateur `languages/python/from_php.py` et fonctions de sémantique `languages/python/phprt.py`.
- Demande `php-cli` (8.4.29, installé par `sudo apt install php-cli`). Le sandbox lance `php -n` (extensions du cœur seulement, sans `php.ini`), avec tous les messages d'erreur sur la sortie d'erreur.
- Traduits : `declare(strict_types=1)`, `const` et `define` littéral, fonctions (types déclarés, nullables, unions, valeurs par défaut, `...$reste`, type de retour), fonctions anonymes et fléchées (captures par valeur), noms de fonctions passés en rappel, tableaux ordonnés (clés entières ou chaînes, `$t[] =`, création implicite des niveaux imbriqués, `unset`, déstructuration, `...`), chaînes d'octets (interpolation, indices en lecture), opérateurs de PHP (`==` souple, `===`, `<=>`, `??`, `??=`, `?:`, `**`, `intdiv`, `and`/`or`/`xor`), conversions, `if`, `while`, `do … while`, `for`, `foreach`, `switch` sans chute, `match`, `try`/`catch`/`finally`, `throw` (aussi en expression), exceptions de PHP et classes d'exception du projet, `echo`, `print`, `printf`, `sprintf`, `print_r`, `var_dump`, `var_export`, une centaine de fonctions de chaînes, de nombres et de tableaux, `require_once`/`require` d'un fichier du projet, `exit(n)` au niveau du programme.
- Règles de PHP gardées par les fonctions `_php_*` : chaînes d'octets (`strlen("été")` vaut 5), chaînes numériques et comparaisons souples de PHP 8, entiers de 64 bits qui deviennent flottants, affichage des flottants (`precision` 14, `serialize_precision` -1), division, modulo et `intdiv` avec leurs erreurs, tableaux **copiés** à l'affectation, au passage en paramètre et au retour (classe `_PhpArray`, partagée par tous les modules d'un programme, comme les classes d'exception), vérification des types déclarés (mode strict de l'appelant, coercition sinon, `TypeError` au même message, « called in <fichier> on line N » compris), exception non rattrapée → `PHP Fatal error:  Uncaught …` sur la sortie d'erreur et code 255.
- Types déduits par points fixes sur le fichier : Python direct (`len(t)`, `i += 1`, `t[j + 1]`, `a * 2`, `if x:`) quand ils le permettent ; analyse d'affectation certaine (une variable peut-être indéfinie part de `None`, comme `null` en PHP).
- Bloqués, avec un diagnostic : classes avec membres, objets, interfaces, traits, `enum`, références `&`, `global`, `static`, variables variables, espaces de noms, `include`, chemins de `require` calculés, HTML hors des balises, documents `<<<`, `@`, générateurs, fibres, `goto`, `switch` avec chute, `break 2`, modification d'un caractère de chaîne, appel d'une fonction par un nom rangé dans une variable, `++` dans une expression, `exit` dans une fonction, fonctions non reproduites (`preg_*`, `json_*`, `mb_*`, hasard, date, fichiers, entrée standard, `array_walk`…), nombre d'arguments incorrect, même fichier inclus par `require` depuis plusieurs fichiers.
- Projets PHP (`.php`) : `require_once 'lib/x.php'` (depuis la racine du projet, puis depuis le dossier du fichier) et `require_once __DIR__ . '/x.php'` deviennent des imports Python des fonctions, constantes et classes du fichier et de ceux qu'il inclut ; `lib/outils.php` → `lib/outils.py`, lanceur `php main.php` → `python run.py main`.
- Sandbox : outil `php`, politiques `php-check` (30 s) et `php-run` (10 s, 256 Mo). Harnais `harness.php` (vérification par `php -l` de chaque fichier, appels de fonctions, tests) ; le harnais Python convertit les valeurs en valeurs de PHP (chaînes d'octets, tableaux) ; nouveau type de valeur `map` (paires clé-valeur ordonnées) dans la comparaison, stricte pour PHP ; valeurs de test tirées du type déclaré de chaque paramètre.
- Suite de conformité : sens `php->python` (131 cas, catalogue `php_to_python.txt` : 94 identiques attendus, 37 bloqués ; 935 exécutions comparées, toutes identiques). 1365 cas en tout, conformes à l'attendu.
- Interface : source « PHP 8 (sous-ensemble) » (cible Python), exemple PHP → Python, coloration PHP ; ligne PHP → Python sur l'accueil ; PHP dans les projets.
- Tests `tests/test_phase5_php_to_python.py` (22) : sorties de `php` et du Python produit comparées sur l'exemple ; opérateurs, fonctions, `sprintf`, `number_format` et affichage de 412 flottants (dont 400 tirés au hasard) comparés entre `phprt.py` et `php` ; types déduits, refus, noms, matrice, projet, sandbox, catalogue.
- README : exemple PHP → Python (code PHP, Python produit, sortie commune), badges et chiffres à jour (douze sens, 1365 cas), outils de chaque sens.
- CONTEXT : plan détaillé du prochain couple, R → Python ; étapes de la préversion 0.15.0.

### Corrigé
- PHP → Python : `$copie = $notes = [12, 17]` donnait aux deux variables le même tableau Python (`$copie[] = 20` modifiait aussi `$notes`). Une affectation utilisée comme valeur est désormais copiée comme une lecture de variable ; cas `chained_assignment_copies_arrays` ajouté au catalogue. Trouvé en écrivant l'exemple du README, après le commit `cc81a41`.

### Modifié
- Suite de conformité : un cas « non comparé » garde la raison donnée par le rapport (`not_compared` : fonction non appelée, exécution arrêtée, limite atteinte, code de sortie), reprise dans le verdict ; auparavant, un tel échec ne laissait aucune trace.
- Paquet Debian : `php-cli` suggéré, exemple PHP ajouté aux vérifications de `npm run build:deb` (pas encore construit en 0.15.0).
- Moteur `0.15.0-phase5`.

## 0.14.0 — 2026-12-24, préversion (Phase 5 : Java → Kotlin)

### Ajouté
- Java → Kotlin, pour un fichier ou un projet. Java devient un langage source (sous-ensemble de Java 21) : `languages/java/source/` (`lexer.py`, `parser.py`, `types.py`, `lower.py`, `frontend.py`) ; le connecteur `java` est désormais source et cible. Nouveau connecteur cible `languages/kotlin/` (`naming.py`, `generator.py`, `validator.py`, `adapter.py`).
- Premier couple qui demande une installation : `kotlinc` 2.5.0 (archive officielle, déballée sans sudo dans `~/.local/opt/kotlinc`). Le compilateur est cherché dans `CODETRANSLATOR_KOTLIN_HOME`, le `PATH`, `~/.local/opt/kotlinc`, `/usr/local/lib/kotlinc` et `/opt/kotlinc`.
- Traduits : paquets et `import` entre fichiers du projet ; `java.util.List`, `ArrayList`, `Arrays`, `Collections` ; classes de membres statiques → `object` avec `@JvmStatic` ; classes à instances → `class` et `companion object` (champs, `final` affectés dans les constructeurs, constructeurs secondaires, `this(...)`, `toString`) ; exceptions du projet → `open class` qui étend l'exception Java (`super(message)`) ; types primitifs, `String`, tableaux, `List<T>` ; `if`, `while`, `do … while`, `for` à la C (intervalle `until`/`..`/`downTo … step` quand le corps ne touche ni au compteur ni à la borne, sinon `while` qui refait la mise à jour avant chaque `continue`), `for` sur un tableau ou une liste, `break`/`continue` avec étiquettes, `switch` (instruction sans chute, flèches, expression avec `yield`) → `when`, ternaire → `if`, `try`/`catch`/`finally`, `throw`, `StringBuilder`, méthodes courantes de `String` et de `Math` (→ `kotlin.math`), concaténations → gabarits, `System.out.println`, `main(String[] args)`.
- Toutes les règles implicites de Java deviennent explicites : promotions (`byte + byte` est un `Int`), affectations composées qui rétrécissent (`b += 100` → `b = (b + 100).toByte()`), arithmétique des `char` (`c.code + 1`, `.toChar()`), conversions (`(long) a * a` → `a.toLong() * a`), décalages (`shl`, `ushr` avec un `Int`), `==` sur des objets → `===`. Une conversion d'élargissement n'est effacée que si Kotlin calcule déjà dans le type élargi.
- Bloqués, avec un diagnostic : `null`, classes et méthodes génériques, interfaces, classes abstraites, héritage hors exceptions, surcharges de même arité, `equals`/`hashCode`, lambdas et références de méthodes, classes internes et anonymes, `enum`, `record`, `Map`/`Set`, `Optional`, flux, imports statiques, `switch` avec chute ou `break` au milieu d'un cas, expression `switch` à bloc d'instructions, `==` entre chaînes, `instanceof`, tableaux d'objets sans initialiseur, entrée standard, fichiers, threads.
- Projets Java (`.java`) : `geo/Point.java` → `geo/Point.kt`, classe publique = nom du fichier, résolution des classes par paquet (`resolve_java`), point d'entrée « Méthode public static void main(String[]) », lanceur `java -cp out app.Main` → `kotlin -cp out app.Main`, `BUILD-kotlin.md`.
- Sandbox : outils `kotlinc` et `kotlin` (le `java` du système avec les jars du compilateur montés sur `/opt/kotlinc`), politiques `kotlin-check` et `kotlin-run` (60 s, 1024 Mo, 96 processus). `Harness.java` compile aussi les `.kt` (par `K2JVMCompiler`) et convertit `int`, `short`, `byte`, `char`, `float` et les tableaux.
- Comparaison stricte pour Java → Kotlin ; les méthodes d'instance et privées sont listées comme vérifiées seulement à travers leurs appelants.
- Suite de conformité : sens `java->kotlin` (117 cas, catalogue `java_to_kotlin.txt` : 76 identiques attendus, 41 bloqués ; 722 exécutions comparées, toutes identiques). 1234 cas en tout, 211 s (71 s avant : chaque cas compile avec `kotlinc` dans la sandbox, environ 2,4 s et 365 Mo).
- Interface : source « Java 21 (sous-ensemble) » (cible Kotlin), exemple Java → Kotlin, coloration Java et Kotlin ; cible « Kotlin (depuis Java) » dans Traduction et Projets ; ligne Java → Kotlin sur l'accueil.
- Tests `tests/test_phase5_java_to_kotlin.py` (17) : sorties de Java et du Kotlin produit comparées sur l'exemple et sur 300 expressions et affectations tirées au hasard (tous les types primitifs, deux jeux d'entrées) ; conversions, boucles, refus, mots réservés, matrice, projet, sandbox, catalogue.

### Corrigé
- Paquet Debian : le lanceur imposait `PATH=/usr/local/bin:/usr/bin:/bin`, si bien que le service installé ne trouvait ni le `rustc` de rustup (`~/.cargo/bin`) ni `kotlinc` lié dans `~/.local/bin` : C → Rust et C++ → Rust restaient « non vérifiés ». Ces deux dossiers sont ajoutés, s'ils existent, après ceux du système.
- `ProjectWorkspace.tsx` n'affichait pas le nom de Ruby, Perl et Kotlin (« Java vers , depuis … »).
- Les classes Java n'apparaissaient pas dans les « Structures principales » d'un projet.

### Modifié
- `npm run build:deb` vérifie désormais les onze sens depuis le paquet déballé : un petit fichier par sens est traduit, compilé et exécuté des deux côtés dans la sandbox, avec les outils vus comme le service installé les verrait. La description du paquet cite les onze sens et les outils qu'ils demandent (`Suggests: openjdk-21-jdk-headless, g++, gcc, ruby, perl`).
- Le lieur de projet ne réécrit plus les appels d'un module Java (le front end les résout déjà).
- Moteur `0.14.0-phase5`.

## 0.13.0 — Non publiée (Phase 5 : Perl → Python)

### Ajouté
- Perl → Python, pour un fichier ou un projet. Perl 5 devient un langage source (sous-ensemble de Perl 5.40) : `languages/perl/` (`lexer.py`, `parser.py`, `regex.py`, `names.py`, `lower.py`, `frontend.py`, `adapter.py`).
- Traduits : `use strict`, `use warnings`, `use utf8`, `use v5.36`, `use constant` ; subs (paramètres par `my (...) = @_`, `shift`, `shift // défaut`, `@reste`, signatures) avec la valeur implicite de leur dernière instruction (y compris `if`, boucles, `eval`) ; scalaires, tableaux et listes (`push`, `pop`, `shift`, `unshift`, `splice`, `reverse`, `sort`, `$#t`, indices négatifs, affectations de listes) ; intervalles numériques et de chaînes ; interpolation ; `if`/`elsif`/`unless`, modificateurs, `while`, `until`, `for` à la C, `foreach`, `last`, `next` ; `map`, `grep`, `join`, `split`, `sprintf`, `printf`, `print`, `say`, `warn`, `die`, `eval { }` et `$@`, `exit` ; fonctions de chaînes et de nombres ; motifs `m//`, `s///` (`/g`, `/i`, `/m`, `/s`, `/x`, `/r`), captures `$1`… par portée de bloc, `=~` en contexte de liste ; `List::Util` (`sum`, `sum0`, `max`, `min`, `first`, `reduce`, `any`, `all`, `none`, `uniq`, `product`…) et `POSIX` (`floor`, `ceil`, `fmod`) ; modules `.pm` du projet (`use lib`, `use Module qw(...)`, `Exporter`, appels qualifiés `Module::f`) ; `main() unless caller;`.
- La sémantique de Perl est gardée par des fonctions `_pl_*` copiées dans le Python produit (seulement celles qu'il utilise, `languages/python/plrt.py`) : nombres et chaînes interchangeables (`"3 pommes" + 2`), `undef`, entiers 64 bits signés et non signés qui passent en flottant au-delà, `%` et `**` calculés comme `pp_modulo` et `pp_pow` (entier quand le résultat tient sûrement sur 64 bits), affichage des nombres (`%.15g`), incrément magique (`"aa9"++`), comparaisons, `sprintf`, `split`, `sort`, messages de `die` avec fichier et ligne, sortie en octets (une chaîne sans `use utf8` est faite des octets du fichier). La classe de `die` est partagée entre les modules d'un projet.
- Bloqués, avec un diagnostic : hachages, références et structures imbriquées, objets et héritage, subs anonymes, `local`, `our`, `wantarray`, alias (`$_[0] = …`, variable de `foreach` modifiée), `++` dans une expression, opérateurs binaires, tranches, étiquettes, `do { } while`, `eval "…"`, fichiers et entrée standard, documents « ici », `tr///`, motifs construits depuis une variable ou à `/e`, `rand`, `require`, modules hors du projet, chaînes non ASCII sous `use utf8`, threads. Une sub qui rend une liste appelée en contexte scalaire, ou une sub qui peut finir par `return;` appelée en contexte de liste, est refusée (`CONTEXT_UNSUPPORTED`).
- Projets Perl (`.pl`, `.pm`) : chaque fichier devient un module Python (`lib/Calcul/Base.pm` → `lib/Calcul/Base.py`) ; `use lib` et `use Module` sont résolus depuis la racine du projet, `@INC` étant partagé par tout le programme (un module sans `use lib` trouve les autres grâce au fichier principal). Lanceur source `perl main.pl` → `python run.py main`.
- Sandbox : outil `perl` (modules du cœur montés depuis `/usr/share/perl/5.*`), politiques `perl-check` et `perl-run`. Vérification de la source par `perl -c`, exécution par un harnais Perl (`engine/conformance/harness/harness.pl`, JSON::PP, contexte de liste ou scalaire selon la sub, dossiers `use lib` du projet ajoutés à `@INC`).
- Comparaison stricte pour Perl → Python, avec deux règles nommées : `PERL_NUMBER` (Perl ne distingue pas `5` de `5.0` : nombres comparés par leur valeur) et `DIE_EXIT_STATUS` (le code de sortie d'un `die` non rattrapé dépend de `$!` en Perl ; ramené à 255 quand le message est identique). Valeurs de test `scalar` (nombres, chaînes numériques ou non, `undef`) ; une sub à liste d'arguments (`my @n = @_`) est essayée avec plusieurs listes, la liste vide comprise.
- Suite de conformité : sens `perl->python` (118 cas, catalogue `perl_to_python.txt` : 79 identiques attendus, 39 bloqués ; 1087 appels comparés, tous identiques). 1117 cas en tout.
- Interface : source « Perl 5 (sous-ensemble) » (cible Python seulement, coloration Perl), exemple Perl → Python ; cible « Python (depuis TypeScript, Ruby ou Perl) » dans Traduction et Projets ; ligne Perl → Python sur l'accueil.
- Tests `tests/test_phase5_perl_to_python.py` (23) : sorties de Perl et du Python produit comparées sur l'exemple, 13 opérateurs sur toutes les paires de 21 valeurs, les fonctions, `sprintf`, `split`, l'incrément magique et 410 flottants ; harnais, projet, sandbox, catalogue.

### Modifié
- Le découpage d'un fichier en éléments connaît Perl ; un import Perl s'affiche sous le nom du module (`import Outils`).
- `runtime_code` (copie des fonctions de sémantique) sert aussi à Perl.
- Moteur `0.13.0-phase5`.

## 0.12.0 — Non publiée (Phase 5 : Ruby → Python)

### Ajouté
- Ruby → Python, pour un fichier ou un projet. Ruby devient un langage source (sous-ensemble de Ruby 3.3) : premier langage dynamique en source et premier analyseur d'un langage sans accolades (`languages/ruby/` : `lexer.py`, `parser.py`, `lower.py`, `names.py`, `frontend.py`, `adapter.py`).
- Traduits : méthodes au niveau du fichier (paramètres, valeurs par défaut littérales, dernière expression rendue implicitement, `return`), constantes, entiers, flottants, chaînes et interpolation `"#{…}"`, tableaux, intervalles `a..b`, `a...b` et sans fin, `if`/`elsif`/`else`, `unless`, modificateurs `x if c`, `case`/`when` (valeurs, intervalles, classes), `while`, `until`, `for`, `loop`, `break`, `next`, `times`, `each`, `each_with_index`, `each_char`, `upto`, `downto`, `map`, `select`, `reject`, `count`, `any?`, `all?`, `find`, `sum`, `sort_by`, `inject` avec un bloc d'une expression, `begin`/`rescue`/`ensure`, `raise`, `puts`/`print`/`p`, `require_relative` entre fichiers du projet, `if __FILE__ == $0`.
- La sémantique de Ruby est gardée par des fonctions `_rb_*` copiées dans le Python produit (seulement celles qu'il utilise, `languages/python/rbrt.py`) : seuls `nil` et `false` sont faux, `a[i]` hors des limites vaut `nil`, division et modulo entiers vers −∞, texte des flottants (`1.0e+20`), `puts` d'un tableau, `p` et `inspect`, messages d'erreur de Ruby 3.3 (`undefined method`, `comparison of Integer with String failed`, `divided by 0`, `nil can't be coerced into Integer`, conversions vers `long`…), hiérarchie des exceptions (`StandardError`, `ArgumentError`, `TypeError`, `ZeroDivisionError`, `RangeError`, `FloatDomainError`, `Math::DomainError`), partagée entre les modules d'un projet. Les paramètres sont de type `dynamic` dans l'IR.
- Bloqués, avec un diagnostic : classes, modules, `Struct`, hachages, symboles, procs et lambdas, `yield`, méthodes à bloc hors de la liste, chaînes modifiées sur place (`<<` sur une chaîne), variables globales, `def` imbriqués, filtrage par motifs, `rescue` en modificateur, `begin … end while`, `require` de bibliothèques, gems, `format`, `Set`, `Thread`, énumérateurs externes. Avertissements `STRING_MUTATION` (`<<` ou `[]=` sur une valeur qui pourrait être une chaîne) et `RATIONAL_POWER` (`**` négatif, `Rational` en Ruby).
- Projets Ruby (`.rb`) : chaque fichier devient un module Python (`lib/stats.rb` → `lib/stats.py`, noms réservés renommés : `json.rb` → `json_mod.py`), `require_relative` → import des noms définis par le fichier requis ; une méthode définie dans deux fichiers visibles est refusée (`DUPLICATE_METHOD`). Lanceur source `ruby main.rb` → `python run.py main`.
- Sandbox : outil `ruby` (`--disable-gems`), politiques `ruby-check` et `ruby-run`. Vérification de la source par `RubyVM::InstructionSequence` (comme `ruby -c`), exécution par un harnais Ruby (`engine/conformance/harness/harness.rb`, mêmes valeurs JSON que le harnais Python, y compris le texte des flottants).
- Comparaison **stricte** pour Ruby → Python : aucune règle de normalisation (entier et flottant, type d'exception) ne s'applique, puisque le Python produit doit reproduire Ruby à l'identique. Valeurs de test `dynamic` de plusieurs types (entier, chaîne, `nil`, flottant, tableau, booléen).
- Suite de conformité : sens `ruby->python` (113 cas, catalogue `ruby_to_python.txt` : 72 identiques, 3 avertis, 38 bloqués ; 952 appels comparés, 947 identiques, 5 différents, tous dans les cas avertis). 999 cas en tout.
- Interface : source « Ruby (sous-ensemble) » (cible Python seulement, coloration Ruby), exemple Ruby → Python ; cible « Python (depuis TypeScript ou Ruby) » dans Traduction et Projets ; ligne Ruby → Python sur l'accueil ; différence « type d'exception » dans le rapport de validation.
- Tests `tests/test_phase5_ruby_to_python.py` (22) : sorties de Ruby et du Python produit comparées sur l'exemple, les opérateurs, les méthodes et 400 flottants tirés au hasard ; harnais, projet, sandbox, catalogue.

### Modifié
- Le découpage d'un fichier en éléments (projet bloqué par une fonction) connaît Ruby.
- Moteur `0.12.0-phase5`.

## 0.11.0 — Non publiée (Phase 5 : C++ → Rust)

### Ajouté
- C++ → Rust, pour un fichier ou un projet. C++ devient aussi un langage source (C++17 de Linux x86-64). L'analyseur C++ (`languages/cpp/source/`) prolonge celui du C : même lexique (avec les mots du C++, `::` et `and`/`or`/`not`), mêmes types et mêmes conversions explicites, par des points d'extension de l'abaissement C (aucune deuxième implémentation du C).
- Traduits : références en paramètre (`int&` → `&mut i32`, `const T&` → `&T`, lecture `*x`, appel `f(&mut a)`) ; `std::vector<T>` (y compris imbriqués) → `Vec<T>` : `push_back`, `pop_back`, `back`, `front`, `size`, `empty`, `clear`, `resize`, `at`, `[]`, `==`/`!=`, constructeurs `(n)` et `(n, valeur)`, listes `{…}` ; structures et classes sans héritage → `struct` + `impl` : champs publics ou privés, valeurs par défaut des champs, un constructeur avec liste d'initialisation → `fn new`, méthodes (`const` → `&self`, sinon `&mut self`), `this->`, initialisation `{a, b}` ; boucles `for (auto& v : c)`, `for (const auto& v : c)`, `for (int v : c)` sur un vecteur ou un tableau ; `auto` ; initialisation `{}` ; arguments par défaut ; `static_cast` et conversions fonctionnelles ; `constexpr` ; `std::cout`/`std::cerr` avec `<<`, `std::endl`, `'\n'` → `print!`/`eprint!` au texte identique (nombres décimaux au format du flux C++ par une fonction `fmt_g` : 6 chiffres significatifs, `-0`, `inf`, `nan`) ; `std::sort` (y compris de nombres décimaux), `std::reverse`, `std::swap`, `std::min`, `std::max`, `<cmath>`, `printf` ; `using namespace std;`.
- La sémantique de valeur du C++ est gardée : une copie d'un vecteur ou d'une structure devient `.clone()`, un vecteur passé par valeur est cloné à l'appel, les structures sans vecteur dérivent `Copy`.
- Bloqué ce que Rust refuserait : une même variable passée à deux références dont l'une modifiable (`REFERENCE_ALIASING`), un élément d'un vecteur lu pendant qu'un autre élément du même vecteur est modifié (`BORROW_CONFLICT`), une boucle `for` sur un conteneur que son corps modifie (`RANGE_FOR_MODIFIES_CONTAINER`), une conversion qui perd de l'information dans `{}` (`NARROWING_CONVERSION`, erreur en C++ aussi).
- Bloqués, avec un diagnostic : modèles (`template`), héritage, méthodes virtuelles, surcharges de fonctions, plusieurs constructeurs, destructeurs, opérateurs surchargés, méthodes définies hors de la classe, espaces de noms déclarés, pointeurs, `new`/`delete`, références locales ou rendues, lambdas, exceptions, `std::string`, `std::map` et les autres conteneurs, itérateurs (`v.begin()` hors de `sort`/`reverse`), `std::vector<bool>`, vecteurs globaux, manipulateurs de flux (`std::fixed`, `std::setprecision`), variables `static` locales, attributs `[[…]]`, `enum class`, noms de `std` sans `std::` ni `using namespace std;` (`UNDEFINED_SYMBOL`). Avertissement `EVALUATION_ORDER` quand deux opérandes appellent des fonctions à effets.
- Projets C++ (`.cpp`, `.cc`, `.cxx`, en-têtes `.h`, `.hpp`, `.hh`) : chaque fichier source devient un module de la bibliothèque Cargo ; une structure d'un en-tête est définie dans le module du fichier `.cpp` du même nom, les autres fichiers l'importent (`use crate::geometry::{Point, perimeter};`). Lanceur source `g++ -std=c++17 … -o programme && ./programme`.
- Validation en sandbox : la source est compilée par `g++ -std=c++17 -D_GLIBCXX_ASSERTIONS -fsanitize=address,undefined`. Un indice hors limites, un `pop_back`/`back` sur un vecteur vide ou une taille de vecteur impossible arrêtent les deux programmes et sont comparés par leur nature (règle `UNDEFINED_BEHAVIOUR`). Le pilote C++ inclut chaque module dans une unité de compilation propre ; une référence modifiable passée à la fonction est comparée après l'appel. Une fonction qui prend une structure n'a pas de valeurs de test (vérifiée à travers ses appelants).
- Suite de conformité : sens `cpp->rust` (99 cas, catalogue `cpp_to_rust.txt` : 63 identiques, 1 avertissement, 35 bloqués, dont 1 projet à en-tête ; chaque cas est traduit dans son propre projet). 886 cas en tout.
- Interface : source « C++ (sous-ensemble) » et cible « Rust (depuis C ou C++) » dans Traduction, exemple C++ → Rust ; cible « Rust (depuis C ou C++) » dans Projets ; ligne C++ → Rust sur l'accueil.

### Modifié
- Un caractère calculé à l'exécution (`%c` de `printf`, `putchar`, `std::cout << c`) est écrit en Rust comme un octet brut, comme en C et en C++ : `print!` écrivait un octet au-delà de 127 sous la forme de deux octets UTF-8.
- Le résumé d'un fichier C++ garde `const` dans les signatures.
- Moteur `0.11.0-phase5`.

### Documentation
- README : tableau « En bref », schéma du pipeline (Mermaid), matrice source × cible tirée du registre, exemple réel
  C++ → Rust côte à côte, constructions traduites et bloquées par famille de langages (Python, TypeScript,
  JavaScript d'un côté ; C et C++ de l'autre), feuille de route de la Phase 5 en tableau avec les outils à installer,
  `rustc` ajouté à `CODETRANSLATOR_REQUIRE_SANDBOX`, chiffres à jour (huit sens, 886 cas, 238 tests).
- CONTEXT : commits de la Phase 5 en tableau, méthode pour un nouveau langage source (§3 bis, avec les pièges déjà
  rencontrés), plan détaillé de Ruby → Python, documentation d'architecture à rattraper pour C, C++ et Rust, points de
  la release propres aux sanitizers, ordre conseillé des prochaines étapes (§5.7).

## 0.10.0 — Non publiée (Phase 5 : C → Rust)

### Ajouté
- C → Rust, pour un fichier ou un projet. C devient un langage source (C17 de Linux x86-64 : `int` sur 32 bits, `long` sur 64 bits, `char` signé) et Rust un langage cible. Premier analyseur source écrit sans partir du parseur TypeScript : lexique, préprocesseur limité, analyse syntaxique et abaissement vers l'IR (`languages/c/`).
- Chaque règle implicite du C devient explicite dans l'IR, puis dans le Rust : promotions entières, conversions arithmétiques usuelles, test de vérité (`!= 0`), conversion vers le type de la variable ou du paramètre, littéraux typés (`'a'` → `b'a' as i32`), affectations composées réécrites quand les types diffèrent. Les entiers gardent leur taille (`int` → `i32`, `long` → `i64`, `unsigned` → `u32`, `size_t` → `usize`, `int8_t`… → `i8`…) ; l'arithmétique non signée reboucle comme en C (`wrapping_add`, `wrapping_sub`, `wrapping_mul`, `wrapping_neg`).
- Traduits : fonctions (`static` → privées), prototypes, récursion ; variables locales et globales (constante → `const`, jamais écrite → `static`, modifiée → `Cell` local au thread) ; `#define` de constantes ; `if`/`else`, `switch` (cas groupés, `default`), opérateur ternaire, `while`, `do … while` (avec `continue`), `for` (en `for i in a..b` quand c'est sûr, sinon en `while`), `break`, `continue` ; tableaux de taille fixe et à deux dimensions, `sizeof(t) / sizeof(t[0])`, tableaux en paramètre (`&[T]`, ou `&mut [T]` quand la fonction y écrit, établi sur tout le projet) ; `printf` (`%d %i %u %ld %x %X %o %c %s %f %%`, largeur, précision, drapeaux `-`, `+`, `0`), `puts`, `putchar` → `print!`/`println!` au texte identique ; `math.h` (`sqrt`, `pow`, `fabs`, `floor`, `ceil`, `fmod`, `log`, `exp`, trigonométrie…), `abs`, `exit` (la sortie standard est vidée d'abord), `limits.h`, `stdbool.h`, `stdint.h`.
- Bloqués, avec un diagnostic : pointeurs (`POINTER_UNSUPPORTED`), pointeurs de fonction, `struct`, `union`, `enum`, `typedef`, `goto`, macros à paramètres, `#if`/`#ifdef` dans un fichier `.c`, tableaux de taille variable, variables `static` locales, `extern`, chaînes hors de `printf`/`puts`, fonctions variadiques, `main` avec arguments, affectation ou `++` à l'intérieur d'une expression, formats `%e`/`%g`, `switch` dont un cas non vide continue dans le suivant (`SWITCH_FALLTHROUGH`), fonction non `void` qui peut finir sans `return` (`MISSING_RETURN`), nom qui en masque un autre, en-têtes hors de la bibliothèque standard prise en charge. Avertissement `EVALUATION_ORDER` quand deux opérandes appellent des fonctions à effets (le C ne fixe pas leur ordre).
- Générateur Rust 2021 : annotations de type sur toutes les variables, `mut` seulement où il le faut (aucun avertissement de rustc sur le catalogue), mots réservés échappés (`r#match`), noms qui ne peuvent pas l'être refusés (`RESERVED_NAME`), dernière instruction en expression finale.
- Projets C : chaque fichier `.c` devient un module d'une bibliothèque Cargo (`src/<chemin>.rs`, `src/lib.rs`), chaque fichier qui définit `main()` un programme de `src/bin/` ; `Cargo.toml` (édition 2021, `overflow-checks = true` aussi en release) et `BUILD-rust.md`. Un en-tête `.h` n'est pas un module : ses constantes et prototypes vont dans chaque fichier qui l'inclut (statut « En-tête intégré aux modules ») ; un appel vers un autre fichier devient `use crate::util::{f};`. Noms de modules renommés quand Rust les réserve (`main.c` → `src/main_c.rs`, `lib.c`, `std.c`, dossier `bin/`).
- Vérification : `gcc -fsyntax-only` pour la source, `rustc --emit=metadata` (bibliothèque puis programmes) pour la cible, dans la sandbox (politiques `c-check`, `c-run`, `rust-check`, `rust-run` ; la chaîne d'outils Rust de rustup est montée en lecture seule).
- Validation en sandbox : un programme invité (`engine/conformance/harness/native.py`) compile puis exécute chaque appel dans son propre processus, côté C avec `-fsanitize=address,undefined`, côté Rust avec les contrôles de débordement. Les pilotes C et Rust sont écrits pour chaque plan à partir des signatures (`engine/conformance/native_driver.py`). Un comportement indéfini arrêté par les sanitizers et le panic Rust correspondant (dépassement d'entier, division par zéro, indice hors limites) sont comparés par leur nature, règle `UNDEFINED_BEHAVIOUR`. Valeurs de test propres aux entiers de taille fixe (un argument hors du type rend le cas non exécutable, jamais tronqué).
- Suite de conformité : sens `c->rust` (67 cas, catalogue `c_to_rust.txt` : 42 identiques, 1 avertissement, 24 bloqués ; chaque cas est traduit dans son propre projet). 787 cas en tout.
- Interface : source « C (sous-ensemble) » et cible « Rust (depuis C) » dans Traduction, exemple C → Rust ; cible « Rust (depuis C) » dans Projets ; ligne C → Rust sur l'accueil.

### Modifié
- Les versions d'outils d'un rapport de validation ne concernent plus que les langages du projet (moins d'exécutions en sandbox).
- Le résolveur d'imports connaît les `#include` du C (en-tête du système, en-tête du projet, fichier `.c` du même nom).
- Moteur `0.10.0-phase5` ; l'IR accepte les expressions `conditional` (opérateur ternaire).

## 0.9.0 — Non publiée (Phase 5 : JavaScript → TypeScript)

### Ajouté
- JavaScript → TypeScript, pour un fichier ou un projet. TypeScript n'ajoute que des types, effacés à l'exécution : le générateur réécrit le programme JavaScript tel quel (`var` reste `var`, `==` reste `==`, `i++` reste `i++`, `throw "texte"` reste `throw "texte"`, appels et méthodes inchangés) et n'y ajoute que des annotations. Aucune règle de Python n'est importée.
- Analyseur JavaScript : dialecte du parseur TypeScript (mêmes constructions), qui refuse les annotations de type (syntaxe TypeScript, invalide en JavaScript) et lit les commentaires JSDoc (`@param`, `@returns`, `@type` : `number`, `string`, `boolean`, `T[]`, `Array<T>`). Un type JSDoc hors de cette liste bloque la traduction (`JSDOC_TYPE_UNSUPPORTED`).
- Inférence des types, déterministe : chaque paramètre prend le type de sa JSDoc, sinon de sa valeur par défaut, sinon de ses usages (`a * 2`, `a < 3`, `a.push(1)`, `Math.sqrt(a)`, index…), sinon des arguments des appels, y compris depuis les autres modules d'un projet. Types de retour (avec `| undefined` quand la fonction peut finir sans `return`, `| null`), tableaux commencés vides (`const out = []` puis `out.push("x")` → `string[]`), récursion et récursion mutuelle. Rien n'est deviné : des types contradictoires, un `+` dont on ne sait s'il additionne ou concatène, bloquent avec `TYPE_REQUIRED` et un exemple de JSDoc à ajouter ; un paramètre qui n'entre dans aucune opération typée devient `unknown`.
- Refus explicites de ce que TypeScript strict rejette alors que JavaScript l'accepte : comparaison d'un nombre et d'un texte (`MIXED_TYPE_EQUALITY`), opération arithmétique sur un texte ou un booléen (`IMPLICIT_CONVERSION`), tableau aux éléments de types différents.
- `catch (err: any)` quand le bloc lit `err.message` : JavaScript peut lever n'importe quelle valeur, que TypeScript strict type `unknown`.
- Projets JavaScript : mêmes dossiers et noms (`src/lib/x.js` → `src/lib/x.ts`), imports `./x.js` → `./x.ts`, lanceurs `node src/main.js` → `node src/main.ts` (y compris ceux de `package.json`), `tsconfig.json` strict. Le code source est vérifié par `tsc --allowJs` (syntaxe seulement : JavaScript n'a pas de types), le code cible par `tsc --strict` ; les deux sont exécutés par Node dans la sandbox.
- Suite de conformité : sens `javascript->typescript` (68 cas, catalogue `javascript_to_typescript.txt` : 41 traduits à l'identique, 27 bloqués avec le diagnostic attendu). 720 cas en tout, environ 42 s. Un paramètre `unknown` est appelé avec des valeurs de plusieurs types.
- Interface : source « JavaScript (sous-ensemble) » dans Traduction (cible TypeScript seulement), exemple JavaScript → TypeScript ; cible « TypeScript (depuis Python ou JavaScript) » dans Projets ; ligne JavaScript → TypeScript sur l'accueil.

### Corrigé
- TypeScript et JavaScript : `return` suivi d'un saut de ligne ne rend rien (insertion automatique du point-virgule) ; l'analyseur lisait la ligne suivante comme valeur rendue.
- Analyseur TypeScript : un texte égal à un opérateur (`"-"`, `"+"`, `"("`) était pris pour cet opérateur dans certaines positions ; seule la ponctuation est maintenant comparée aux opérateurs.
- L'empreinte des résultats de conformité ne couvrait pas les connecteurs JavaScript, Java et C++ ni `engine/families.py` : un changement de ces fichiers ne signalait pas des résultats périmés.

### Modifié
- Le générateur TypeScript garde l'ordre du fichier source pour une source JavaScript (déclarations et instructions de module s'exécutent dans le même ordre) et ne met que les parenthèses nécessaires.
- L'assistance IA ne s'applique qu'aux sens Python → TypeScript et TypeScript → Python, pour lesquels son contrat et ses contrôles ont été écrits : un projet JavaScript → TypeScript est refusé (`AI_NOT_APPLICABLE`).
- Moteur `0.9.0-phase5`.

## 0.8.0 — Non publiée (Phase 5 : Python → C++)

### Ajouté
- Python → C++20, pour un fichier ou un projet : chaque module devient un en-tête (`.hpp`) dont le contenu est dans un espace de noms tiré de son chemin (`pkg/utils.py` → `pkg::utils`) ; `int` → `std::int64_t`, `float` → `double`, `str` → `std::string`, `bool` → `bool`, `list[T]` → `pyrt::list<T>` (référence partagée, comme en Python) ; valeurs par défaut sur les déclarations ; `None` implicite → `std::optional` ; bloc `__main__` en fonction `run_main()`.
- Bibliothèque `pyrt`, émise dans chaque en-tête par blocs (seulement ceux qui servent) : exceptions Python avec leurs noms, leurs messages et leur hiérarchie (`except ArithmeticError` intercepte `ZeroDivisionError`), division, division entière, modulo et puissance (messages de CPython 3.13, `OverflowError` d'une puissance qui dépasse la plage des flottants), index négatifs, longueur et index en points de code, véracité, égalité exacte entre entiers et flottants, `str`, `repr` et `print` (chiffres les plus courts, tables Unicode de Python pour `repr`), `int()` et `float()` (espaces et chiffres Unicode, `_` entre chiffres), `round()` au pair, `sqrt`, `floor`, `ceil`, `abs`, `min`, `max`. Comparée à Python sur 128 060 valeurs (affichage des flottants, lecture des textes, divisions), la plupart tirées au hasard : aucune différence.
- Ordre d'évaluation : C++ ne fixe pas l'ordre des opérandes ni des arguments ; quand cet ordre pourrait se voir (deux appels, un appel et une lecture de liste, deux exceptions différentes), le code évalue les valeurs une à une, dans l'ordre de Python.
- `finally` reproduit par un objet qui exécute le bloc à la sortie (fin, `return` ou exception) ; `range()` évalue ses bornes une fois.
- Vérification par `g++ -fsyntax-only` dans la sandbox (politiques `cpp-check` et `cpp-run`), repli hors sandbox signalé comme pour `tsc` et `javac`.
- Comparaison des comportements en sandbox : le validateur écrit un programme C++ pour chaque plan d'appels ou de tests ; `cxx.py` le compile puis l'exécute dans la même exécution de la sandbox, avec le même protocole que pour Python, Node et Java.
- Projets vers C++ : en-têtes aux mêmes chemins, lanceurs `launch/*.cpp` (avec `main()`), `launch/run_tests.cpp`, `BUILD-cpp.md` (`g++ -std=c++20 -O2 -fwrapv`).
- Règles d'équivalence propres à C++ : mots réservés, macros de la bibliothèque C (`errno`, `EOF`, `INT64_MAX`…), noms des variables temporaires, littéral au-delà de 2^63 - 1 (refus) ; débordement d'un `std::int64_t`, puissance d'exposant non entier (avertissements). La lecture de `str(err)` d'une exception interceptée et la modification des bornes d'un `range()` sont traduites, car reproduites exactement.
- Suite de conformité : sens `python->cpp` (142 cas : le catalogue Python, avec les attentes et 12 cas propres à C++ de `python_to_cpp.txt`). 652 cas en tout, environ 45 s.
- Interface : cible « C++ (depuis Python) » dans Traduction et Projets, exemple Python → C++.

### Corrigé
- Le validateur lisait les événements des harnais avec `splitlines()`, qui coupe aussi au caractère U+2028 : une valeur rendue par `JSON.stringify` (TypeScript, JavaScript) qui contenait ce caractère faisait perdre son résultat. Les événements sont maintenant séparés aux seuls sauts de ligne.

### Modifié
- Vers C++, les appels de tous les modules d'un projet sont regroupés dans une seule exécution : chaque exécution compile un programme.
- L'assistance IA refuse un projet vers C++, comme vers JavaScript et Java.
- Moteur `0.8.0-phase5`.

### Documentation
- README réécrit : badges, icônes, sommaire, tableau des cinq sens avec leurs chiffres de conformité (cas `same`, `warned`, `blocked`), constructions traduites et bloquées, prérequis de développement (JDK 21, g++ 14), arborescence du monorepo, table de la documentation, feuille de route par phase.
- CONTEXT.md complété : état chiffré, tout ce qui a été fait phase par phase (avec les commits), méthode suivie pour ajouter un couple de langages, règles de travail, et l'ensemble du reste à faire (release, réserves de la Phase 4.1, documentation à rattraper, prochains couples, constructions encore bloquées, limites connues de chaque sens, plateformes).

## 0.7.0 — Non publiée (Phase 5 : Python → Java)

### Ajouté
- Python → Java 21, pour un fichier ou un projet : chaque module devient une classe finale de méthodes statiques (paquet par défaut) ; `int` → `long`, `float` → `double`, `str` → `String`, `bool` → `boolean`, `list[T]` → `List<T>` ; valeurs par défaut en surcharges ; bloc `__main__` en `main(String[])` ; exceptions Python connues traduites vers leurs équivalents Java.
- Fonctions utilitaires `__py*` qui reproduisent Python dans le code Java : division, division entière et modulo (avec les messages de ZeroDivisionError), index négatifs, longueur et index en points de code, véracité, égalité, texte des valeurs (`str`, `print`, `repr` des flottants vérifié sur 69 254 valeurs), `int()`, `float()`, `round()` au pair, `sqrt`, `floor`, `ceil`.
- Vérification par `javac` dans la sandbox (politiques `java-check` et `java-run`), repli hors sandbox signalé comme pour `tsc`.
- Comparaison des comportements en sandbox : `Harness.java` compile les classes en mémoire puis appelle les fonctions, les tests et les points d'entrée, avec le même protocole que pour Python et Node.
- Projets vers Java : noms de classes uniques (`pkg/utils.py` → `pkg/PkgUtils.java` si `Utils` est pris), lanceurs `java -cp out Classe`, `RunTests.java`, `BUILD-java.md`.
- Règles d'équivalence propres à Java : noms réservés Java, littéral au-delà de 2^63 - 1 (refus) ; débordement d'un `long`, puissance d'un flottant (avertissements). Une fonction qui rend `None` implicitement rend `null` (type `Long`, `Double`…).
- Suite de conformité : sens `python->java` (135 cas : le catalogue Python, avec les attentes et 5 cas propres à Java de `python_to_java.txt`). 510 cas en tout, 30 s.
- Interface : cible « Java (depuis Python) » dans Traduction et Projets, exemple Python → Java.

### Modifié
- La suite de conformité découpe chaque sens en projets d'une douzaine de cas exécutés en parallèle : quatre sens en 30 s (trois en 24 s auparavant).
- Le message d'information de la division entière `//` ne cite plus seulement TypeScript.
- L'assistance IA refuse un projet vers Java, comme vers JavaScript.
- Moteur `0.7.0-phase5`.

## 0.6.0 — Non publiée (Phase 5 : Python → JavaScript)

### Ajouté
- Python → JavaScript, pour un fichier ou un projet : modules ES2022, types de la source en commentaires JSDoc. Le code est celui du générateur TypeScript sans la syntaxe des types, avec les mêmes règles d'équivalence.
- Vérification du JavaScript produit par `tsc --checkJs --strict` (dans la sandbox) et comparaison des comportements en sandbox, comme pour TypeScript.
- Projets vers JavaScript : fichiers `.js`, lanceurs `launch/*.js`, `run_tests.js`, `tsconfig.json` en `checkJs`, script `npm run typecheck`.
- Suite de conformité : sens `python->javascript` (130 cas, le catalogue Python). 375 cas en tout ; les trois sens tournent en parallèle (24 s au lieu de 52 s).
- Interface : cible « JavaScript (depuis Python) » dans Traduction et Projets, exemple Python → JavaScript.

### Modifié
- Seuls les sens réellement testés sont proposés : TypeScript → JavaScript et JavaScript comme source restent indisponibles.
- Résultats de conformité : `engine/conformance/results/conformance.json` (anciennement `python-typescript.json`).
- L'assistance IA refuse clairement un projet vers JavaScript : son contrat et ses contrôles ne couvrent que Python et TypeScript.
- Le lanceur du paquet n'attend plus le navigateur et ne le laisse plus écrire dans le terminal.
- Moteur `0.6.0-phase5`.

### Corrigé
- `scripts/benchmark_engine.py` remplace le validateur avec la même signature que l'original.

## 0.5.1 — 2026-12-20 (Phase 4.1 : Consolidation du moteur Python ↔ TypeScript)

Publiée le 2026-12-21 en préversion (`v0.5.1`), avec le paquet `codetranslator_0.5.1_amd64.deb`.

### Ajouté
- Suite de conformité (`engine/conformance/suite.py`) : 245 cas dans les deux sens, exécutés en sandbox, résultats enregistrés avec une empreinte du code.
- Matrice de compatibilité fondée sur ces résultats : champ `verification` et états `SUPPORTED`, `PARTIAL`, `UNSUPPORTED`, `NOT_VERIFIED` par construction, affichés dans « État du moteur ».
- Règles d'équivalence : `LITERAL_PRECISION`, `SEQUENCE_OPERATOR`, `BOOLEAN_ARITHMETIC`, `MIXED_TYPE_EQUALITY`, `RESERVED_NAME` (refus) ; `MATH_DOMAIN`, `INTEGER_PRECISION`, `STRING_LENGTH_UNITS`, `LOOP_BOUND_INTEGER`, `ZERO_DIVISION_MESSAGE`, `TYPE_UNKNOWN_OPERATION` (avertissements).
- Modulo de Python reproduit exactement en TypeScript (`__pyMod`).
- Jeton d'accès (`CODETRANSLATOR_ACCESS_TOKEN`) pour une écoute hors de la machine ; `CODETRANSLATOR_REQUIRE_SANDBOX`.
- `npm run validate` : tous les contrôles en local et en parallèle, avec un verdict `VALIDÉ`, `INCOMPLET` ou `ÉCHEC`. `ruff` et `mypy` en font partie s'ils sont installés.
- Paquet Debian `amd64` (`npm run build:deb`) : commande `codetranslator`, entrée de menu, serveur démarré à la demande. Le paquet est déballé, lancé et testé avant d'être conservé.
- `npm run test:server`, `python3 -m sandbox.report`, `scripts/benchmark_engine.py`, `package-lock.json`, `.nvmrc`.
- Audit : `docs/audit/phase-4.1-*.md`.

### Modifié
- Le serveur écoute sur `127.0.0.1`, refuse les noms d'hôte et origines étrangers, ne sert plus la base ni les projets, et n'ouvre plus le port 24678.
- `tsc` tourne dans la sandbox pendant la traduction ; sinon sur la machine avec un environnement réduit, et le résultat le dit.
- Une erreur de syntaxe dans un fichier ne masque plus les erreurs de types des autres.
- Le parseur TypeScript exige une vraie fin d'instruction (`x = a as number;` n'est plus lu comme trois instructions).
- Interface : « compilation : non vérifiée » quand rien n'a été vérifié, « (hors sandbox) » le cas échéant ; libellés « Phase 1 » retirés.
- Le message d'une traduction ne dit plus « effectuée » quand le code généré ne compile pas ou n'a pas été vérifié ; l'interface en affiche la raison.
- La validation est locale. Le workflow GitHub, réécrit sans erreur masquée, ne se lance plus que manuellement.
- Référence FastAPI : les routes POST lisent leur corps JSON (elles répondaient toutes 422) ; contrôle des noms d'hôte.
- Import, analyse et traduction d'un projet de 200 fichiers : durée totale réduite de 20 à 25 % (mesuré).
- Code Python vérifié par `ruff` 0.8.6 et `mypy` 2.5.0 (versions fixées) : un import et une variable inutilisés retirés, 62 types imprécis corrigés, sans changement de comportement.

### Supprimé
- `data/codetranslator.sqlite` n'est plus suivi par git (le fichier local est conservé).

## 0.5.0 — 2026-12-20 (Phase 4 : Assistance IA facultative)

### Ajouté

- Assistance IA pour les éléments bloqués d'un projet : traduction, correction, explication. Désactivée par défaut.
- Fournisseur Ollama, et fournisseur expérimental pour les services compatibles « chat completions ». Les modèles « cloud » d'Ollama sont traités comme distants.
- Réponses structurées selon un schéma strict et versionné ; contrôle des noms, dépendances, appels interdits, syntaxe, compilation, tests et comportement avant toute décision.
- Aperçu exact des données, masquage des secrets, retrait des commentaires, confirmation de chaque envoi distant, journal des fournisseurs.
- Onglet « Assistance IA » : comparaison, incertitudes, acceptation, refus, retour arrière, historique. Le code d'IA est signalé jusque dans l'export.

### Modifié

- Les projets TypeScript exportés activent `erasableSyntaxOnly` et demandent TypeScript 5.8 : Node exécute les fichiers sans les transformer, et ne sait pas lire certaines syntaxes.
- Les réglages de l'IA ne sont modifiables que depuis la machine locale.

### Supprimé

- Dépendance `@google/genai` et clé `GEMINI_API_KEY`, qui n'étaient pas utilisées.
- Fournisseurs IA fictifs des phases précédentes.

## 0.4.0 — 2026-12-20 (Phase 3 : Sandbox et validation comportementale)

### Ajouté

- Sandbox Bubblewrap pour Linux x86-64 : espaces de noms, filtre seccomp, limites cgroup relues dans le noyau, auto-test avant usage. Sans elle, toute exécution est refusée.
- Validation de la source et de la cible : syntaxe, compilation, tests, programmes et appels de fonctions avec les mêmes entrées.
- Rapport de conformité en JSON et Markdown, joint aux exports. Il ne conclut jamais à l'équivalence.
- Onglet Validation des projets, validation d'un fichier dans Traduction, état de la sandbox dans « État du moteur ».
- Tests d'attaque de la sandbox et tests du validateur.

### Modifié

- Le moteur Python ne reçoit plus les variables d'environnement du serveur dont le nom évoque un secret.
- `DependencyPolicy` : seule `DENY_ALL` est acceptée.

### Corrigé

- Index de liste : vers TypeScript, `values[i]` garde le comportement de Python (index négatif depuis la fin, exception hors des limites) grâce à des fonctions d'accès générées, et `values[-1]` n'est plus bloqué. Vers Python, une lecture hors des limites rend `None` et une écriture hors des limites lève `IndexError`, avec l'avertissement `INDEX_OUT_OF_RANGE`.
- Division par zéro : vers TypeScript, `/`, `//` et `%` lèvent une exception comme en Python au lieu de rendre `Infinity` ou `NaN`. Vers Python, l'avertissement `DIVISION_BY_ZERO` signale que `ZeroDivisionError` sera levée.

## 0.3.0 — 2026-12-19 (Phase 2 : Projets multi-fichiers)

### Ajouté

- Import contrôlé d'un dossier, d'une archive ZIP, d'un dépôt Git local ou d'un dépôt GitHub public (`engine/project/importer.py`).
- Graphe de dépendances : imports, cycles, fichiers introuvables, points d'entrée, modules inutilisés.
- Analyse globale, traduction multi-fichiers annulable et reprenable, comparaison, export dans un nouveau dossier et en ZIP.
- IR v0.3.0 : liaisons d'import, chemins résolus, instructions d'entrée, modèle de projet. Migration automatique depuis v0.1.0 et v0.2.0.
- Espace Projets dans l'interface et routes `/api/v1/projects/*`.
- Cinq projets de démonstration (`examples/projects/`).

### Corrigé : traductions fausses acceptées en Phase 1

Ces constructions sont maintenant traduites correctement :

- `a // (b + c)` et `(-x) ** 2`, qui perdaient leurs parenthèses ;
- `range(10, 0, -1)`, `i <= n` et les boucles décroissantes ;
- les échappements `\u00e9`, les commentaires JSDoc sur plusieurs lignes ;
- une variable locale portant le nom d'une variable de module.

Celles-ci sont maintenant bloquées avec un diagnostic : index négatif `a[-1]`, modification d'une variable de module par une fonction, `1e5`, `.toUpperCase()`, `Math.PI`, plusieurs `except`.

## 0.2.0 — 2026-12-19 (Phase 1 : Moteur réel Python ↔ TypeScript)

- Unification d'une source de vérité unique côté Python (`engine/cli.py`) appelée par la passerelle Express (`server.ts`) et par FastAPI (`backend/api/app.py`).
- Évolution rétrocompatible de l'IR vers `v0.2.0` avec migration automatique depuis `v0.1.0`.
- Ajout des adaptateurs réels `languages/python/` (analyseur AST + générateur + validateur `ast.parse`) et `languages/typescript/` (lexer/parser récursif + générateur + validateur `tsc --noEmit --strict`).
- Ajout du hook Tree-sitter (`engine/analysis/treesitter.py`) et des grammaires épinglées dans `pyproject.toml`.
- Ajout d'un corpus permanent de 34 scénarios bidirectionnels (`tests/corpus_phase1.py`) et de 11 cas bloquants non pris en charge/erreurs de syntaxe.
- Branchement complet de l'interface React/Monaco sur la traduction bidirectionnelle, l'inspecteur IR, les diagnostics et la validation cible.

## 0.1.0 — 2026-12-19 (Phase 0 : Fondations architecturales)

- Création du monorepo (`apps/`, `backend/`, `engine/`, `languages/`, `ai/`, `sandbox/`, `shared/schemas/`, `tests/`, `docs/`).
- Définition du schéma IR versionné `0.1.0` (17 structures typées, validation, sérialisation déterministe, registre de migrations).
- Ajout du contrat `LanguageAdapter`, du registre et du connecteur expérimental `demo-exp`.
- Ajout des contrats IA optionnels désactivés par défaut et des politiques de sécurité Sandbox.
- Initialisation de SQLite local-first avec migrations reproductibles.
- Implémentation de l'API `/api/v1` (référence FastAPI + pont live Express/`node:sqlite`).
- Création de l'interface React/TypeScript/Monaco en mode clair et sombre.
- Ajout des tests Python automatisés et de la configuration CI GitHub Actions.

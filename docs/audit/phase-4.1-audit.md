# Phase 4.1 — Audit du moteur Python ↔ TypeScript

La partie 1 a été écrite **avant toute modification**, à partir du commit `5b80487` (Phase 4). La partie 2, ajoutée à la
fin, indique ce qui a été corrigé et ce qui reste ouvert.

## 1. État initial (avant modification)

### Mesures de départ

| Contrôle | Commande | Résultat observé |
| --- | --- | --- |
| Tests Python | `python3 -m unittest discover -s tests` | 128 tests réussis, 76 s |
| Types du frontend | `npm run lint` | réussi |
| Compilation du frontend | `npm run build` | réussie |
| Constructions isolées | 115 extraits Python et 96 extraits TypeScript traduits puis exécutés en sandbox | défauts listés ci-dessous |

Environnement : Debian (noyau 6.12, x86-64), Python 3.13.5, Node 22.24.0, npm 10.9.9, Bubblewrap disponible. `ruff`, `mypy`,
`pytest` et `bun` ne sont pas installés sur cette machine.

### Méthode

Chaque construction est traduite par le moteur, puis la source et la cible sont exécutées dans la sandbox avec les mêmes
entrées. Un « défaut silencieux » est une différence observée qu'aucun diagnostic n'annonçait. L'API a été éprouvée avec des
requêtes réelles sur une instance de test séparée.

### Problèmes confirmés

| N° | Gravité | Problème | Preuve |
| --- | --- | --- | --- |
| A1 | **P0** | `npm run dev` et `npm start` servent les fichiers du dépôt par Vite : `GET /data/codetranslator.sqlite` renvoie la base, et les projets importés sont sous `data/workspaces`. | 200, 61 440 octets |
| A2 | **P0** | Le serveur écoute sur `0.0.0.0` sans authentification : toute machine du réseau local lit les projets. | `curl http://<ip locale>:3177/api/v1/projects` → 200 |
| A3 | **P0** | `tsc` ne vérifie plus les types dès qu'un fichier a une erreur de syntaxe. Un fichier mal typé est alors annoncé « traduit » parce qu'un autre est syntaxiquement faux. | `a.ts` (syntaxe) + `b.ts` (type) : seule `a.ts` est signalée |
| A4 | P1 | Aucun contrôle de `Host` ni d'`Origin` hors de quelques routes : un site web peut lire les projets (DNS rebinding) ou en créer. | `Host: evil.example` → 200 ; `Origin: https://evil.example` → 201 |
| A5 | P1 | Le canal de rechargement de Vite écoute sur toutes les interfaces (`*:24678`). | `ss -ltnp` |
| A6 | P1 | Le `tsc` lancé pendant la traduction lit du code généré hors de la sandbox, avec tout l'environnement du serveur, sans limite de mémoire. | `languages/typescript/validator.py` |
| A7 | P1 | Grands entiers littéraux (> 2^53) : valeur changée sans diagnostic, dans les deux sens. | `n + 9007199254740993` |
| A8 | P1 | `math.sqrt` / `Math.sqrt` d'un nombre négatif : exception d'un côté, NaN de l'autre, sans diagnostic. | sonde `math1`, `math` |
| A9 | P1 | `for (let i = 0; i < n; …)` avec `n` décimal : `range()` lève TypeError en Python, sans diagnostic. | sonde `for_classic` |
| A10 | P1 | La matrice de compatibilité repose sur des booléens écrits à la main, pas sur des résultats de tests. | `languages/registry.py` |
| A11 | P1 | CI : `\|\| true` sur l'installation et sur `ruff` ; aucun fichier de verrouillage utilisé ; Node non fixé. | `.github/workflows/ci.yml` |
| A12 | P2 | `liste + liste`, `liste * n`, `texte * n`, `max(liste)`, booléen comparé à un nombre : refusés seulement par `tsc`, avec un message incompréhensible. Combiné à A3, ils passaient pour traduits. | sondes `list_add`, `list_mul`, `str_mul`, `minmax`, `bool_eq` |
| A13 | P2 | Mots réservés de la cible (`new`, `lambda`…) : rejetés après coup par le compilateur, sans explication. | sondes `reserved` |
| A14 | P2 | Entiers Python sans limite de taille : `100!` perd ses chiffres en TypeScript, sans diagnostic. | sonde `recursion` |
| A15 | P2 | Longueur d'une chaîne contenant un emoji : caractères en Python, unités UTF-16 en TypeScript, sans diagnostic. | à confirmer par un test |
| A16 | P2 | Requête JSON mal formée : réponse 500 au lieu de 400. | `{"error":"Erreur interne…"}` |
| A17 | P2 | Interface : « validation : échec » s'affiche aussi quand la vérification n'a pas eu lieu. Étiquettes « Phase 1 » périmées. | `TranslateView.tsx` |
| A18 | P2 | La validation refuse l'exécution sans sandbox, mais rien n'indique dans le résultat d'une traduction où `tsc` a tourné. | `validator.py` |
| A19 | P3 | `pyproject.toml` et `package.json` : versions et descriptions périmées, version de Node non déclarée. | lecture |
| A20 | P3 | Le test d'annulation de la sandbox regarde toutes les exécutions de la machine : il échoue si une autre tourne. | observé en Phase 4 |
| A21 | P3 | La référence FastAPI n'expose ni projets importés, ni validation, ni assistance. | `backend/api/app.py` |

### Écarts entre la documentation et le code

- Les connecteurs annoncent « Phase 1 » et des limites antérieures aux corrections d'index et de division.
- La matrice parle d'un sous-ensemble « opérationnel » sans lien avec un test.
- La configuration Desktop est un squelette : aucune application Desktop n'est construite ni testée.

Défauts trouvés après la rédaction de la partie 1 :

| N° | Gravité | Problème | Preuve |
| --- | --- | --- | --- |
| A22 | P1 | Le parseur TypeScript terminait une instruction sans `;` même sur la même ligne : `const x = a as number;` devenait trois instructions, refusées par un `UNDEFINED_SYMBOL` trompeur. | cas `type_assertion` de la suite |
| A23 | P1 | La référence FastAPI répondait 422 à **toutes** les routes POST : `from __future__ import annotations` lui faisait lire le corps JSON comme un paramètre d'URL. | essai uvicorn réel |
| A24 | P2 | `data/codetranslator.sqlite` était suivi par git (0 projet, 3 travaux, 5 paramètres). | `git ls-files` |
| A25 | P2 | L'interface charge Monaco et des polices depuis Internet. | `index.html`, `CodeSurface` |
| A26 | P2 | Le message d'une traduction disait « effectuée » même quand le code généré ne compilait pas ; la raison d'une compilation non vérifiée n'apparaissait qu'au survol. | `engine/core/__init__.py`, `TranslateView.tsx` |

## 2. Corrections et points ouverts

| N° | État | Ce qui a été fait | Preuve |
| --- | --- | --- | --- |
| A1 | Corrigé | Liste blanche des chemins servis par Vite, `fs.allow` restreint | `npm run test:server` ; en production, ces chemins renvoient `index.html` |
| A2 | Corrigé | Écoute sur `127.0.0.1` ; autre adresse seulement avec jeton | `npm run test:server` |
| A3 | Corrigé | Fichiers en erreur de syntaxe retirés, `tsc` relancé sur le reste | `tests/test_phase41_validation.py` |
| A4 | Corrigé | Contrôle de `Host`, d'`Origin` et des en-têtes de mandataire | `npm run test:server` |
| A5 | Corrigé | Canal de Vite sur le serveur HTTP, plus de port 24678 | `ss -ltnp` |
| A6 | Corrigé avec réserve | `tsc` en sandbox ; sans sandbox, sur la machine avec environnement réduit et limites, signalé | `tests/test_phase41_validation.py` ; le risque hors sandbox est réduit, pas éliminé |
| A7–A15 | Corrigés | Refus ou avertissements dédiés ; modulo de Python exact | suite de conformité 245/245, `tests/test_phase41_conformance.py` |
| A10 | Corrigé | Matrice calculée à partir des résultats enregistrés, invalidée si le code change | `tests/test_phase41_conformance.py` |
| A11 | Corrigé, non exécuté | CI réécrite en tâches séparées, sans `\|\| true` | workflow jamais exécuté ; remplacé par la validation locale (`npm run validate`) |
| A16 | Corrigé | 400 `BAD_REQUEST` | `npm run test:server` |
| A17 | Corrigé | « compilation : non vérifiée », « (hors sandbox) », libellés « Phase 1 » retirés | vérifié dans le navigateur |
| A18 | Corrigé | Champ `isolation` dans le résultat | `tests/test_phase41_validation.py` |
| A19 | Corrigé | Versions 0.5.1, `engines` Node, descriptions | lecture |
| A20 | Corrigé | Les trois tests concernés suivent leur propre unité ; deux échouaient encore quand d'autres sandbox tournaient | `tests/test_phase3_sandbox.py` |
| A21 | Partiel | Corps JSON et noms d'hôte corrigés (A23) ; projets importés, validation et IA restent absents de FastAPI | `tests/test_phase41_fastapi.py` |
| A22 | Corrigé | `end_statement()` : fin d'instruction obligatoire | `tests/test_phase41_conformance.py` |
| A23 | Corrigé | Annotations évaluées normalement | `tests/test_phase41_fastapi.py` |
| A24 | Corrigé | Retiré de l'index git, ignoré | `git status` |
| A26 | Corrigé | Trois messages distincts : vérifié, en échec, non vérifié ; raison affichée | `tests/test_phase41_validation.py`, navigateur |
| A25 | **Ouvert** | Documenté dans SECURITY.md ; repli sur une zone de texte sans réseau | — |

Autres points ouverts :

- `ruff` 0.8.6 et `mypy` 2.5.0 ont été installés après l'audit, le 2026-12-21. `ruff` a relevé un import et une variable
  inutilisés ; `mypy`, 31 types imprécis dans le code et 31 dans les tests, sans bogue trouvé à la relecture. Tout est corrigé.
  `npm run validate` les lance s'ils sont installés, et signale leur absence sinon. `mypy` n'est pas en mode strict : il ne
  vérifie pas le corps des fonctions sans annotation.
- Décision du 2026-12-21 : pas de CI distante (GitHub demande une facturation). La validation se fait en local par
  `npm run validate`, donc sur une seule machine et une seule version de Python (3.13) : la compatibilité avec Python 3.11
  et 3.12 et avec d'autres distributions Linux n'est pas vérifiée. Le workflow GitHub reste lançable à la main ; il n'a
  jamais tourné.
- L'application Desktop (Tauri) n'est ni construite ni testée.
- `bun.lock` est conservé mais n'est plus la référence : `package-lock.json` l'est.
- Le message d'une division décimale par zéro diffère (avertissement, pas correction).
- La traduction d'un projet refait l'analyse de l'import ([performances](phase-4.1-performance.md)).

### États de l'interface vérifiés dans le navigateur

| État | Comment il a été obtenu | Affichage |
| --- | --- | --- |
| Succès, compilation en sandbox | instance normale | « compilation : ok » |
| Pas de sandbox | instance sans bus systemd utilisateur : l'auto-test échoue vraiment | « compilation : ok (hors sandbox) », « Exécution refusée », raison de l'échec |
| Pas de sandbox, `CODETRANSLATOR_REQUIRE_SANDBOX=1` | même instance | « compilation : non vérifiée » ; projet : « Traduction partielle : compilation non vérifiée » ; bouton de validation désactivé |
| Échec de compilation | générateur volontairement fautif ; sa réponse, simulée dans la page | « compilation : échec », erreur `tsc` affichée |
| Matrice à jour, puis périmée | modification du moteur sans relancer la suite | « Vérifié pour un sous-ensemble défini », puis « Résultats périmés » |

Les états des propositions de l'IA n'ont pas été revus dans le navigateur pendant cette phase ; leurs tests automatiques passent.

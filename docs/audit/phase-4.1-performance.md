# Phase 4.1 — Performances mesurées

Toutes les valeurs ci-dessous ont été mesurées sur une seule machine. Elles ne valent pas pour une autre configuration.

## Méthode

```bash
python3 scripts/benchmark_engine.py          # tableau
python3 scripts/benchmark_engine.py --json   # données brutes
```

Le script génère des projets synthétiques (ils ne servent qu'à la mesure et ne font pas partie du catalogue de
conformité). Chaque scénario tourne dans son propre processus, pour que le pic de mémoire soit le sien
(`ru_maxrss` du processus, interpréteur compris). Les étapes mesurées passent par `ProjectService`, comme l'application :

- **import** : copie, inventaire, analyse initiale ;
- **analyse** : lecture, IR, graphe de dépendances, génération à blanc ;
- **traduction** : génération, écriture des fichiers, vérification de types du projet cible ;
- **dont tsc** : la part de la traduction passée dans `tsc` (cible TypeScript seulement ; la cible Python est vérifiée par
  `ast`, sans `tsc`).

Environnement : Debian 13, noyau 6.12.122, x86-64, 16 processeurs logiques, 31 Gio de mémoire, Python 3.13.5,
Node v22.24.0, tsc 7.1.2 (binaire natif), sandbox Bubblewrap disponible (donc `tsc` tourne dans la sandbox).

## Résultats (deux exécutions successives, après optimisation)

| Scénario | Fichiers | Lignes | Import | Analyse | Traduction | dont tsc | Total | Mémoire max | Résultat |
| --- | ---: | ---: | --- | --- | --- | --- | --- | --- | --- |
| Petit fichier | 1 | 30 | 0,004 s | 0,003 s | 0,20–0,22 s | 0,19–0,21 s | 0,20–0,22 s | 28 Mo | traduit |
| Multi-fichiers | 20 | 1 095 | 0,08 s | 0,08 s | 0,27–0,28 s | 0,19–0,20 s | 0,42–0,44 s | 31 Mo | 20 traduits |
| Nombreux imports (50 vers 1) | 51 | 1 070 | 0,08 s | 0,08 s | 0,30–0,32 s | 0,21–0,23 s | 0,46–0,49 s | 32 Mo | 51 traduits |
| Dépendances circulaires | 10 | 310 | 0,03 s | 0,02–0,03 s | 0,22–0,24 s | 0,20–0,21 s | 0,27–0,29 s | 29 Mo | 10 traduits, 1 cycle signalé |
| Constructions partielles | 30 | 1 285 | 0,08 s | 0,07 s | 0,26–0,30 s | 0,18–0,22 s | 0,42–0,45 s | 32 Mo | 10 refusés, 20 incomplets (ils dépendent d'un module refusé) |
| Grand projet Py → TS | 200 | 20 995 | 1,62–1,64 s | 1,65 s | 1,93–2,02 s | 0,22–0,27 s | 5,2–5,3 s | 81 Mo | 200 traduits |
| Grand projet TS → Py | 200 | 23 999 | 2,03 s | 1,85–1,89 s | 2,00–2,07 s | sans objet | 5,9–6,0 s | 88 Mo | 200 traduits |

Le coût fixe de `tsc` dans la sandbox est d'environ 0,2 s par vérification, ce qui domine les petits projets. Au-delà,
le temps croît à peu près linéairement avec le nombre de lignes (200 fichiers ≈ 10 × 20 fichiers).

## Optimisation effectuée

Profilage (`cProfile`) de l'import du grand projet Py → TS : 65 % du temps passait dans `walk` (parcours récursif de l'IR
par générateurs imbriqués, appel de `dataclasses.fields` à chaque nœud) et dans le calcul anticipé de `has_float`.

- `walk` est devenu itératif, avec la liste des champs mise en cache par classe ;
- `has_float` n'est calculé que lorsqu'une division en a besoin.

Vérification : le nouvel ordre de parcours est **identique** à l'ancien sur les 201 modules du catalogue (comparaison
nœud par nœud), et les 245 cas de conformité restent conformes.

| Grand projet | Avant | Après |
| --- | --- | --- |
| Py → TS, total | 6,79 s | 5,09–5,32 s |
| TS → Py, total | 7,48 s | 5,75–5,99 s |

(« Avant » : une seule exécution, même machine, même script.)

## Limites connues, non traitées

- Le total du tableau additionne import, analyse et traduction, et chaque étape analyse le projet. Dans l'application, l'étape
  « analyse » ne tourne à part que si l'on inverse le sens de traduction : importer puis traduire coûte donc import +
  traduction, soit environ 3,6 s pour le grand projet Py → TS. La traduction relit le projet au lieu de réutiliser l'analyse
  de l'import : chaque action est un processus distinct, et un cache sur disque devrait être invalidé sans erreur.
- Le lieur (`engine/project/linker.py`) reconstruit chaque fonction même sans import à réécrire.
- Aucune mesure sur Windows, macOS ou une machine plus modeste.

# Phase 4.1 — Conformité Python ↔ TypeScript

## Ce qui est vérifié, et ce qui ne l'est pas

La suite de conformité traduit **245 cas** (130 de Python vers TypeScript, 115 de TypeScript vers Python), puis exécute la
source et la cible dans la sandbox avec les mêmes entrées. Chaque cas annonce ce qu'il attend :

| Attendu | Signification | Py → TS | TS → Py |
| --- | --- | ---: | ---: |
| `same` | traduit sans avertissement, et même comportement sur toutes les entrées générées | 41 | 32 |
| `warned` | traduit, avec le diagnostic qui annonce la différence connue | 19 | 20 |
| `blocked` | refusé, avec le diagnostic attendu (jamais une approximation) | 70 | 63 |

Un cas n'est conforme que si le moteur fait **exactement** ce qui est attendu : un cas `same` qui produit une seule
différence, ou qu'aucune entrée n'a pu comparer, échoue ; un cas `blocked` refusé pour une autre raison que celle attendue
échoue aussi. Une différence silencieuse ne peut donc pas être enregistrée comme un succès.

**Limites.** Réussir ces tests ne prouve pas l'équivalence : seules les entrées générées ont été essayées. Le catalogue ne
couvre qu'un sous-ensemble de chaque langage. Python et TypeScript ne sont conformes **dans leur ensemble** ni l'un ni
l'autre : leur statut reste `experimental` et `conformance_tests_passed` reste faux.

## Exécution

```bash
python3 -m engine.conformance.suite           # vérifie, n'écrit rien
python3 -m engine.conformance.suite --write   # enregistre engine/conformance/results/conformance.json (python-typescript.json jusqu'à la 0.5.1)
```

Dernière exécution enregistrée : 245/245 cas conformes à l'attendu, 57,1 s, 742 comparaisons d'exécution
(395 + 347), le 2026-12-21. Environnement : Debian 13, noyau 6.12, x86-64, Python 3.13.5, Node v22.24.0, tsc 7.1.2,
sandbox Bubblewrap.

Le fichier de résultats porte une **empreinte** (SHA-256 du moteur, des connecteurs, du catalogue et du harnais). Si le code
change sans que la suite soit relancée, la matrice affiche « Connecteur expérimental — résultats périmés » et toutes les
constructions passent à `NOT_VERIFIED`. Le test `tests/test_phase41_conformance.py` échoue dans ce cas.

Sans sandbox, la suite ne s'exécute pas : `SuiteRunTests` est **ignoré** avec la raison, et `npm run validate` rend alors `INCOMPLET`.
Un test ignoré n'est pas compté comme réussi.

## Matrice issue des résultats

L'état d'une construction se déduit uniquement des cas enregistrés :

- `SUPPORTED` : tous ses cas sont `same` et conformes ;
- `PARTIAL` : un mélange de cas identiques, annoncés ou refusés ;
- `UNSUPPORTED` : tous ses cas sont refusés avec diagnostic ;
- `NOT_VERIFIED` : pas de résultat à jour, ou un cas qui ne se comporte pas comme attendu.

| Construction | Python → TypeScript | TypeScript → Python |
| --- | --- | --- |
| Variables et constantes | PARTIAL (11 cas, 3 identiques, 8 refusés) | PARTIAL (10, 4, 6) |
| Types primitifs et opérateurs | PARTIAL (27 cas) | PARTIAL (27 cas) |
| Chaînes de caractères | PARTIAL | PARTIAL |
| Conversions et affichage | PARTIAL | PARTIAL |
| Fonctions | PARTIAL | PARTIAL |
| Paramètres par défaut | PARTIAL | SUPPORTED (1 cas) |
| Fonctions anonymes | UNSUPPORTED | UNSUPPORTED |
| Conditions | PARTIAL | PARTIAL |
| Boucles | PARTIAL | PARTIAL |
| Listes et tableaux | PARTIAL | PARTIAL |
| Dictionnaires et objets | UNSUPPORTED | UNSUPPORTED |
| Classes, héritage | UNSUPPORTED | UNSUPPORTED |
| Exceptions | PARTIAL | PARTIAL |
| Modules et imports | PARTIAL | PARTIAL |
| Async, générateurs, compréhensions, décorateurs | UNSUPPORTED | UNSUPPORTED |
| Interfaces et types complexes | UNSUPPORTED | UNSUPPORTED |

Le détail (nombre de cas, codes d'avertissement, cas refusés) est servi par `GET /api/v1/languages/compatibility`, champ
`verification`, et affiché dans « État du moteur ». « SUPPORTED » sur une seule construction ne vaut que pour l'unique cas
du catalogue.

## Défauts trouvés et corrigés pendant la Phase 4.1

Sept de ces quatorze lignes étaient des différences **silencieuses** : A7, A8, A9, A14, A15, le message d'une division
décimale par zéro et `+` sur un type inconnu. Les autres étaient déjà refusées ou annoncées, mais trop tard ou avec un
message trompeur ; les refus venant de `tsc` pouvaient en plus être masqués par le défaut A3.

| Défaut (audit) | Avant | Maintenant |
| --- | --- | --- |
| A7 entier littéral > 2^53 | valeur changée sans diagnostic | refus `LITERAL_PRECISION` |
| A8 `sqrt`, `floor`, `ceil` hors domaine | exception d'un côté, NaN de l'autre | avertissement `MATH_DOMAIN` |
| A9 bornes de boucle non entières vers Python | TypeError à l'exécution | avertissement `LOOP_BOUND_INTEGER` |
| A12 `liste + liste`, `liste * n`, `texte * n` | refus incompréhensible de `tsc` | refus `SEQUENCE_OPERATOR` |
| A12 arithmétique sur booléens | refus de `tsc` | refus `BOOLEAN_ARITHMETIC` |
| A12 égalité entre types primitifs différents | `tsc` seul | refus `MIXED_TYPE_EQUALITY` |
| A12 `min`/`max` d'une liste | `tsc` seul | refus `UNSUPPORTED_CONSTRUCT` |
| A13 noms réservés de la cible | refus de `tsc` ou de Python | refus `RESERVED_NAME` |
| A14 entiers Python illimités | chiffres perdus sans diagnostic | avertissement `INTEGER_PRECISION` sur `*` et `**` |
| A15 longueur de chaîne | unités différentes sans diagnostic | avertissement `STRING_LENGTH_UNITS` |
| Modulo de Python | signe différent pour les négatifs (avertissement) | reproduit exactement par `__pyMod` (même calcul que CPython) ; `liste[i] %= n` garde l'avertissement `MODULO_SIGN` |
| A22 `x = a as number;` | lu comme trois instructions, refus `UNDEFINED_SYMBOL` trompeur | `PARSE_ERROR` « Fin d'instruction attendue » ; une instruction finit par `;`, `}`, la fin du fichier ou un saut de ligne |
| Message d'une division décimale par zéro | non annoncé | avertissement `ZERO_DIVISION_MESSAGE` |
| `+` sur un type inconnu (TypeScript) | concaténation ou addition selon l'exécution | avertissement `TYPE_UNKNOWN_OPERATION` |

Aucune instruction n'est supprimée silencieusement : chaque refus porte un diagnostic, et le fichier refusé n'est pas
généré.

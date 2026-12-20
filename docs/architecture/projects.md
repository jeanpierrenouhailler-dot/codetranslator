# Migration de projets complets

## Étapes

1. **Import** (`importer.py`) : copie filtrée dans `data/workspaces/<id>/source`.
2. **Graphe** (`graph.py`) : résolution des imports, cycles, ordre des dépendances.
3. **Liaison** (`linker.py`) : chaque symbole importé est rattaché à sa définition. Un symbole introuvable bloque le fichier.
4. **Contrôles d'équivalence** (`engine/validation/semantics.py`) : une construction dont le comportement changerait est bloquée.
5. **Traduction** (`translator.py`) dans l'ordre des dépendances, puis validation de tout le projet cible.
6. **Export** (`exporter.py`) : nouveau répertoire et ZIP, avec `_codetranslator/` (rapport, manifeste, diagnostics, dépendances).

## État des fichiers

| État | Signification |
|---|---|
| `translated` | Traduit et accepté par la validation |
| `incomplete` | Traduit, mais dépend d'un module bloqué |
| `blocked` | Aucun fichier cible produit ; le diagnostic dit pourquoi |
| `invalid` | Code généré rejeté par la validation, non exporté |
| `copied`, `replaced` | Copié tel quel, ou configuration remplacée |
| `unsupported`, `excluded` | Langage hors périmètre, ou fichier écarté |

## Dépendances

Seuls les équivalents démontrés sont appliqués : `math.sqrt`, `math.floor`, `math.ceil`, `typing.List`, `typing.Any` et `__future__`. Les autres bloquent les fichiers concernés. Une piste peut être affichée ; elle n'est jamais appliquée.

## Lancer un projet exporté

Vers TypeScript (Node.js 22.18 ou plus récent), les lanceurs sont dans `launch/` et les tests se lancent avec :

```bash
node run_tests.ts
```

Vers Python :

```bash
python3 run.py
```

```bash
python3 run_tests.py
```

## Limites

- Classes, dictionnaires, décorateurs, fonctions asynchrones, compréhensions et TSX sont bloqués.
- La validation vers TypeScript couvre la syntaxe, les imports et les types ; vers Python, la syntaxe et les imports.
- L'équivalence fonctionnelle n'est jamais affirmée, même après une validation en sandbox sans différence.
- L'annulation prend effet entre deux fichiers, donc après l'analyse.

## Configuration

| Variable | Rôle | Défaut |
|---|---|---|
| `CODETRANSLATOR_WORKSPACE` | Dossier des copies et exports | `data/workspaces` |
| `CODETRANSLATOR_IMPORT_ROOTS` | Dossiers importables | Répertoire personnel |

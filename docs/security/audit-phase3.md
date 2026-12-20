# Audit de sécurité de la Phase 3

Audit du 20 décembre 2026. Il couvre `sandbox/`, `SECURITY.md`, les permissions Tauri, les accès aux fichiers et le lancement des processus. Il a été fait par relecture du code et par des tests automatisés, sans audit extérieur.

## Risques d'exécution arbitraire

| Risque | État |
|---|---|
| Aucune isolation avant la Phase 3 | **Corrigé** sous Linux x86-64, exécution refusée ailleurs |
| Une requête distante ou un site web déclenche une exécution | **Corrigé** : machine locale seulement, en-tête `Host` vérifié, confirmation exigée |
| Le moteur hérite des clés du serveur | **Réduit** : les variables au nom évocateur (`KEY`, `TOKEN`, `SECRET`…) sont retirées. Dans la sandbox, l'environnement est vide |
| Le serveur écoute sur `0.0.0.0` sans authentification | **Ouvert** : les autres routes restent accessibles depuis le réseau |
| Pendant la traduction, `tsc` analyse le code généré hors sandbox | **Ouvert** : il ne l'exécute pas, mais n'a qu'une limite de durée |
| `python3` et `node` sont trouvés par le `PATH` | **Accepté** : un `PATH` modifié suppose un compte déjà compromis |
| Le test de la Phase 1 exécute des traductions avec `exec` | **Accepté** : corpus écrit par le projet |
| Docker en root | **Refusé** comme backend |

Déjà corrects : commandes lancées sans shell, import Git sans hooks ni réseau, archives vérifiées. Tauri n'a que la permission `core:default`, sans accès au shell ni aux fichiers.

## Tests de la sandbox

`tests/test_phase3_sandbox.py` lance les attaques dans la vraie sandbox. Les attaques sans danger sont aussi lancées dehors, pour prouver qu'elles y réussissent.

| Menace | Vérification |
|---|---|
| Fichiers de la machine, secrets, variables | Invisibles |
| Écriture hors du répertoire de travail, liens | Rien n'apparaît sur la machine |
| Réseau | Un serveur local joignable dehors ne l'est pas dedans |
| Boucle infinie, temps CPU partagé entre enfants | Arrêt à la limite |
| Mémoire | Processus tué par le noyau |
| Multiplication de processus | Créations refusées à la limite |
| Disque et sorties | Plafonnés |
| Appels système, commandes, arguments malveillants | Refusés ou sans effet |
| Fichiers malformés | Erreur rapportée |
| Enfants détachés, annulation, arrêt brutal de l'application | Aucun processus restant |
| Limite affaiblie | Écart avec le noyau détecté, exécution refusée |

Ils ont été exécutés sur une seule machine : Debian 13, x86-64, noyau 6.12, Bubblewrap 0.12.0. Ailleurs, ces tests sont ignorés si la sandbox manque.

## Limites connues

- **Noyau partagé** : une faille du noyau permettrait de sortir. Aucun exploit de ce type n'a été essayé.
- **Canaux auxiliaires** : les mesures de temps ou de cache ne sont pas traitées.
- **Programme de mauvaise foi** : le code testé partage le processus qui enregistre ses résultats. Il peut fausser son propre rapport, pas sortir de la sandbox.
- **Couverture** : les entrées automatiques sont peu nombreuses. Les fonctions non exportées et les types complexes sont listés comme non vérifiés.

## À faire

1. Écouter sur `127.0.0.1` par défaut, ou ajouter une authentification.
2. Lancer aussi le `tsc` de la traduction dans la sandbox.
3. Ajouter un backend Podman sans privilège, puis macOS et Windows.
4. Exécuter les tests de sandbox en intégration continue, sur plusieurs distributions.
5. Faire relire la sandbox par un tiers.

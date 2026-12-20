# Sécurité et Sandbox

## Principe

`SandboxRunner` (`sandbox/runner.py`) ne dépend d'aucun fournisseur. `select_runner()` rend le backend Bubblewrap si son auto-test réussit, sinon `UnimplementedSandboxRunner`, qui refuse tout.

| Couche | Rôle |
|---|---|
| Bubblewrap | Espaces de noms utilisateur, montage, PID, IPC, réseau ; racine en lecture seule ; aucun privilège ; environnement vidé |
| seccomp (`sandbox/seccomp.py`) | Refuse les interfaces sensibles du noyau |
| cgroup v2, par une unité systemd utilisateur | Mémoire, processus, part de processeur |
| `sandbox/supervisor.py` | Copie de travail en mémoire de taille fixe, durée, temps CPU total, taille des sorties, arrêt et nettoyage |

Le superviseur relit les limites dans le noyau avant de lancer le programme. Si elles ne correspondent pas à la politique, il refuse.

Le programme voit `/work` (copie du projet), `/opt` (outils), `/tmp` et `/out` (résultats). Il ne voit ni le répertoire personnel, ni `/etc` de la machine, ni ses processus. Les fichiers qu'il écrit disparaissent avec lui ; seule leur empreinte est comparée.

## Politiques

Une politique par langage et par étape (`sandbox/policy.py`) : `python-check`, `python-run`, `typescript-check`, `typescript-run`. Les valeurs figurent dans « État du moteur ». Le réseau ne peut pas être autorisé, et aucune dépendance n'est installée.

## Plateformes

| Plateforme | Exécution |
|---|---|
| Linux x86-64 avec Bubblewrap, systemd utilisateur et cgroup v2 | Possible |
| Linux, autres architectures | Refusée |
| macOS, Windows | Refusée |

L'application web et l'application de bureau passent par le même moteur local, donc par la même sandbox. Choix des technologies : [ADR-004](../decisions/ADR-004-sandbox-bubblewrap.md).

## Vérification de types pendant la traduction

`languages/typescript/validator.py` lance `tsc --noEmit` dans la sandbox (politique `typescript-check`). Sans sandbox, il le
lance sur la machine avec le compilateur du dépôt, un environnement réduit et des limites, et le résultat porte
`isolation: "none"`. Avec `CODETRANSLATOR_REQUIRE_SANDBOX=1`, il ne le lance pas. Voir
[l'audit de sécurité de la Phase 4.1](../audit/phase-4.1-security.md).

## Validation

La source et la cible reçoivent les mêmes entrées : valeurs limites choisies d'après les types, plus les appels de l'utilisateur. Chaque exécution est faite deux fois ; un résultat variable n'est pas comparé.

Sont comparés : valeurs retournées, exceptions, sortie standard, arguments modifiés, code de sortie, fichiers écrits. Une normalisation n'est appliquée que si elle porte un nom et une justification (`engine/conformance/compare.py`) ; le résultat est alors « identique après normalisation », jamais « identique ».

## Projets importés

- L'import, l'analyse et la traduction n'exécutent jamais le code. Le moteur travaille sur une copie ; l'origine est seulement relue pour vérifier son empreinte à l'export.
- Les archives contenant un chemin absolu, un `..`, un lien symbolique ou un volume anormal sont refusées en entier.
- Les liens symboliques des dossiers sont ignorés. Les fichiers sensibles (`.env`, clés) sont signalés et jamais copiés.
- GitHub : adresse `https://github.com/…` uniquement, après confirmation explicite.
- Les dossiers locaux se limitent au répertoire personnel, ou à `CODETRANSLATOR_IMPORT_ROOTS`, et ne sont accessibles que depuis la machine locale. Le reste de l'API n'a pas d'authentification : ne l'exposez pas sur un réseau non maîtrisé.

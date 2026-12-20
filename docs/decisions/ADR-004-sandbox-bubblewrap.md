# ADR-004 : Sandbox Bubblewrap

- **Statut** : Acceptée (Phase 3)
- **Contexte** : La validation doit exécuter Python, Node.js et `tsc` sur du code non fiable, en local et sans service cloud.

| Option | Décision | Raison |
|---|---|---|
| Bubblewrap | **Implémentée** | Sans privilège, sans image à télécharger, utilise les outils déjà installés |
| Podman sans privilège | Détectée, non implémentée | Absente de la machine de développement : impossible à tester. Demande aussi une image, donc un téléchargement |
| Docker sans privilège | Détectée, non implémentée | Même raison |
| Docker en root | Refusée | Une évasion donnerait les droits administrateur |
| WASM | Écartée | N'exécute pas tels quels CPython, Node.js et `tsc` |

- **Décision** : Bubblewrap, complété par seccomp, cgroup v2 et un superviseur. Un conteneur sans privilège reste préférable quand un environnement natif complet sera nécessaire : l'interface `SandboxRunner` permet de l'ajouter.
- **Conséquences** : Linux x86-64 seulement. Le noyau est partagé avec la machine. Les versions de Python et de Node.js sont celles de la machine ; le rapport les indique.

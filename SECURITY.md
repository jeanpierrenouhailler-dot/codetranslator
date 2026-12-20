# Politique de sécurité — CodeTranslator

- **Aucune exécution dans l'application** : le code importé ne s'exécute que dans la sandbox, après confirmation, et seulement à la demande de la machine locale. Sans sandbox vérifiée, l'exécution est refusée.
- **Plateforme** : la sandbox n'existe que pour Linux x86-64 et n'a été testée que sur une machine Debian 13. Elle partage le noyau de la machine : une faille du noyau permettrait d'en sortir. Ne l'utilisez pas pour analyser un logiciel malveillant.
- **Dépendances** : aucune dépendance d'un projet importé n'est installée.
- **Confinement des chemins** : les chemins fournis par l'utilisateur sont résolus et vérifiés.
- **Requêtes SQL paramétrées**.
- **Confidentialité IA** : l'IA est désactivée par défaut. Un envoi distant exige une autorisation dans les paramètres et une confirmation du contenu exact. Les secrets sont masqués par motifs, ce qui n'est pas infaillible.
- **Code proposé par une IA** : il est non fiable. Il ne s'exécute que dans la sandbox et n'est jamais intégré sans votre accord. Relisez-le avant de l'utiliser ailleurs.
- **Réseau** : le serveur écoute sur toutes les interfaces et n'a pas d'authentification. Ne l'exposez pas sur un réseau non maîtrisé.

Détails : [sandbox](docs/architecture/security.md), [assistance IA](docs/architecture/ai.md), [audit de la Phase 3](docs/security/audit-phase3.md).

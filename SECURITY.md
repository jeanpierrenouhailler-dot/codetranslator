# Politique de sécurité — CodeTranslator

- **Aucune exécution dans l'application** : le code importé ne s'exécute que dans la sandbox, après confirmation, et seulement à la demande de la machine locale. Sans sandbox vérifiée, l'exécution est refusée.
- **Plateforme** : la sandbox n'existe que pour Linux x86-64 et n'a été testée que sur une machine Debian 13. Elle partage le noyau de la machine : une faille du noyau permettrait d'en sortir. Ne l'utilisez pas pour analyser un logiciel malveillant.
- **Dépendances** : aucune dépendance d'un projet importé n'est installée.
- **Confinement des chemins** : les chemins fournis par l'utilisateur sont résolus et vérifiés.
- **Requêtes SQL paramétrées**.
- **Confidentialité IA** : l'IA est désactivée par défaut. Un envoi distant exige une autorisation dans les paramètres et une confirmation du contenu exact. Les secrets sont masqués par motifs, ce qui n'est pas infaillible.
- **Code proposé par une IA** : il est non fiable. Il ne s'exécute que dans la sandbox et n'est jamais intégré sans votre accord. Relisez-le avant de l'utiliser ailleurs.
- **Réseau** : le serveur écoute sur `127.0.0.1` et refuse les noms d'hôte et les origines d'autres sites. Une autre adresse (`CODETRANSLATOR_HOST`) n'est possible qu'avec un jeton d'accès ; l'import de dossier et l'exécution restent alors réservés à la machine locale. Le contrôle d'origine n'est pas une authentification : les programmes de la machine restent de confiance.
- **Fichiers servis** : en développement, seuls l'interface et ses modules sont servis ; la base SQLite et les projets importés ne le sont jamais.
- **Vérification de types** : `tsc` tourne dans la sandbox quand elle existe. Sinon il tourne sur la machine, avec un environnement réduit et des limites, et le résultat le signale. `CODETRANSLATOR_REQUIRE_SANDBOX=1` l'interdit.
- **Ressources externes** : l'interface charge Monaco (jsdelivr) et des polices (Google Fonts) depuis Internet. Votre code ne leur est pas envoyé.

Détails : [sandbox](docs/architecture/security.md), [assistance IA](docs/architecture/ai.md), [audit de la Phase 3](docs/security/audit-phase3.md), [audit de sécurité de la Phase 4.1](docs/audit/phase-4.1-security.md).

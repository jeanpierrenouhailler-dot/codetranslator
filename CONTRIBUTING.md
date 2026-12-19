# Contribuer à CodeTranslator

1. Respecter strictement la séparation des couches (`engine/` indépendant du frontend et de l'IA).
2. Ne jamais déclarer un connecteur de langage comme `conformant` sans tests de conformité réussis.
3. Ne jamais simuler de traductions ou de résultats de validation dans l'API ou l'interface.
4. Ajouter des tests automatisés pour toute nouvelle fonctionnalité et exécuter `npm run lint`, `npm run build` et `npm run test:python`.
5. Documenter toute décision architecturale majeure dans `docs/decisions/`.

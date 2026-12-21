# Contribuer à CodeTranslator

1. Respecter strictement la séparation des couches (`engine/` indépendant du frontend et de l'IA).
2. Ne jamais déclarer un connecteur de langage comme `conformant` sans tests de conformité réussis. Toute modification du moteur, des connecteurs ou du catalogue demande de relancer `python3 -m engine.conformance.suite --write` (sandbox requise) : sinon la matrice affiche des résultats périmés et `tests/test_phase41_conformance.py` échoue. Ne jamais assouplir l'attendu d'un cas pour cacher une différence.
3. Ne jamais simuler de traductions ou de résultats de validation dans l'API ou l'interface.
4. Ajouter des tests automatisés pour toute nouvelle fonctionnalité et exécuter `npm run validate` avant chaque commit : il n'y a pas de CI distante. Seul le verdict `VALIDÉ` compte ; `INCOMPLET` signifie que des tests ont été ignorés. Installer les dépendances avec `npm ci`.
5. Documenter toute décision architecturale majeure dans `docs/decisions/`.

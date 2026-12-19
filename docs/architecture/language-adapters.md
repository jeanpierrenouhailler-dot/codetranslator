# Connecteurs de langages

Chaque langage implémente `LanguageAdapter` (`languages/base.py`) :
détection, analyse syntaxique, analyse sémantique, conversion vers IR, génération depuis IR, validation, dépendances externes et limitations.

Le registre `LanguageRegistry` interdit de marquer un connecteur comme `conformant` tant que `conformance_verified` n'est pas `True`.

En Phase 0, seul le connecteur expérimental `demo-exp` est enregistré afin de valider le contrat.

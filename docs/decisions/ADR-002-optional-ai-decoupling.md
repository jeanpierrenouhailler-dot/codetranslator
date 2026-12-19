# ADR-002 : Séparation stricte du moteur et de l'IA

- **Statut** : Acceptée
- **Décision** : `engine/` ne doit importer ni le frontend ni `ai/`. L'IA est strictement optionnelle, désactivée par défaut et encadrée par un consentement explicite pour tout appel distant.
- **Conséquences** : Reproductibilité déterministe, confidentialité par défaut et résilience sans accès réseau.

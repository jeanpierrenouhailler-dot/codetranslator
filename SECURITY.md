# Politique de sécurité — CodeTranslator

## Principes Phase 0

- **Aucune exécution directe** : le code importé n'est jamais exécuté dans le processus principal backend. `UnimplementedSandboxRunner` rejette toute exécution tant qu'une isolation OS/microVM/WASM n'est pas opérationnelle.
- **Confinement des chemins** : les chemins fournis par l'utilisateur sont résolus et vérifiés (`..`, chemins absolus et octets nuls rejetés).
- **Requêtes SQL paramétrées** : aucune interpolation de chaîne dans SQLite.
- **Confidentialité IA** : l'IA est désactivée par défaut et aucun transfert vers un fournisseur distant n'a lieu automatiquement.
- **Limitation importante** : aucune isolation sandbox réelle n'est encore active en Phase 0. Ne jamais exécuter de code non fiable avec cette version.

# Architecture IA

L'IA est un module strictement optionnel (`ai/providers/` et `ai/orchestration/`).

- Désactivée par défaut (`DisabledAIProvider`).
- Fournisseurs local (`LocalAIProvider`) et distant opt-in (`RemoteAIProvider`) fournis sous forme de contrats uniquement en Phase 0.
- Aucun code n'est envoyé automatiquement à un fournisseur distant.
- Aucun secret n'est intégré au dépôt.

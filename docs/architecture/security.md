# Sécurité et Sandbox

`ExecutionPolicy` impose par défaut :
- Accès réseau interdit (`allow_network = False`).
- Système de fichiers racine en lecture seule.
- Limites strictes de temps CPU, mémoire et taille stdout/stderr.
- Politique de dépendances `DENY_ALL` par défaut.

`UnimplementedSandboxRunner` refuse toute exécution tant qu'une isolation effective (conteneur, microVM ou WASM) n'est pas intégrée.

# Sécurité et Sandbox

`ExecutionPolicy` impose par défaut :
- Accès réseau interdit (`allow_network = False`).
- Système de fichiers racine en lecture seule.
- Limites strictes de temps CPU, mémoire et taille stdout/stderr.
- Politique de dépendances `DENY_ALL` par défaut.

`UnimplementedSandboxRunner` refuse toute exécution tant qu'une isolation effective (conteneur, microVM ou WASM) n'est pas intégrée.

## Projets importés

- Le code importé n'est jamais exécuté. Le moteur travaille sur une copie ; l'origine est seulement relue pour vérifier son empreinte à l'export.
- Les archives contenant un chemin absolu, un `..`, un lien symbolique ou un volume anormal sont refusées en entier.
- Les liens symboliques des dossiers sont ignorés. Les fichiers sensibles (`.env`, clés) sont signalés et jamais copiés.
- GitHub : adresse `https://github.com/…` uniquement, après confirmation explicite.
- Les dossiers locaux se limitent au répertoire personnel, ou à `CODETRANSLATOR_IMPORT_ROOTS`, et ne sont accessibles que depuis la machine locale. Le reste de l'API n'a pas d'authentification : ne l'exposez pas sur un réseau non maîtrisé.

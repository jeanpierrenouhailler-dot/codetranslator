# ADR-005 : Propositions d'IA vérifiées, au niveau des éléments

- **Statut** : Acceptée
- **Contexte** : le moteur bloque un module entier dès qu'une construction n'est pas prise en charge. Une IA peut aider, mais ses réponses ne sont pas fiables et le code importé peut contenir des instructions malveillantes.
- **Décision** :
  - L'IA ne traite que les fonctions et classes bloquées. Le moteur traduit le reste du module sans elle.
  - Le code accepté est un « complément », conservé à part de la traduction et inséré entre deux marques. `engine/` connaît les compléments, pas l'IA.
  - Accepter ou retirer une proposition relance la traduction déterministe. Le retour arrière ne dépend donc d'aucune copie de fichier.
  - Chaque proposition est intégrée dans une copie, compilée, puis exécutée dans la sandbox avant d'être montrée.
  - Les niveaux décrivent des contrôles réussis, jamais une probabilité.
  - Un modèle relayé par un service local compte comme distant.
- **Solutions écartées** : demander un arbre IR à l'IA (l'IR ne sait pas représenter les constructions bloquées) ; laisser l'IA corriger des fichiers entiers (trop de données transmises, origine du code impossible à suivre) ; utiliser le SDK d'un fournisseur (dépendance commerciale).
- **Conséquences** : le code de premier niveau et les cycles d'imports restent hors de portée. Une modification du fichier source impose une nouvelle demande.

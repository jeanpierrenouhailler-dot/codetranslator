# Assistance IA

L'assistance est facultative, désactivée par défaut et limitée aux projets. Elle ne remplace ni les analyseurs, ni l'IR, ni les générateurs : elle propose du code pour les éléments que le moteur bloque, et le moteur vérifie ce code. `engine/` n'importe jamais `ai/` ([ADR-002](../decisions/ADR-002-optional-ai-decoupling.md)) ; le choix d'intégration est expliqué dans l'[ADR-005](../decisions/ADR-005-verified-ai-proposals.md).

## Utilisation

1. Dans **Paramètres**, activez l'assistance, puis choisissez Ollama et un modèle marqué « local ».
2. Traduisez un projet, puis ouvrez l'onglet **Assistance IA**.
3. Demandez une traduction, une correction ou une explication. L'application montre le contenu exact de l'envoi ; rien ne part avant votre clic.
4. Lisez les contrôles, la comparaison et les incertitudes, puis acceptez, refusez ou demandez une correction.
5. « Retirer ce code » rétablit l'état précédent.

## Fournisseurs

| Fournisseur | État | Remarque |
|---|---|---|
| Ollama sur cet ordinateur | Utilisable | Essayé avec `qwen2.5:7b` et `qwen2.5:14b` |
| Modèles « cloud » d'Ollama | Traités comme distants | Le service local les relaie à `ollama.com` |
| Service compatible « chat completions » | Expérimental | Testé seulement avec un serveur simulé |
| Aucun | Par défaut | Aucun service n'est contacté, même local |

Ajouter un fournisseur revient à écrire une classe `AIProvider` (`ai/providers/base.py`) et à la déclarer dans `create_provider`. La clé d'un service se trouve dans la variable `CODETRANSLATOR_AI_API_KEY` ; elle n'est ni enregistrée, ni transmise au moteur ou à la sandbox. Un service distant peut être payant, selon ses propres tarifs : CodeTranslator n'affiche que les jetons déclarés.

### Essais réels du 20 décembre 2026

Une demande par fichier bloqué des démonstrations 04 et 05, plus un module contenant une classe et trois fonctions, sur un processeur de 16 cœurs sans carte graphique.

| Résultat sur 8 fichiers | `qwen2.5:7b` | `qwen2.5:14b` |
|---|---|---|
| Même comportement sur les cas exécutés | 3 | 3 |
| Compile, comportement non comparable | 1 | 1 |
| Rejeté ou incomplet | 4 | 4 |
| Durée d'une demande | 26 à 158 s | 43 à 166 s |

Ces chiffres décrivent un essai sur de petits exemples, pas la qualité attendue sur votre projet. Les deux modèles ont aussi donné des explications fausses et, avec une consigne précédente, du code qui compilait mais se comportait autrement ; la comparaison en sandbox l'a détecté.

## Étapes

| Étape | Module |
|---|---|
| Analyse, repérage des éléments bloqués, isolement | `ai/pipeline/targets.py` |
| Contexte minimal, secrets masqués, commentaires retirés | `ai/pipeline/context.py`, `ai/privacy.py` |
| Autorisation, confirmation, envoi, délai, annulation | `ai/orchestration`, `ai/providers` |
| Format de la réponse | `ai/contract.py`, `shared/schemas/ai-*.v1.0.0.schema.json` |
| Noms, dépendances, appels interdits | `ai/safety.py` |
| Intégration à part, syntaxe, compilation, tests, comparaison en sandbox | `ai/pipeline/verify.py` |
| Décision, retour arrière, historique | `ai/pipeline/__init__.py` |

Les éléments bloqués sont des fonctions, des classes et leurs imports externes. Du code de premier niveau, un cycle d'imports ou une erreur de syntaxe ne peuvent pas être confiés à l'IA. Les éléments n'ont souvent pas d'IR, puisque le moteur ne sait pas les représenter : c'est leur code source qui est transmis, avec les signatures de ce qu'ils utilisent.

## Niveaux de vérification

Aucun score de confiance n'est calculé. Le niveau est le dernier contrôle réellement réussi :

`non vérifiée` → `syntaxe valide` → `compile` → `tests réussis` → `même comportement sur les cas exécutés`

- Un contrôle non exécuté ne donne aucun niveau. Une fonction qui ne renvoie et n'affiche rien n'est pas considérée comme comparée.
- Format, noms, dépendances, syntaxe et compilation sont obligatoires : sans eux, l'acceptation est impossible.
- Si les tests ou la comparaison échouent, l'acceptation demande une seconde confirmation, conservée dans le rapport.
- Même au dernier niveau, l'équivalence n'est pas prouvée. Le code d'IA reste signalé dans les fichiers, l'interface, le manifeste et le rapport d'export.
- Une explication est toujours présentée comme non vérifiée.

## Données

- Seuls les éléments bloqués et les signatures qu'ils utilisent sont transmis, jamais un projet ou un fichier entier.
- Les commentaires sont retirés. Les valeurs qui ressemblent à des secrets sont remplacées par `CT_REDACTED_n`, puis remises localement. Cette détection repose sur des motifs : relisez l'aperçu avant un envoi distant.
- Un envoi distant exige l'autorisation dans les paramètres **et** une confirmation liée à l'empreinte du contenu affiché. Si le contenu ou la destination change, la confirmation ne vaut plus.
- Les requêtes ignorent les proxys de l'environnement et refusent les redirections.
- Le journal note chaque fournisseur appelé, sans code. L'historique des demandes peut être désactivé ou effacé.

## Instructions malveillantes

Le code importé est transmis comme une donnée JSON, à part des consignes. Cette séparation réduit le risque sans le supprimer : un modèle peut obéir à un texte piégé. La protection réelle vient de la suite : la réponse n'a aucun pouvoir, elle est limitée aux éléments demandés, les appels dangereux et les imports sont refusés, l'exécution reste dans la sandbox, et vous décidez.

Le filtre des appels dangereux est une liste ; un code volontairement obscur peut la contourner. Relisez le code accepté avant de l'exécuter hors de la sandbox.

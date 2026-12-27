/**
 * What each direction covers, in a sentence: the text of the former home page, kept for the
 * translation space and the discovery page. Figures are never written here: they come from the
 * conformance suite through the API.
 */

export const DIRECTION_SCOPE: Record<string, string> = {
  'python->typescript': "Fonctions, types primitifs, boucles, tableaux et exceptions simples ; types tirés des annotations, vérifiés par tsc --strict ou par Python.",
  'typescript->python': "Fonctions, types primitifs, boucles, tableaux et exceptions simples ; types tirés des annotations, vérifiés par tsc --strict ou par Python.",
  'python->javascript': "Mêmes constructions que vers TypeScript ; types en JSDoc, vérifiés par tsc --checkJs --strict.",
  'python->java': "Un module devient une classe de méthodes statiques (Java 21), compilée par javac ; types tirés des annotations Python.",
  'python->cpp': "Un module devient un en-tête C++20 dans son espace de noms, vérifié par g++ ; pyrt reproduit les règles de Python.",
  'python->rust': "Un module devient un module d’une bibliothèque Cargo, vérifié par rustc ; les exceptions deviennent des pyrt::Result propagés par ?, et pyrt reproduit les règles de Python.",
  'javascript->typescript': "Le code reste celui de JavaScript ; les types viennent de la JSDoc, des valeurs et des appels, vérifiés par tsc --strict.",
  'c->rust': "Un fichier C devient un module d’une bibliothèque Cargo, vérifié par rustc ; les conversions implicites du C deviennent explicites.",
  'cpp->rust': "Références, std::vector et structures à méthodes deviennent des emprunts, des Vec et des struct ; tout ce que Rust refuserait (alias, emprunts en conflit) est bloqué.",
  'ruby->python': "Méthodes, blocs, intervalles, case/when et rescue gardent la sémantique de Ruby (nil, division entière, affichage, messages d’erreur) grâce à des fonctions _rb_ copiées dans chaque module.",
  'perl->python': "Subs, tableaux, boucles, motifs (m//, s///, split), sprintf et eval/die gardent la sémantique de Perl (nombres-chaînes, undef, entiers 64 bits, affichage, messages) grâce à des fonctions _pl_ ; hachages, références et objets sont refusés.",
  'php->python': "Fonctions typées, tableaux ordonnés (copiés comme en PHP), chaînes d’octets, switch/match, exceptions et require_once gardent la sémantique de PHP 8.4 (conversions, entiers 64 bits, comparaisons souples, affichage, messages) grâce à des fonctions _php_ ; classes et références sont refusées.",
  'r->python': "Vecteurs, NA, listes nommées, fonctions et fermetures, apply, tryCatch, switch et source() gardent la sémantique de R 4.5 (recyclage, types, conversions, affichage de print et cat, messages) grâce à des fonctions _r_ ; matrices, data frames, facteurs, objets et environnements sont refusés.",
  'matlab->python': "Matrices, intervalles, cellules, structures, fonctions à plusieurs sorties, poignées, try/catch et switch gardent la sémantique de GNU Octave 9 (indices, croissance, affichage de x = et disp, messages d’erreur) grâce à des fonctions _m_ ; nombres complexes, entiers, classes, tableaux à plus de deux dimensions et graphiques sont refusés.",
  'java->kotlin': "Classes, constructeurs, exceptions, tableaux, List, switch et boucles deviennent du Kotlin de la même JVM, vérifié par kotlinc ; les conversions implicites de Java deviennent explicites, null, génériques, interfaces et lambdas sont refusés.",
  'java->python': "Le même sous-ensemble de Java devient des classes Python : int et long restent sur 32 et 64 bits, les chaînes en unités UTF-16, et l’affichage des nombres, String.format, les tableaux, les listes et les messages d’exception de Java 21 sont gardés par des fonctions _j_ ; les surcharges se distinguent par leur nombre de paramètres, une récursion profonde est signalée.",
  'csharp->java': "Espaces de noms, classes, propriétés, exceptions, tableaux, List, StringBuilder, switch et chaînes interpolées deviennent des paquets Java 21 ; l’affichage des nombres, les formats, les divisions et les messages d’exception de .NET 10 sont gardés par la classe DotNet ; héritage, struct, record, null, génériques, LINQ, lambdas et async sont refusés.",
  'csharp->python': "Le même sous-ensemble de C# devient des classes Python qui gardent les noms C# : int et long restent sur 32 et 64 bits, les chaînes en unités UTF-16, et l’affichage des nombres, les formats, l’analyse des nombres, les arrondis et les messages d’exception de .NET 10 sont gardés par des fonctions _n_ ; une exception non gérée arrête le programme avec le code 134, comme .NET.",
};

/** The other parts of the platform and their real state. */
export const PLATFORM_SCOPE: Array<{ name: string; state: string; note: string }> = [
  { name: "API /api/v1 & SQLite", state: "Opérationnel", note: "Passerelle unique vers le moteur Python (engine.cli)." },
  { name: "Schéma IR v0.3.0", state: "Opérationnel", note: "Évolution rétrocompatible avec migration automatique depuis v0.1.0 et v0.2.0." },
  { name: "Assistance IA", state: "Expérimentale, facultative", note: "Projets seulement, avec Ollama. Désactivée par défaut ; aucun code proposé n’est intégré sans votre accord." },
  { name: "Projets multi-fichiers", state: "Sous-ensemble actif", note: "Import, graphe, traduction, comparaison et export. Les classes et les dictionnaires restent bloqués." },
  { name: "Validation en sandbox", state: "Linux x86-64", note: "Exécution isolée par Bubblewrap et comparaison des comportements. Refusée sur les autres plateformes." },
];

export const scopeOfDirection = (source: string, target: string): string | null => DIRECTION_SCOPE[`${source}->${target}`] ?? null;

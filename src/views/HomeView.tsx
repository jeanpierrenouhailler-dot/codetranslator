import { ArrowRight, Code2, Cpu, Database, Shield } from 'lucide-react';
import type { NavSection } from '../types/api';

interface HomeViewProps {
  onNavigate: (section: NavSection) => void;
}

const PRINCIPLES = [
  {
    icon: Database,
    title: 'Local-first & SQLite',
    description:
      'Les projets, paramètres et historiques sont stockés localement dans SQLite sans cloud obligatoire ni transfert automatique.',
  },
  {
    icon: Code2,
    title: 'IR versionnée typée',
    description:
      'Représentation intermédiaire v0.3.0 structurée couvrant 17 types de nœuds, identifiants stables, provenance et validation.',
  },
  {
    icon: Cpu,
    title: 'IA hybride facultative',
    description:
      'Le moteur traduit sans IA. Un modèle local peut proposer du code pour ce que le moteur bloque ; chaque proposition est contrôlée, puis vous décidez.',
  },
  {
    icon: Shield,
    title: 'Sécurité par défaut',
    description:
      'Aucun code importé n’est exécuté directement dans le processus backend. Les chemins de fichiers sont strictement confinés.',
  },
];

/** The directions of the engine, grouped by target (languages/registry.py, TRANSLATION_PAIRS). */
const DIRECTIONS: { target: string; sources: string[] }[] = [
  { target: 'Python', sources: ['TypeScript', 'Ruby', 'Perl', 'PHP', 'R', 'MATLAB', 'Java', 'C#'] },
  { target: 'Rust', sources: ['Python', 'C', 'C++'] },
  { target: 'TypeScript', sources: ['Python', 'JavaScript'] },
  { target: 'Java', sources: ['Python', 'C#'] },
  { target: 'JavaScript', sources: ['Python'] },
  { target: 'C++', sources: ['Python'] },
  { target: 'Kotlin', sources: ['Java'] },
];

const DIRECTION_COUNT = DIRECTIONS.reduce((total, group) => total + group.sources.length, 0);

export function HomeView({ onNavigate }: HomeViewProps) {
  return (
    <div className="mx-auto max-w-5xl space-y-10">
      <section className="space-y-5 pt-2">
        <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
          Phase 5 · {DIRECTION_COUNT} sens de traduction, tous expérimentaux · Licence MIT
        </p>
        <h1 className="max-w-3xl text-3xl font-semibold tracking-tight text-slate-900 dark:text-slate-100 sm:text-4xl [text-wrap:balance]">
          Traduire du code d’un langage à l’autre, en local et sans IA.
        </h1>
        <p className="max-w-2xl text-base leading-relaxed text-slate-600 dark:text-slate-400">
          Un moteur déterministe analyse la source, la représente dans une IR versionnée (v0.3.0), écrit le code cible et
          le fait vérifier par le compilateur de la cible. Chaque sens couvre un sous-ensemble de ses langages : ce que le
          moteur ne sait pas traduire fidèlement est bloqué et expliqué, jamais deviné.
        </p>
        <div className="flex flex-wrap items-center gap-3 pt-2">
          <button
            type="button"
            onClick={() => onNavigate('translate')}
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 transition-colors whitespace-nowrap shrink-0"
          >
            Ouvrir l’espace de traduction
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => onNavigate('engine')}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-4 py-2.5 text-sm font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0"
          >
            Consulter l’état du moteur
          </button>
        </div>
      </section>

      <section aria-labelledby="directions-title" className="space-y-4 border-t border-slate-200 dark:border-slate-800 pt-8">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="directions-title" className="text-base font-semibold text-slate-900 dark:text-slate-100">
            Sens de traduction, par langage cible
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">Python ↔ TypeScript dans les deux sens</p>
        </div>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {DIRECTIONS.map((group, index) => (
            <li
              key={group.target}
              className={`${index === 0 ? 'sm:col-span-2 ' : ''}rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3`}
            >
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Vers {group.target}</h3>
              <ul className="flex flex-wrap gap-1.5" aria-label={`Langages traduits vers ${group.target}`}>
                {group.sources.map((source) => (
                  <li
                    key={source}
                    className="rounded-md bg-slate-100 dark:bg-slate-800 px-2 py-0.5 text-xs font-medium text-slate-700 dark:text-slate-300"
                  >
                    {source}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      </section>

      <section
        aria-label="Principes architecturaux"
        className="grid gap-4 sm:grid-cols-2 border-t border-slate-200 dark:border-slate-800 pt-8"
      >
        {PRINCIPLES.map((item) => {
          const Icon = item.icon;
          return (
            <article
              key={item.title}
              className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-2"
            >
              <div className="flex items-center gap-2.5 text-slate-900 dark:text-slate-100">
                <Icon className="h-4 w-4 text-blue-600 dark:text-blue-400 shrink-0" aria-hidden="true" />
                <h2 className="text-sm font-semibold">{item.title}</h2>
              </div>
              <p className="text-sm leading-relaxed text-slate-600 dark:text-slate-400">
                {item.description}
              </p>
            </article>
          );
        })}
      </section>

      <section className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6">
        <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
          Périmètre réel de la Phase 5
        </h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-500 dark:text-slate-400">
                <th className="py-2.5 pr-4">Composant</th>
                <th className="py-2.5 pr-4">État réel</th>
                <th className="py-2.5">Note</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80 text-slate-700 dark:text-slate-300">
              <tr>
                <td className="py-2.5 pr-4 font-medium">Python ↔ TypeScript</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  34 scénarios de référence validés (fonctions, primitifs, boucles, tableaux, exceptions simples).
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Python → JavaScript</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Mêmes constructions que vers TypeScript ; types en JSDoc, vérifiés par tsc --checkJs --strict.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Python → Java</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Un module devient une classe de méthodes statiques (Java 21), compilée par javac ; types tirés des annotations Python.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Python → C++</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Un module devient un en-tête C++20 dans son espace de noms, vérifié par g++ ; pyrt reproduit les règles de Python.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Python → Rust</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Un module devient un module d’une bibliothèque Cargo, vérifié par rustc ; les exceptions deviennent des pyrt::Result propagés par ?, et pyrt reproduit les règles de Python.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">JavaScript → TypeScript</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Le code reste celui de JavaScript ; les types viennent de la JSDoc, des valeurs et des appels, vérifiés par tsc --strict.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">C → Rust</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Un fichier C devient un module d’une bibliothèque Cargo, vérifié par rustc ; les conversions implicites du C deviennent explicites.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">C++ → Rust</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Références, std::vector et structures à méthodes deviennent des emprunts, des Vec et des struct ; tout ce que Rust refuserait (alias, emprunts en conflit) est bloqué.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Ruby → Python</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Méthodes, blocs, intervalles, case/when et rescue gardent la sémantique de Ruby (nil, division entière, affichage, messages d’erreur) grâce à des fonctions _rb_ copiées dans chaque module.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Perl → Python</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Subs, tableaux, boucles, motifs (m//, s///, split), sprintf et eval/die gardent la sémantique de Perl (nombres-chaînes, undef, entiers 64 bits, affichage, messages) grâce à des fonctions _pl_ ; hachages, références et objets sont refusés.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">PHP → Python</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Fonctions typées, tableaux ordonnés (copiés comme en PHP), chaînes d’octets, switch/match, exceptions et require_once gardent la sémantique de PHP 8.4 (conversions, entiers 64 bits, comparaisons souples, affichage, messages) grâce à des fonctions _php_ ; classes et références sont refusées.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">R → Python</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Vecteurs, NA, listes nommées, fonctions et fermetures, apply, tryCatch, switch et source() gardent la sémantique de R 4.5 (recyclage, types, conversions, affichage de print et cat, messages) grâce à des fonctions _r_ ; matrices, data frames, facteurs, objets et environnements sont refusés.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">MATLAB → Python</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Matrices, intervalles, cellules, structures, fonctions à plusieurs sorties, poignées, try/catch et switch gardent la sémantique de GNU Octave 9 (indices, croissance, affichage de x = et disp, messages d’erreur) grâce à des fonctions _m_ ; nombres complexes, entiers, classes, tableaux à plus de deux dimensions et graphiques sont refusés.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Java → Kotlin</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Classes, constructeurs, exceptions, tableaux, List, switch et boucles deviennent du Kotlin de la même JVM, vérifié par kotlinc ; les conversions implicites de Java deviennent explicites, null, génériques, interfaces et lambdas sont refusés.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Java → Python</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Le même sous-ensemble de Java devient des classes Python : int et long restent sur 32 et 64 bits, les chaînes en unités UTF-16, et l’affichage des nombres, String.format, les tableaux, les listes et les messages d’exception de Java 21 sont gardés par des fonctions _j_ ; les surcharges se distinguent par leur nombre de paramètres, une récursion profonde est signalée.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">C# → Java</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Espaces de noms, classes, propriétés, exceptions, tableaux, List, StringBuilder, switch et chaînes interpolées deviennent des paquets Java 21 ; l’affichage des nombres, les formats, les divisions et les messages d’exception de .NET 10 sont gardés par la classe DotNet ; héritage, struct, record, null, génériques, LINQ, lambdas et async sont refusés.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">C# → Python</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Le même sous-ensemble de C# devient des classes Python qui gardent les noms C# : int et long restent sur 32 et 64 bits, les chaînes en unités UTF-16, et l’affichage des nombres, les formats, l’analyse des nombres, les arrondis et les messages d’exception de .NET 10 sont gardés par des fonctions _n_ ; une exception non gérée arrête le programme avec le code 134, comme .NET.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">API /api/v1 & SQLite</td>
                <td className="py-2.5 pr-4 text-emerald-700 dark:text-emerald-400">Opérationnel</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Passerelle unique vers le moteur Python (<code className="font-mono text-xs">engine.cli</code>).
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Schéma IR v0.3.0</td>
                <td className="py-2.5 pr-4 text-emerald-700 dark:text-emerald-400">Opérationnel</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Évolution rétrocompatible avec migration automatique depuis v0.1.0 et v0.2.0.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Assistance IA</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Expérimentale, facultative</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Projets seulement, avec Ollama. Désactivée par défaut ; aucun code proposé n’est intégré sans votre accord.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Projets multi-fichiers</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Sous-ensemble actif</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Import, graphe, traduction, comparaison et export. Les classes et les dictionnaires restent bloqués.
                </td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-medium">Validation en sandbox</td>
                <td className="py-2.5 pr-4 text-amber-700 dark:text-amber-400">Linux x86-64</td>
                <td className="py-2.5 text-slate-500 dark:text-slate-400">
                  Exécution isolée par Bubblewrap et comparaison des comportements. Refusée sur les autres plateformes.
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

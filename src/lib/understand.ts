/**
 * "Comprendre cette partie": deterministic explanations, each sentence tagged with where it comes from.
 *  - engine: a value or message produced by the engine, shown as it is;
 *  - verified: read from the source and target texts the engine linked (an equality, a rewriting);
 *  - pedagogy: a general explanation written in this file, true of any code of this kind, not specific to this one;
 *  - documentation: the scope written in the project documentation (src/lib/scope.ts);
 *  - ai: a proposal of the optional AI. Never produced here: only its availability is described.
 */
import type { CompatibilityEntry, DiagnosticItem, HealthResponse, LanguageAdapterInfo, ValidationReportInfo } from '../types/api';
import type { MappingEntry } from '../types/mapping';
import { pairTotals } from './compat.ts';
import { explainDiagnostics, SEVERITY_LABEL } from './explain.ts';
import { describe, TYPE_LABEL, type IrLevel, type IrNode } from './irTree.ts';
import { languageName } from './languages.ts';
import { entryTitle, sourceLabel, sourceText, STATE_HELP, STATE_LABEL, targetLabel, targetText } from './mapping.ts';
import { scopeOfDirection } from './scope.ts';

export type Provenance = 'engine' | 'verified' | 'pedagogy' | 'documentation' | 'ai';
export type Category = 'code' | 'transformation' | 'diagnostic' | 'blocking' | 'limitation' | 'difference';
export type Certainty = 'established' | 'partial' | 'general' | 'none';

export interface Sentence {
  text: string;
  provenance: Provenance;
  /** Code shown under the sentence (never interpreted). */
  code?: { before?: string; after?: string };
}

export interface Section {
  heading: string;
  items: Sentence[];
}

export interface Understanding {
  category: Category;
  title: string;
  certainty: Certainty;
  sections: Section[];
  /** Said when no reliable explanation can be given. */
  limit?: string;
}

export const PROVENANCE_LABEL: Record<Provenance, string> = {
  engine: 'Donnée du moteur',
  verified: 'Lu dans le code produit',
  pedagogy: 'Explication pédagogique',
  documentation: 'Documentation du projet',
  ai: 'Proposition de l’IA',
};

export const PROVENANCE_HELP: Record<Provenance, string> = {
  engine: 'Valeur ou message produit par le moteur, affiché tel quel.',
  verified: 'Comparaison des textes source et cible que le moteur a reliés : rien n’est déduit d’autre.',
  pedagogy: 'Explication générale, vraie pour tout code de ce genre, écrite à l’avance : elle ne dit rien de propre à ce code.',
  documentation: 'Portée du sens telle que la documentation du projet la décrit.',
  ai: 'Proposition générée par une IA, facultative : jamais une vérité certifiée.',
};

export const CERTAINTY_LABEL: Record<Certainty, string> = {
  established: 'Établi par le moteur',
  partial: 'Partiellement établi',
  general: 'Explication générale',
  none: 'Pas d’explication fiable',
};

export const CATEGORY_LABEL: Record<Category, string> = {
  code: 'Code',
  transformation: 'Transformation',
  diagnostic: 'Diagnostic',
  blocking: 'Blocage',
  limitation: 'Limitation',
  difference: 'Différence entre langages',
};

const KIND_MEANING: Record<string, string> = {
  function: 'Une fonction regroupe des instructions sous un nom ; elle reçoit des valeurs (paramètres) et peut renvoyer un résultat.',
  method: 'Une méthode est une fonction attachée à une classe ; elle agit sur les objets de cette classe.',
  class: 'Une classe décrit un genre d’objets : leurs données (champs) et ce qu’ils savent faire (méthodes).',
  variable: 'Une variable donne un nom à une valeur qui peut changer.',
  constant: 'Une constante donne un nom à une valeur qui ne change pas.',
  import: 'Un import rend disponible du code écrit ailleurs (un autre fichier, une bibliothèque).',
  assignment: 'Une affectation range une valeur dans un nom ou un emplacement.',
  return: 'Un retour termine la fonction et donne son résultat.',
  condition: 'Une condition choisit les instructions à exécuter selon qu’un test est vrai ou faux.',
  loop: 'Une boucle répète un bloc d’instructions tant qu’il le faut.',
  exception: 'Une exception signale une erreur ; on peut la lever ou la rattraper pour continuer.',
  declaration: 'Une déclaration introduit un nom (et souvent sa première valeur).',
  expression: 'Une instruction-expression calcule quelque chose pour son effet, par exemple un appel qui affiche un texte.',
  break: '« break » sort immédiatement de la boucle.',
  continue: '« continue » passe directement au tour suivant de la boucle.',
  comment: 'Un commentaire est une note pour les lecteurs ; il ne change pas ce que fait le programme.',
  raw: 'Ce texte est conservé tel quel par le moteur.',
};

function meaningOf(e: MappingEntry): string | null {
  if (e.node_type === 'statement') return KIND_MEANING[e.kind ?? ''] ?? null;
  return KIND_MEANING[e.node_type] ?? null;
}

function wordIn(text: string, word: string): boolean {
  return new RegExp(`(^|[^A-Za-z0-9_$])${word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}($|[^A-Za-z0-9_$])`).test(text);
}

const squash = (text: string) => text.replace(/\s+/g, ' ').trim();

export interface TransformationInput {
  entry: MappingEntry | null;
  fragments: MappingEntry[];
  sourceCode: string;
  targetCode: string;
  sourceLanguage: string;
  targetLanguage: string;
  diagnostics: DiagnosticItem[];
  validation?: ValidationReportInfo | null;
}

/** What happened to one element of the source, from the correspondences and the diagnostics only. */
export function understandTransformation(input: TransformationInput): Understanding {
  const { entry, sourceLanguage, targetLanguage } = input;
  const target = languageName(targetLanguage);
  if (!entry) {
    return {
      category: 'transformation',
      title: 'Partie sans correspondance connue',
      certainty: 'none',
      sections: [{ heading: 'Ce qui est établi', items: [{ text: STATE_HELP.none, provenance: 'engine' }] }],
      limit: 'Correspondance précise non disponible : aucune explication propre à cette partie ne peut être donnée.',
    };
  }
  const sections: Section[] = [];
  const meaning = meaningOf(entry);
  if (meaning) sections.push({ heading: 'Ce que fait ce code', items: [{ text: meaning, provenance: 'pedagogy' }] });

  const established: Sentence[] = [{ text: `${STATE_LABEL[entry.state]}. ${STATE_HELP[entry.state]}`, provenance: 'engine' }];
  if (entry.targets.length) {
    established.push({
      text: `Source ${sourceLabel(entry)} → ${target} ${targetLabel(entry)}.`,
      provenance: 'engine',
      code: { before: sourceText(input.sourceCode, entry), after: entry.targets.map((t) => targetText(input.targetCode, t)).join('\n…\n') },
    });
  }
  sections.push({ heading: 'Ce que le moteur a fait', items: established });

  const kept: Sentence[] = [];
  const changed: Sentence[] = [];
  const written = entry.targets.map((t) => targetText(input.targetCode, t)).join('\n');
  if (entry.name && entry.state !== 'partial') {
    (wordIn(written, entry.name) ? kept : changed).push({
      text: wordIn(written, entry.name)
        ? `Le nom « ${entry.name} » est gardé dans le code ${target}.`
        : `Le nom « ${entry.name} » n’apparaît pas tel quel dans la partie ${target} correspondante.`,
      provenance: 'verified',
    });
  }
  const seen = new Set<string>();
  for (const fragment of input.fragments) {
    const before = squash(sourceText(input.sourceCode, fragment));
    const after = squash(fragment.targets.map((t) => targetText(input.targetCode, t)).join(' '));
    if (!before || !after || before.length < 3 || seen.has(before)) continue;
    seen.add(before);
    if (before === after) {
      if (kept.length < 5) kept.push({ text: `« ${before} » est écrit à l’identique.`, provenance: 'verified' });
    } else if (changed.length < 6) {
      changed.push({ text: `${fragment.node_type === 'parameter' ? 'Le paramètre' : 'L’expression'} devient :`, provenance: 'verified', code: { before, after } });
    }
  }
  if (changed.length) sections.push({ heading: 'Ce qui a changé', items: changed });
  if (kept.length) sections.push({ heading: 'Ce qui est conservé', items: kept });

  sections.push({
    heading: 'Pourquoi',
    items: [
      {
        text: `${languageName(sourceLanguage)} et ${target} n’écrivent pas cette construction de la même façon. Le moteur lit le source vers l’IR (une description neutre du programme), puis écrit chaque élément avec les règles de ${target}.`,
        provenance: 'pedagogy',
      },
    ],
  });

  const local = input.diagnostics.filter(
    (d) => d.location && entry.source && d.location.start.line >= entry.source.start.line && d.location.start.line <= entry.source.end.line
  );
  const limits: Sentence[] = local.map((d) => ({
    text: `${SEVERITY_LABEL[d.severity]} ${d.code} : ${d.message}${d.hint ? ` Piste : ${d.hint}` : ''}`,
    provenance: 'engine',
  }));
  if (!local.length) {
    limits.push({
      text: 'Le moteur ne signale rien pour cette partie. Ce n’est pas une preuve que le comportement est identique : seule la comparaison en sandbox l’observe, et seulement sur les entrées essayées.',
      provenance: 'pedagogy',
    });
  }
  if (input.validation?.syntax_valid === true) {
    limits.push({
      text: `Le code ${target} complet est accepté par l’outil de la cible (${input.validation.metadata?.validator ?? input.validation.language_id}) : c’est une vérification de syntaxe et de types, pas du comportement.`,
      provenance: 'engine',
    });
  } else if (input.validation?.syntax_valid === false) {
    limits.push({ text: `L’outil de la cible refuse le code ${target} complet : ${input.validation.message}`, provenance: 'engine' });
  }
  sections.push({ heading: 'Limites et conséquences', items: limits });

  return {
    category: 'transformation',
    title: entryTitle(entry),
    certainty: entry.state === 'exact' || entry.state === 'multiple' ? 'established' : entry.state === 'partial' ? 'partial' : 'none',
    sections,
    limit: entry.state === 'unavailable' ? 'Le texte écrit pour cet élément n’a pas été retrouvé : rien n’est affirmé sur sa forme dans la cible.' : undefined,
  };
}

/** One diagnostic: the engine's words first, then what this kind of diagnostic means. */
export function understandDiagnostic(d: DiagnosticItem, sourceLanguage: string, targetLanguage?: string): Understanding {
  const group = explainDiagnostics([d])[0];
  const blocking = d.severity === 'error' || d.severity === 'fatal';
  const engine: Sentence[] = [
    { text: `${SEVERITY_LABEL[d.severity]} ${d.code}${d.location ? ` (ligne ${d.location.start.line}, colonne ${d.location.start.column})` : ''} : ${d.message}`, provenance: 'engine' },
  ];
  const sections: Section[] = [
    { heading: 'Ce que dit le moteur', items: engine },
    { heading: 'Ce que cela veut dire', items: [{ text: group.meaning, provenance: 'pedagogy' }] },
  ];
  if (d.hint) {
    sections.push({ heading: 'Alternative documentée', items: [{ text: d.hint, provenance: 'engine' }] });
  } else if (blocking) {
    sections.push({ heading: 'Alternative', items: [{ text: 'Le moteur ne documente pas d’alternative pour ce cas : aucune n’est proposée ici.', provenance: 'engine' }] });
  }
  if (blocking) {
    sections.push({
      heading: 'Pourquoi un refus',
      items: [
        {
          text: `Le moteur ne produit pas de code ${targetLanguage ? languageName(targetLanguage) : 'cible'} approximatif : sans équivalence établie, il bloque et l’explique. Le code ${languageName(sourceLanguage)} n’est pas en cause en lui-même.`,
          provenance: 'pedagogy',
        },
      ],
    });
  }
  return { category: blocking ? 'blocking' : 'diagnostic', title: group.title, certainty: 'established', sections };
}

/** Limits declared by a connector (`/languages`). */
export function understandLimitation(language: LanguageAdapterInfo): Understanding {
  const items: Sentence[] = language.limitations.map((text) => ({ text, provenance: 'engine' }));
  return {
    category: 'limitation',
    title: `Limites du connecteur ${language.display_name}`,
    certainty: items.length ? 'established' : 'none',
    sections: [
      { heading: 'Déclarées par le connecteur', items: items.length ? items : [{ text: 'Aucune limite déclarée.', provenance: 'engine' }] },
      { heading: 'Statut', items: [{ text: `Statut : ${language.status}. Aucun langage n’est déclaré conforme dans son ensemble.`, provenance: 'engine' }] },
    ],
  };
}

/** A direction: its documented scope and the constructs where the conformance suite found differences. */
export function understandDirection(entry: CompatibilityEntry): Understanding {
  const sections: Section[] = [];
  const scope = scopeOfDirection(entry.source, entry.target);
  if (scope) sections.push({ heading: 'Portée du sens', items: [{ text: scope, provenance: 'documentation' }] });
  const v = entry.verification;
  const totals = pairTotals(entry);
  if (v?.constructs?.length && totals) {
    sections.push({
      heading: 'Ce que mesure la suite de conformité',
      items: [
        {
          text: `${totals.cases} cas : ${totals.same} au comportement identique, ${totals.warned} traduits avec un avertissement, ${totals.blocked} refusés${v.cases ? ` ; ${v.cases.passed}/${v.cases.total} conformes à l’attendu` : ''}.`,
          provenance: 'engine',
        },
        ...(v.results_current === false ? [{ text: 'Résultats périmés : le code du moteur a changé depuis.', provenance: 'engine' as const }] : []),
      ],
    });
    const differing = v.constructs.filter((c) => c.warned.length > 0);
    if (differing.length) {
      sections.push({
        heading: 'Différences entre les langages',
        items: differing.map((c) => ({
          text: `${c.label} : avertissements ${[...new Set(c.warned)].join(', ')}.`,
          provenance: 'engine',
        })),
      });
    }
    sections.push({
      heading: 'Lire ces chiffres',
      items: [
        {
          text: 'Un cas « identique » a donné les mêmes sorties sur les entrées de la suite ; un cas « averti » est traduit, mais le moteur signale une différence possible ; un cas « refusé » n’est pas traduit. Rien de cela ne vaut pour un code qui sort du catalogue.',
          provenance: 'pedagogy',
        },
      ],
    });
  }
  return {
    category: 'difference',
    title: `${languageName(entry.source)} → ${languageName(entry.target)}`,
    certainty: sections.length ? 'established' : 'none',
    sections,
    limit: sections.length ? undefined : 'Aucune donnée vérifiée pour ce sens.',
  };
}

/** One IR node: what it is, where it comes from. */
export function understandIrNode(node: IrNode, level: IrLevel, entry: MappingEntry | null, irVersion: string | null): Understanding {
  const sections: Section[] = [
    { heading: 'Ce que c’est', items: [{ text: describe(node, 'simple'), provenance: 'engine' }] },
  ];
  const meaning = node.type === 'statement' ? KIND_MEANING[String(node.raw.kind ?? '')] : KIND_MEANING[node.type];
  if (meaning) sections.push({ heading: 'En général', items: [{ text: meaning, provenance: 'pedagogy' }] });
  const trace: Sentence[] = [
    { text: `Type de nœud : ${TYPE_LABEL[node.type]}${node.role ? ` (champ « ${node.role} »)` : ''}.`, provenance: 'engine' },
    { text: node.location ? `Position dans le source : ligne ${node.location.start.line}, colonne ${node.location.start.column}.` : 'Position dans le source : non connue.', provenance: 'engine' },
  ];
  if (irVersion) trace.push({ text: `Version de l’IR : ${irVersion}.`, provenance: 'engine' });
  if (node.id && level !== 'simple') trace.push({ text: `Identifiant : ${node.id}.`, provenance: 'engine' });
  trace.push({ text: entry ? `${STATE_LABEL[entry.state]} dans le code cible.` : 'Pas de correspondance connue dans le code cible.', provenance: 'engine' });
  sections.push({ heading: 'Traçabilité', items: trace });
  return { category: 'code', title: `${TYPE_LABEL[node.type]} de l’IR`, certainty: 'established', sections };
}

/** What the optional AI can or cannot add here: it never runs from this panel. */
export function aiAvailability(health: HealthResponse | null): Sentence {
  if (!health) return { text: 'État de l’assistance IA inconnu : aucune proposition n’est affichée.', provenance: 'ai' };
  if (!health.ai_enabled) {
    return {
      text: 'Aucune proposition d’IA : l’assistance est désactivée (Paramètres). Les explications ci-dessus n’en ont pas besoin.',
      provenance: 'ai',
    };
  }
  return {
    text: `Aucune proposition d’IA pour un fichier isolé. L’assistance (${health.ai_provider}) n’existe que dans un projet, onglet « Assistance » : elle montre d’abord les données envoyées et attend votre accord ; ses propositions restent à vérifier.`,
    provenance: 'ai',
  };
}

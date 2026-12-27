/**
 * Plain-language reading of a translation: the steps the engine went through and what its
 * diagnostics mean. Only the engine's own answer is used: no AI, no guess, no percentage.
 */
import type { DiagnosticItem, TranslationOutcome } from '../types/api';

export type StepState = 'done' | 'failed' | 'warning' | 'skipped' | 'pending';

export interface PipelineStep {
  id: 'analysis' | 'ir' | 'generation' | 'validation' | 'result';
  label: string;
  state: StepState;
  detail: string;
}

const isError = (d: DiagnosticItem) => d.severity === 'error' || d.severity === 'fatal';
const isSyntax = (d: DiagnosticItem) => /PARSE|SYNTAX/.test(d.code);

/** The five steps, as far as the engine's answer shows them. Null before any answer. */
export function pipelineSteps(outcome: TranslationOutcome | null, mode: 'translate' | 'analyze' = 'translate'): PipelineStep[] {
  const steps: PipelineStep[] = [
    { id: 'analysis', label: 'Analyse', state: 'pending', detail: 'Lecture du code source.' },
    { id: 'ir', label: 'IR', state: 'pending', detail: 'Représentation intermédiaire.' },
    { id: 'generation', label: 'Génération', state: 'pending', detail: 'Écriture du code cible.' },
    { id: 'validation', label: 'Validation', state: 'pending', detail: 'Vérification par l’outil de la cible.' },
    { id: 'result', label: 'Résultat', state: 'pending', detail: 'En attente.' },
  ];
  if (!outcome) return steps;
  const [analysis, ir, generation, validation, result] = steps;
  const unavailable = outcome.status === 'unavailable' || outcome.status === 'not_implemented';
  const syntaxErrors = outcome.diagnostics.filter((d) => isError(d) && isSyntax(d));
  const refused = outcome.diagnostics.filter((d) => isError(d) && !isSyntax(d));

  if (unavailable) {
    analysis.state = 'skipped';
    analysis.detail = 'Sens non pris en charge : rien n’a été analysé.';
  } else if (outcome.status === 'error' && !outcome.ir_module) {
    analysis.state = 'failed';
    analysis.detail = 'Le moteur n’a pas pu lire la source.';
  } else if (syntaxErrors.length) {
    analysis.state = 'failed';
    analysis.detail = `${count(syntaxErrors.length, 'erreur')} de syntaxe dans la source.`;
  } else {
    analysis.state = 'done';
    analysis.detail = outcome.parser_backend ? `Lu par ${outcome.parser_backend}.` : 'Source lue.';
  }

  if (outcome.ir_module) {
    ir.state = refused.length ? 'warning' : 'done';
    ir.detail = refused.length
      ? `IR produite ; ${count(refused.length, 'construction')} hors du sous-ensemble.`
      : 'IR v0.3.0 produite.';
  } else {
    ir.state = analysis.state === 'done' ? 'failed' : 'skipped';
    ir.detail = ir.state === 'failed' ? 'Aucune IR produite.' : 'Non atteinte.';
  }

  if (mode === 'analyze') {
    generation.state = 'skipped';
    generation.detail = 'Analyse seule : pas de génération.';
  } else if (outcome.translated_code) {
    generation.state = 'done';
    generation.detail = 'Code cible écrit.';
  } else if (outcome.blocked || outcome.status === 'blocked') {
    generation.state = 'failed';
    generation.detail = 'Arrêtée : le moteur refuse de deviner.';
  } else {
    generation.state = 'skipped';
    generation.detail = 'Non atteinte.';
  }

  const v = outcome.validation;
  if (!v) {
    validation.state = 'skipped';
    validation.detail = mode === 'analyze' || !outcome.translated_code ? 'Non atteinte.' : 'Aucune vérification renvoyée.';
  } else if (v.syntax_valid === true) {
    validation.state = v.metadata?.isolation === 'none' ? 'warning' : 'done';
    validation.detail = `${v.metadata?.validator ?? v.language_id} : accepté${v.metadata?.isolation === 'none' ? ' (hors sandbox)' : ''}.`;
  } else if (v.syntax_valid === false) {
    validation.state = 'failed';
    validation.detail = `${v.metadata?.validator ?? v.language_id} : refusé.`;
  } else {
    validation.state = 'warning';
    validation.detail = 'Non vérifié : outil de la cible absent ou indisponible.';
  }

  const label: Record<TranslationOutcome['status'], [StepState, string]> = {
    completed: [validation.state === 'failed' ? 'failed' : validation.state === 'done' ? 'done' : 'warning', 'Traduction terminée.'],
    experimental: ['warning', 'Résultat expérimental.'],
    blocked: ['failed', 'Traduction bloquée.'],
    unavailable: ['skipped', 'Sens indisponible.'],
    not_implemented: ['skipped', 'Non implémenté.'],
    error: ['failed', 'Erreur du moteur.'],
  };
  if (mode === 'analyze') {
    result.state = analysis.state === 'done' && ir.state !== 'failed' ? (ir.state === 'warning' ? 'warning' : 'done') : 'failed';
    result.detail = 'Analyse terminée.';
  } else {
    [result.state, result.detail] = label[outcome.status] ?? ['warning', outcome.status];
  }
  return steps;
}

function count(n: number, word: string): string {
  return `${n} ${word}${n > 1 ? 's' : ''}`;
}

export interface Explanation {
  kind: 'syntax' | 'unsupported' | 'semantic' | 'target' | 'import' | 'type' | 'other';
  /** A short title in plain words. */
  title: string;
  /** What it means for the person reading it. */
  meaning: string;
  severity: DiagnosticItem['severity'];
  items: DiagnosticItem[];
}

/** Warning codes of the conformance catalogues that announce a difference of behaviour between the two languages. */
const BEHAVIOUR_CODES = new Set([
  'CULTURE_SENSITIVE_COMPARISON', 'DIVISION_BY_ZERO', 'EVALUATION_ORDER', 'EXCEPTION_TYPE_LOST', 'INDEX_OUT_OF_RANGE',
  'LOOP_BOUND_INTEGER', 'LOOSE_EQUALITY', 'MATH_DOMAIN', 'MODULO_SIGN', 'NUMBER_PARSING', 'RATIONAL_POWER', 'ROUNDING_MODE',
  'STRING_INDEX_UNITS', 'STRING_LENGTH_UNITS', 'STRING_MUTATION', 'TEXT_REPRESENTATION', 'ZERO_DIVISION_MESSAGE',
]);

const KINDS: Array<{ kind: Explanation['kind']; test: (d: DiagnosticItem) => boolean; title: string; meaning: string }> = [
  {
    kind: 'syntax',
    test: isSyntax,
    title: 'Le code source ne se lit pas',
    meaning: 'Corrigez la syntaxe signalée : le moteur ne traduit qu’un code qu’il a pu lire entièrement.',
  },
  {
    kind: 'unsupported',
    test: (d) => /UNSUPPORTED|NESTED_FUNCTION|NOT_TRANSLATED|EXPERIMENTAL_ONLY/.test(d.code),
    title: 'Construction hors du sous-ensemble',
    meaning: 'Le moteur ne sait pas traduire fidèlement cette construction : il bloque plutôt que de deviner. Réécrivez-la avec des constructions prises en charge.',
  },
  {
    kind: 'semantic',
    test: (d) => /SEMANTIC|DIFFERENCE|PRECISION/.test(d.code) || BEHAVIOUR_CODES.has(d.code),
    title: 'Différence entre les deux langages',
    meaning: 'Les deux langages ne se comportent pas pareil ici. Le message dit ce que le code cible fait pour garder le comportement de la source, ou ce qui peut différer.',
  },
  {
    kind: 'target',
    test: (d) => /TARGET|VALIDATION|COMPIL/.test(d.code),
    title: 'L’outil de la cible a refusé le code',
    meaning: 'Le compilateur ou vérificateur du langage cible n’accepte pas le code produit : le résultat n’est pas utilisable tel quel.',
  },
  {
    kind: 'import',
    test: (d) => /IMPORT|DEPENDENCY|MODULE/.test(d.code),
    title: 'Import ou dépendance',
    meaning: 'Un module importé n’a pas d’équivalent connu, ou n’a pas été trouvé.',
  },
  {
    kind: 'type',
    test: (d) => /TYPE/.test(d.code),
    title: 'Type incertain',
    meaning: 'Le moteur a dû choisir un type sans certitude : relisez cette partie du code cible.',
  },
];

const SEVERITY_ORDER: Record<DiagnosticItem['severity'], number> = { fatal: 0, error: 1, warning: 2, info: 3 };

/** Groups the diagnostics by what they mean; errors first. Each group keeps the engine's messages. */
export function explainDiagnostics(diagnostics: DiagnosticItem[]): Explanation[] {
  const groups = new Map<string, Explanation>();
  for (const d of diagnostics) {
    const rule = KINDS.find((k) => k.test(d));
    const kind = rule?.kind ?? 'other';
    const blocking = isError(d);
    const key = `${kind}:${blocking ? 'e' : d.severity}`;
    if (!groups.has(key)) {
      groups.set(key, {
        kind,
        title: rule?.title ?? (blocking ? 'Erreur signalée par le moteur' : d.severity === 'warning' ? 'Avertissement du moteur' : 'Information du moteur'),
        meaning: rule?.meaning ?? 'Le message ci-dessous est celui du moteur, sans interprétation.',
        severity: d.severity,
        items: [],
      });
    }
    const group = groups.get(key)!;
    group.items.push(d);
    if (SEVERITY_ORDER[d.severity] < SEVERITY_ORDER[group.severity]) group.severity = d.severity;
  }
  return [...groups.values()].sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]);
}

export const SEVERITY_LABEL: Record<DiagnosticItem['severity'], string> = {
  fatal: 'Bloquant',
  error: 'Bloquant',
  warning: 'Avertissement',
  info: 'Information',
};

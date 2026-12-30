/**
 * What the home page (the landing) says and shows that is not read from the engine at run time:
 * the example of the hero, its correspondences, the official links and the FAQ. The example is a
 * real output of the engine, frozen here; tests/frontend/landing.test.ts translates it again and
 * fails if the engine no longer produces exactly this code.
 */
import type { CompatibilityEntry, LanguageAdapterInfo } from '../types/api';
import { availableDirections, languagesInPlay } from './compat.ts';

/** A Python file and the TypeScript the engine wrote for it (engine 0.24.1, tsc --noEmit --strict passed). */
export const HERO_EXAMPLE = {
  engineVersion: '0.24.1',
  source: {
    language: 'python',
    file: 'moyenne.py',
    code: `def moyenne(notes: list[float]) -> float:
    if len(notes) == 0:
        return 0.0
    total = 0.0
    for n in notes:
        total += n
    return total / len(notes)
`,
  },
  target: {
    language: 'typescript',
    file: 'moyenne.ts',
    code: `export function moyenne(notes: number[]): number {
  if (notes.length === 0) {
    return 0.0;
  }
  let total = 0.0;
  for (const n of notes) {
    total += n;
  }
  return total / __pyDivisor(notes.length, "division by zero");
}

/** Diviseur Python : zéro lève une exception au lieu de donner Infinity ou NaN. */
function __pyDivisor(value: number, message: string): number {
  if (value === 0) {
    throw new RangeError(message);
  }
  return value;
}
`,
    /** Lines of the target shown before "Voir le code complet": the translated function itself. */
    excerptLines: 10,
  },
  /** The warning the engine attaches to this translation. */
  warning: 'ZERO_DIVISION_MESSAGE',
  validator: 'tsc --noEmit --strict',
} as const;

export interface Correspondence {
  id: string;
  /** IR node kind in the engine's mapping ("function" for the signature). */
  kind: 'function' | 'condition' | 'assignment' | 'loop' | 'return';
  title: string;
  text: string;
  /** Inclusive line ranges, counted from 1. */
  source: [number, number];
  target: [number, number];
  /** Lines the engine added to keep the behaviour of the source (outside the translated function). */
  added?: [number, number];
}

/** Statement-level correspondences, as engine.cli translation_mapping gives them for HERO_EXAMPLE. */
export const HERO_CORRESPONDENCES: Correspondence[] = [
  {
    id: 'signature',
    kind: 'function',
    title: 'Les types changent de nom',
    text: 'list[float] devient number[] et float devient number : TypeScript n’a qu’un type pour les nombres.',
    source: [1, 1],
    target: [1, 1],
  },
  {
    id: 'condition',
    kind: 'condition',
    title: 'La condition garde son sens',
    text: 'len(notes) devient notes.length, == devient === et le bloc indenté reçoit des accolades.',
    source: [2, 3],
    target: [2, 4],
  },
  {
    id: 'assignment',
    kind: 'assignment',
    title: 'Une variable se déclare',
    text: 'Python crée total en l’affectant ; TypeScript demande une déclaration : le moteur écrit let.',
    source: [4, 4],
    target: [5, 5],
  },
  {
    id: 'loop',
    kind: 'loop',
    title: 'La boucle parcourt la même liste',
    text: 'for n in notes devient for (const n of notes) : chaque note est lue une fois, dans le même ordre.',
    source: [5, 6],
    target: [6, 8],
  },
  {
    id: 'division',
    kind: 'return',
    title: 'Le comportement est préservé',
    text: 'En Python, diviser par zéro lève une erreur ; en TypeScript, on obtiendrait Infinity ou NaN. Le moteur ajoute __pyDivisor pour garder le comportement de Python, et signale par un avertissement que le message d’erreur diffère légèrement.',
    source: [7, 7],
    target: [9, 9],
    added: [12, 18],
  },
];

// ---------------------------------------------------------------------------------------------
// Syntax colouring of the two short examples: a few token kinds, enough to read them.

export type TokenKind = 'keyword' | 'type' | 'function' | 'string' | 'number' | 'comment' | 'plain';
export interface Token {
  kind: TokenKind;
  text: string;
}

const KEYWORDS: Record<string, Set<string>> = {
  python: new Set(['def', 'return', 'if', 'elif', 'else', 'for', 'in', 'while', 'import', 'from', 'class', 'try', 'except', 'raise', 'and', 'or', 'not', 'None', 'True', 'False']),
  typescript: new Set(['export', 'function', 'return', 'if', 'else', 'for', 'of', 'in', 'const', 'let', 'throw', 'new', 'while', 'import', 'from', 'class', 'try', 'catch', 'true', 'false', 'null']),
};
const TYPES: Record<string, Set<string>> = {
  python: new Set(['list', 'float', 'int', 'str', 'bool', 'dict']),
  typescript: new Set(['number', 'string', 'boolean', 'void', 'RangeError', 'Error']),
};

const TOKEN = /(\/\*\*?[\s\S]*?\*\/|\/\/[^\n]*|#[^\n]*)|("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|(\b\d+(?:\.\d+)?\b)|([A-Za-z_]\w*)/g;

/** One line of code as coloured tokens; joined back, the tokens give the line unchanged. */
export function tokenize(line: string, language: string): Token[] {
  const keywords = KEYWORDS[language] ?? new Set<string>();
  const types = TYPES[language] ?? new Set<string>();
  const tokens: Token[] = [];
  let last = 0;
  const push = (kind: TokenKind, text: string) => {
    if (!text) return;
    const prev = tokens[tokens.length - 1];
    if (prev && prev.kind === kind) prev.text += text;
    else tokens.push({ kind, text });
  };
  for (const m of line.matchAll(TOKEN)) {
    const index = m.index ?? 0;
    push('plain', line.slice(last, index));
    if (m[1]) push('comment', m[1]);
    else if (m[2]) push('string', m[2]);
    else if (m[3]) push('number', m[3]);
    else {
      const word = m[4];
      const next = line.slice(index + word.length).trimStart();
      if (keywords.has(word)) push('keyword', word);
      else if (types.has(word)) push('type', word);
      else if (next.startsWith('(')) push('function', word);
      else push('plain', word);
    }
    last = index + m[0].length;
  }
  push('plain', line.slice(last));
  return tokens;
}

export const codeLines = (code: string): string[] => code.replace(/\n$/, '').split('\n');

/** Is a line (from 1) inside an inclusive range? */
export const inRange = (line: number, range: readonly [number, number] | undefined): boolean =>
  !!range && line >= range[0] && line <= range[1];

/** The correspondence a clicked line belongs to, the innermost (shortest) one first. */
export function correspondenceAt(side: 'source' | 'target', line: number, list: Correspondence[] = HERO_CORRESPONDENCES): Correspondence | null {
  const hits = list.filter((c) => inRange(line, c[side]) || (side === 'target' && inRange(line, c.added)));
  hits.sort((a, b) => a[side][1] - a[side][0] - (b[side][1] - b[side][0]));
  return hits[0] ?? null;
}

// ---------------------------------------------------------------------------------------------
// Figures of the engine shown on the page: always computed from its answers, never typed here.

export interface LandingStats {
  directions: number;
  languages: string[];
  sources: string[];
  targets: string[];
  allExperimental: boolean;
}

export function landingStats(matrix: CompatibilityEntry[], languages: Pick<LanguageAdapterInfo, 'language_id'>[]): LandingStats {
  const directions = availableDirections(matrix);
  const { active } = languagesInPlay(matrix, languages);
  return {
    directions: directions.length,
    languages: active,
    sources: [...new Set(directions.map((d) => d.source))],
    targets: [...new Set(directions.map((d) => d.target))],
    allExperimental: directions.length > 0 && directions.every((d) => d.status === 'experimental'),
  };
}

// ---------------------------------------------------------------------------------------------
// Official links: the repository of the project (git remote origin) and its public releases.

const REPO = 'https://github.com/jeanpierrenouhailler-dot/codetranslator';

export const LINKS = {
  repository: REPO,
  installation: `${REPO}#-installation-sous-debian-paquet-deb`,
  documentation: `${REPO}/tree/main/docs`,
  license: `${REPO}/blob/main/LICENSE`,
  /** Public page where the Debian package is published (README, "Installation sous Debian"). */
  releases: 'https://github.com/nouhailler/swinux-Linux/releases/tag/codetranslator',
  /** install.sh, to read before running it. */
  installScript: `${REPO}/blob/main/install.sh`,
  /** What each direction translates or blocks, construction by construction (README). */
  supportDetail: `${REPO}#-ce-qui-est-traduit-ce-qui-est-bloqué`,
  /** The French beginner tutorial on YouTube (video/scenarios/tutoriel-fr.ts). */
  tutorial: 'https://www.youtube.com/watch?v=TKsaCvhXg7s',
} as const;

// ---------------------------------------------------------------------------------------------
// The video tutorial (video/scenarios/tutoriel-fr.ts, published on YouTube).

/**
 * The French beginner tutorial. Its chapters are those of video/output/tutoriel-fr.chapters.txt, written by video-studio
 * with the video. Nothing is fetched from YouTube until the visitor starts it (see TutorialVideo).
 */
export const TUTORIAL = {
  videoId: 'TKsaCvhXg7s',
  duration: { label: '9 min 51', iso: 'PT9M51S' },
  chapters: [
    { start: 0, label: 'Introduction' },
    { start: 27, label: 'Présentation' },
    { start: 69, label: 'Découverte de l’interface' },
    { start: 162, label: 'Traduire un premier fichier' },
    { start: 241, label: 'Comprendre et vérifier' },
    { start: 358, label: 'Exemple pratique : migrer un projet' },
    { start: 481, label: 'Aller plus loin' },
    { start: 558, label: 'Conclusion' },
  ],
} as const;

/** The player, on YouTube's domain that sets no cookie before playing; started at a chapter. */
export function tutorialEmbedUrl(start = 0): string {
  const params = new URLSearchParams({ autoplay: '1', rel: '0', hl: 'fr' });
  if (start > 0) params.set('start', String(start));
  return `https://www.youtube-nocookie.com/embed/${TUTORIAL.videoId}?${params}`;
}

/** 69 → "1:09". */
export function chapterTime(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

// ---------------------------------------------------------------------------------------------
// Installation from the sources with curl (install.sh at the root of the repository).

const INSTALL_URL = 'https://raw.githubusercontent.com/jeanpierrenouhailler-dot/codetranslator/main/install.sh';

export type PlatformStatus = 'tried' | 'untried' | 'unsupported';

export const INSTALL = {
  url: INSTALL_URL,
  command: `curl -fsSL ${INSTALL_URL} | sh`,
  /** The same, in three steps, for those who read a script before running it. */
  readFirst: [`curl -fsSL ${INSTALL_URL} -o install.sh`, 'less install.sh', 'sh install.sh'],
  requirements: 'Node.js 22.18 ou plus récent, Python 3.11 ou plus récent, curl et tar.',
  platforms: [
    { id: 'linux', name: 'Linux x86-64', status: 'tried', note: 'Essayé sous Debian 13, sandbox Bubblewrap comprise.' },
    {
      id: 'macos',
      name: 'macOS',
      status: 'untried',
      note: 'Pas encore essayé. Sans Bubblewrap, la sandbox manque : les traductions ne sont pas vérifiées, et le résultat le dit.',
    },
    { id: 'windows', name: 'Windows', status: 'unsupported', note: 'Pas encore pris en charge : le script s’arrête. WSL 2 est une piste, non essayée.' },
  ] as const satisfies readonly { id: string; name: string; status: PlatformStatus; note: string }[],
} as const;

// ---------------------------------------------------------------------------------------------

export interface FaqItem {
  id: string;
  question: string;
  answer: string;
}

/** Short answers, in line with the README and docs/ (AI: docs/architecture/ai.md). */
export const FAQ: FaqItem[] = [
  {
    id: 'public',
    question: 'CodeTranslator est-il réservé aux développeurs ?',
    answer:
      'Non. Le parcours Découvrir et le laboratoire expliquent chaque étape avec de petits exemples, sans connaître tous les langages. Les développeurs y trouvent aussi les diagnostics, l’IR et les rapports de vérification.',
  },
  {
    id: 'ai',
    question: 'L’IA est-elle obligatoire ?',
    answer:
      'Non. Le moteur est déterministe et traduit sans IA. L’assistance IA est désactivée par défaut ; activée, elle propose du code pour certains éléments bloqués d’un projet, et chaque proposition est contrôlée avant que vous l’acceptiez.',
  },
  {
    id: 'cloud',
    question: 'Mes fichiers sont-ils envoyés dans le cloud ?',
    answer:
      'Non. Le moteur, les projets et l’historique restent sur votre machine, dans une base SQLite locale. Seule l’IA, si vous l’activez avec un service distant, peut envoyer du code : après un aperçu exact et votre confirmation de chaque envoi.',
  },
  {
    id: 'languages',
    question: 'Tous les langages sont-ils entièrement pris en charge ?',
    answer:
      'Non. Chaque sens couvre un sous-ensemble de son langage et reste expérimental. Une construction hors de ce sous-ensemble est bloquée et expliquée plutôt qu’approximée.',
  },
  {
    id: 'project',
    question: 'Puis-je traduire un projet entier ?',
    answer:
      'Oui : importez un dossier, une archive ZIP, un dépôt Git local ou un dépôt GitHub public. Le moteur traduit ce qu’il prend en charge, signale le reste, et vous exportez le résultat avec son rapport.',
  },
  {
    id: 'verify',
    question: 'Comment vérifier le résultat d’une traduction ?',
    answer:
      'Chaque fichier traduit est contrôlé par l’outil de la cible, par exemple tsc, javac ou rustc. Sur un projet, la sandbox exécute les tests et les programmes des deux côtés et compare ce qu’ils produisent. Ce n’est pas une preuve d’équivalence : relisez et testez le code.',
  },
  {
    id: 'license',
    question: 'CodeTranslator est-il open source ?',
    answer: 'Oui, sous licence MIT : vous pouvez lire, modifier et redistribuer le code.',
  },
];

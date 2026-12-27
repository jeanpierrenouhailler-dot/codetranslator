/**
 * Identity of each language in the interface: short name, colour (light and dark), Monaco mode.
 * The only place where these are defined. Which directions exist comes from the engine
 * (/api/v1/languages/compatibility), never from here.
 */

export interface LanguageStyle {
  /** Short name shown in the interface ("C#", not "C# 12 (sous-ensemble)"). */
  name: string;
  /** At most four characters, inside a node of a chart. */
  abbr: string;
  /** Colour on a light background, then on a dark one. */
  light: string;
  dark: string;
  /** Monaco language id; MATLAB has none, so plain text rather than a wrong colouring. */
  monaco: string;
}

export const LANGUAGE_STYLES: Record<string, LanguageStyle> = {
  python: { name: 'Python', abbr: 'Py', light: '#3776ab', dark: '#7fb0e0', monaco: 'python' },
  typescript: { name: 'TypeScript', abbr: 'TS', light: '#0e7490', dark: '#38bdf8', monaco: 'typescript' },
  javascript: { name: 'JavaScript', abbr: 'JS', light: '#a16207', dark: '#facc15', monaco: 'javascript' },
  java: { name: 'Java', abbr: 'Java', light: '#c2410c', dark: '#fb923c', monaco: 'java' },
  kotlin: { name: 'Kotlin', abbr: 'Kt', light: '#9333ea', dark: '#c084fc', monaco: 'kotlin' },
  c: { name: 'C', abbr: 'C', light: '#475569', dark: '#a3b3c9', monaco: 'c' },
  cpp: { name: 'C++', abbr: 'C++', light: '#be185d', dark: '#f472b6', monaco: 'cpp' },
  rust: { name: 'Rust', abbr: 'Rs', light: '#92400e', dark: '#d6a27a', monaco: 'rust' },
  ruby: { name: 'Ruby', abbr: 'Rb', light: '#dc2626', dark: '#f87171', monaco: 'ruby' },
  perl: { name: 'Perl', abbr: 'Pl', light: '#1e3a8a', dark: '#93a8f4', monaco: 'perl' },
  php: { name: 'PHP', abbr: 'PHP', light: '#5b5fa8', dark: '#a5a8dc', monaco: 'php' },
  r: { name: 'R', abbr: 'R', light: '#15803d', dark: '#4ade80', monaco: 'r' },
  matlab: { name: 'MATLAB', abbr: 'M', light: '#4d7c0f', dark: '#a3e635', monaco: 'plaintext' },
  csharp: { name: 'C#', abbr: 'C#', light: '#7e22ce', dark: '#d8b4fe', monaco: 'csharp' },
  'demo-exp': { name: 'demo-exp', abbr: 'demo', light: '#64748b', dark: '#94a3b8', monaco: 'plaintext' },
};

const FALLBACK: LanguageStyle = { name: '', abbr: '?', light: '#64748b', dark: '#94a3b8', monaco: 'plaintext' };

export function languageStyle(id: string): LanguageStyle {
  return LANGUAGE_STYLES[id] ?? { ...FALLBACK, name: id };
}

export const languageName = (id: string): string => languageStyle(id).name;

/** The CSS colour of a language: a variable that follows the theme (see applyLanguagePalette). */
export const languageColor = (id: string): string => `var(--lang-${cssId(id)}, #64748b)`;

function cssId(id: string): string {
  return id.replace(/[^a-z0-9-]/gi, '_');
}

/** Sets one CSS variable per language on the root element, for the current theme. */
export function languagePalette(dark: boolean): Record<string, string> {
  const vars: Record<string, string> = {};
  for (const [id, style] of Object.entries(LANGUAGE_STYLES)) vars[`--lang-${cssId(id)}`] = dark ? style.dark : style.light;
  return vars;
}

export function applyLanguagePalette(dark: boolean, root: HTMLElement = document.documentElement): void {
  for (const [name, value] of Object.entries(languagePalette(dark))) root.style.setProperty(name, value);
}

/** "C# 12 (sous-ensemble, comme .NET 10)" → "sous-ensemble, comme .NET 10": what the engine says of its scope. */
export function scopeOf(displayName: string): string {
  const match = /\(([^)]*)\)\s*$/.exec(displayName);
  return match ? match[1] : '';
}

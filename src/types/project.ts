import type { DiagnosticItem } from './api';

export type TargetLanguage = 'python' | 'typescript' | 'javascript' | 'java' | 'cpp' | 'rust' | 'kotlin';

export interface DemoInfo {
  id: string;
  title: string;
  description: string;
}

export interface ImportRequest {
  kind: 'local' | 'git' | 'github' | 'demo';
  path?: string;
  url?: string;
  ref?: string;
  demo?: string;
  confirm_download?: boolean;
  target_language?: TargetLanguage | null;
  options?: { excluded_dirs: string[] };
}

export interface AnalyzedFile {
  path: string;
  size: number;
  lines: number;
  category: string;
  language: string | null;
  encoding: string | null;
  note: string;
  status: string;
  target_path?: string | null;
  diagnostics: DiagnosticItem[];
  symbols: Array<{ name: string; kind: string; line: number; signature: string }>;
}

export interface GraphNode {
  id: string;
  kind: 'module' | 'stdlib' | 'external';
  in_cycle?: boolean;
  entry_point?: boolean;
  unused?: boolean;
  test?: boolean;
}

export interface GraphEdge {
  source: string;
  target: string;
  kind: 'internal' | 'stdlib' | 'external' | 'unresolved';
  specifier: string;
  line: number;
  symbols: string[];
}

export interface DependencyGraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
  cycles: string[][];
  order: string[];
  entry_points: Array<{ path: string; reason: string }>;
  unresolved: GraphEdge[];
  unused: string[];
  unused_certainty: 'established' | 'undetermined';
  unused_reason: string;
}

export interface ExternalDependencyInfo {
  name: string;
  specifier: string;
  scope: string;
  members_used: string[];
  files: string[];
  declared: boolean;
  declared_version: string | null;
  status: 'replaced' | 'partial' | 'unresolved' | 'unused';
  replacements: Record<string, string>;
  unproven_members: string[];
  candidate: string | null;
}

export interface ProjectAnalysis {
  source_language: TargetLanguage;
  target_language: TargetLanguage;
  files: AnalyzedFile[];
  languages: Record<string, number>;
  graph: DependencyGraphData;
  dependencies: ExternalDependencyInfo[];
  incompatibilities: Array<{ code: string; message: string; count: number }>;
  diagnostics: DiagnosticItem[];
  summary: Record<
    | 'files_total'
    | 'modules'
    | 'translatable'
    | 'depends_on_blocked'
    | 'needs_intervention'
    | 'imports_internal'
    | 'imports_external'
    | 'imports_unresolved'
    | 'cycles',
    number
  >;
  operations: Record<
    | 'files_to_translate'
    | 'imports_to_rewrite'
    | 'dependencies_to_review'
    | 'files_to_fix_first'
    | 'files_to_copy'
    | 'launch_scripts_to_adapt',
    number
  >;
  note: string;
}

export interface TranslatedFile {
  path: string;
  status: string;
  target_path: string | null;
  diagnostics: DiagnosticItem[];
  supplement?: { elements: string[]; origin?: string; model?: string };
}

export interface ProjectTranslation {
  status: 'completed' | 'partial' | 'blocked';
  files: TranslatedFile[];
  generated: string[];
  launch_scripts: Array<{ origin: string; source_command: string; target_command: string | null; note: string }>;
  diagnostics: DiagnosticItem[];
  counts: Record<string, number>;
  reused: number;
  validation: { status: string; message: string; functional_note: string };
  finished_at: string;
}

export interface TranslationProgress {
  state: 'running' | 'cancelled' | 'error' | 'finished';
  stage?: 'analysis' | 'translation' | 'validation';
  done?: number;
  total?: number;
  current?: string | null;
  error?: string;
}

export interface ProgressResponse {
  progress: TranslationProgress | null;
  running: boolean;
}

export interface ExportResult {
  path: string;
  name: string;
  files: number;
  status: string;
  source_integrity: { origin: string; note: string; origin_changes: string[] };
  validation: { message: string };
}

export interface ProjectOverview {
  project: {
    id: string;
    name: string;
    origin: { type: string; location: string; commit?: string; ref?: string };
    source_language: TargetLanguage;
    target_language: TargetLanguage;
    skipped: Array<{ path: string; reason: string }>;
    fingerprint: string;
  };
  analysis: ProjectAnalysis;
  translation: ProjectTranslation | null;
  progress: TranslationProgress | null;
  last_export: ExportResult | null;
  running: boolean;
}

export interface ComparisonResult {
  files: Array<{
    source: string | null;
    target: string | null;
    change: 'added' | 'removed' | 'modified' | 'unchanged';
    status: string;
  }>;
  functions: Array<{
    path: string;
    name: string;
    source_signature: string;
    target_signature: string | null;
    status: 'transformed' | 'not_translated';
  }>;
  dependencies: ExternalDependencyInfo[];
  untranslated: Array<{ path: string; element: string; reason: string }>;
  summary: Record<'added' | 'removed' | 'modified' | 'unchanged', number>;
}

export interface FileDiff {
  path: string;
  target_path: string | null;
  source: string;
  target: string;
  diff: string;
  rejected_code: string | null;
}

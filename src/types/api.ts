export type NavSection =
  | 'home'
  | 'dashboard'
  | 'translate'
  | 'projects'
  | 'history'
  | 'learn'
  | 'lab'
  | 'settings'
  | 'engine';

/** Optional context of a navigation: a direction to open in the translation space. */
export interface NavTarget {
  source?: string;
  target?: string;
}

export type Navigate = (section: NavSection, target?: NavTarget) => void;

export type ThemeMode = 'system' | 'light' | 'dark';

export interface HealthResponse {
  status: string;
  service: string;
  engine_source_of_truth?: string;
  fastapi_reference?: string;
  engine_version: string;
  ir_schema_version: string;
  phase: string;
  persistence: {
    engine: string;
    ready: boolean;
    projects_count: number;
    jobs_count: number;
  };
  ai_enabled: boolean;
  ai_provider: string;
  sandbox_isolation_available: boolean;
  network_calls_allowed: boolean;
}

export interface EngineCapabilities {
  engine_version: string;
  ir_schema_version: string;
  phase: string;
  supports_syntax_analysis: boolean;
  supports_semantic_analysis: boolean;
  supports_translation_preview: boolean;
  supports_full_project_translation: boolean;
  supports_sandbox_execution: boolean;
  ai_required: boolean;
  registered_languages: number;
  tree_sitter?: {
    core_installed: boolean;
    python_grammar_installed: boolean;
    typescript_grammar_installed: boolean;
    python_grammar_spec: string;
    typescript_grammar_spec: string;
  };
}

export interface LanguageAdapterInfo {
  language_id: string;
  display_name: string;
  version: string;
  status: 'planned' | 'experimental' | 'conformant' | 'unavailable';
  file_extensions: string[];
  capabilities: {
    detection: boolean;
    syntax_analysis: boolean;
    semantic_analysis: boolean;
    to_ir: boolean;
    from_ir: boolean;
    validation: boolean;
  };
  external_dependencies: string[];
  limitations: string[];
  conformance_verified: boolean;
  metadata?: {
    parser_backend?: string;
    tree_sitter_installed?: boolean;
  };
}

export interface CompatibilityEntry {
  source: string;
  target: string;
  status: 'unavailable' | 'experimental' | 'conformant';
  conformance_tests_passed: boolean;
  notes: string;
  /** Recorded results of the conformance suite (Python <-> TypeScript only). */
  verification?: PairVerification;
}

export type ConstructStatus = 'SUPPORTED' | 'PARTIAL' | 'UNSUPPORTED' | 'NOT_VERIFIED';

export interface PairVerification {
  level: 'verified_subset' | 'partially_verified' | 'experimental';
  label: string;
  reason: string;
  results_current: boolean;
  recorded_at: string | null;
  environment: Record<string, string> | null;
  command: string;
  cases: { total: number; passed: number; failed: number };
  constructs: {
    id: string;
    label: string;
    status: ConstructStatus;
    cases: number;
    same: number;
    warned: string[];
    blocked: string[];
    failed: { id: string; reason: string }[];
  }[];
  statuses: Record<ConstructStatus, string>;
  scope: string;
}

export interface ProjectRecord {
  id: string;
  name: string;
  root_path: string;
  source_language: string | null;
  target_language: string | null;
  description: string;
  created_at: string;
  updated_at: string;
  files_count?: number;
  imported?: boolean;
}

export interface DiagnosticItem {
  code: string;
  message: string;
  severity: 'info' | 'warning' | 'error' | 'fatal';
  source: string;
  hint?: string;
  location?: {
    file_path: string;
    start: { line: number; column: number };
    end: { line: number; column: number };
    language_id?: string;
  };
}

export interface ValidationReportInfo {
  status: string;
  language_id: string;
  message: string;
  syntax_valid: boolean | null;
  functional_valid: boolean | null;
  diagnostics: DiagnosticItem[];
  /** isolation: where tsc ran ('bubblewrap', or 'none' for the host fallback). */
  metadata?: { validator?: string; isolation?: string };
}

export interface TranslationOutcome {
  job_id?: string;
  status: 'completed' | 'blocked' | 'unavailable' | 'not_implemented' | 'error' | 'experimental';
  source_language: string;
  target_language?: string;
  file_path: string;
  translated_code?: string | null;
  ir_module?: Record<string, unknown> | null;
  validation?: ValidationReportInfo | null;
  blocked?: boolean;
  parser_backend?: string | null;
  ai_used?: boolean;
  warnings?: string[];
  message: string;
  diagnostics: DiagnosticItem[];
}

export interface TranslationJobRecord {
  id: string;
  project_id: string | null;
  source_language: string;
  target_language: string;
  file_path: string | null;
  status: string;
  ai_enabled: number;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface AppSettings {
  theme: ThemeMode;
  ai_enabled: boolean;
  ai_provider: 'disabled' | 'ollama' | 'compatible';
  ai_model: string;
  ai_endpoint: string;
  ai_history: boolean;
  ai_timeout_seconds: number;
  allow_remote_ai: boolean;
  locale: 'fr' | 'en';
  /** Daily check of the published versions (off by default). */
  update_check_automatic?: boolean;
}

/** GET /api/v1/updates (server/updates.ts). */
export interface UpdateCheckResult {
  checked_at: string;
  status: 'up_to_date' | 'update_available' | 'not_published' | 'error';
  installed_version: string;
  latest: { version: string; asset_name: string; published_at: string | null; release_url: string } | null;
  message: string;
  automatic: boolean;
}

export interface UpdateState {
  installed: { version: string; released_on: string | null; source: 'package' | 'sources' };
  automatic: boolean;
  interval_hours: number;
  releases_page: string;
  last_check: UpdateCheckResult | null;
}

export interface IRValidationResult {
  schema_version: string;
  valid: boolean;
  diagnostics: DiagnosticItem[];
  summary: {
    dependencies: number;
    imports: number;
    types: number;
    constants: number;
    variables: number;
    functions: number;
    classes: number;
  };
}

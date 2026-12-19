export type NavSection =
  | 'home'
  | 'dashboard'
  | 'translate'
  | 'projects'
  | 'history'
  | 'settings'
  | 'engine';

export type ThemeMode = 'system' | 'light' | 'dark';

export interface HealthResponse {
  status: string;
  service: string;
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
}

export interface CompatibilityEntry {
  source: string;
  target: string;
  status: 'unavailable' | 'experimental' | 'conformant';
  conformance_tests_passed: boolean;
  notes: string;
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
}

export interface DiagnosticItem {
  code: string;
  message: string;
  severity: 'info' | 'warning' | 'error' | 'fatal';
  source: string;
  hint?: string;
}

export interface TranslationOutcome {
  job_id?: string;
  status: 'unavailable' | 'not_implemented' | 'error' | 'experimental';
  source_language: string;
  target_language?: string;
  file_path: string;
  translated_code?: string | null;
  ir_module?: unknown;
  ai_used?: boolean;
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
  ai_provider: 'disabled' | 'local-stub' | 'remote-opt-in';
  allow_remote_ai: boolean;
  locale: 'fr' | 'en';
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

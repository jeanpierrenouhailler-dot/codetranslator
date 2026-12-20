export interface BackendInfo {
  name: string;
  available: boolean;
  reason: string;
  detected: boolean;
  implemented: boolean;
  checks: Array<{ name: string; passed: boolean }>;
  details: Record<string, unknown>;
}

export interface PolicyInfo {
  name: string;
  timeout_seconds: number;
  max_memory_mb: number;
  max_cpu_seconds: number;
  max_processes: number;
  max_file_bytes: number;
  allow_network: boolean;
  allow_filesystem_write: boolean;
}

export interface SandboxStatus {
  available: boolean;
  backends: BackendInfo[];
  policies: PolicyInfo[];
  platforms: Array<{ name: string; supported: boolean; note: string }>;
}

export interface CallCase {
  path?: string;
  function: string;
  args: unknown[];
}

export type CheckStatus = 'passed' | 'failed' | 'not_run';

export interface CheckSection {
  status: CheckStatus;
  message: string;
  files?: number;
  errors?: Array<{ path: string; message: string }>;
}

export interface TestSection {
  status: CheckStatus;
  message: string;
  passed?: number;
  failed?: number;
  cases?: Array<{ name: string; state: string; message: string }>;
}

export interface EncodedValue {
  t: string;
  v?: unknown;
  undefined?: boolean;
  integral?: boolean;
}

export interface Judgement {
  outcome: 'identical' | 'normalized' | 'different' | 'not_comparable';
  differences: string[];
  rules: string[];
  reason: string;
}

export interface CallObservation {
  state: string;
  value?: EncodedValue;
  error?: { name: string; message: string };
  stdout?: string;
  args_after?: EncodedValue[];
}

export interface FunctionResult extends Judgement {
  path: string;
  function: string;
  args: unknown[];
  origin: 'automatic' | 'user';
  source_raises: boolean;
  source: CallObservation;
  target: CallObservation;
}

export interface ProgramRun {
  status: string;
  exit_code: number | null;
  stdout: string;
  stderr: string;
  duration_ms: number;
  file_changes: Record<string, { change: string }>;
}

export interface ProgramResult extends Judgement {
  path: string;
  source: ProgramRun;
  target: ProgramRun;
}

export interface ConformanceReport {
  created_at: string;
  verdict: 'refused' | 'failed' | 'differences' | 'inconclusive' | 'no_difference';
  message: string;
  disclaimer: string;
  subject: { name: string; source_language: string; target_language: string; source_sha256: string; target_sha256: string };
  environment: {
    backend: BackendInfo;
    runtimes: Record<string, string>;
    policies: Record<string, { declared: PolicyInfo; applied: Record<string, number> }>;
  };
  syntax: Record<'source' | 'target', CheckSection>;
  compilation: Record<'source' | 'target', CheckSection>;
  tests: {
    source: TestSection;
    target: TestSection;
    comparison: { compared: number; different: string[]; only_source: string[]; only_target: string[] } | null;
  };
  behaviour: { functions: FunctionResult[]; programs: ProgramResult[]; summary: Record<string, number> };
  normalization_rules: Record<string, string>;
  restrictions: string[];
  unverified: Array<{ path: string; element: string; reason: string }>;
  security: Array<{ side: string; label: string; limit: string; message: string }>;
  logs: Array<{
    label: string;
    side: string;
    command: string;
    policy: string;
    status: string;
    exit_code: number | null;
    duration_ms: number;
    cpu_ms: number;
    memory_peak_bytes: number | null;
    message: string;
    stdout: string;
    stderr: string;
    truncated: boolean;
  }>;
}

export interface ValidationResponse {
  report: ConformanceReport | null;
  markdown: string | null;
  progress: { state: string; step: number; current?: string; error?: string | null } | null;
}

export interface ValidationProgressResponse {
  progress: ValidationResponse['progress'];
  running: boolean;
  error: string | null;
}

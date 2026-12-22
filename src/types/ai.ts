import type { CallObservation, CheckStatus } from './validation';

export type AiKind = 'translate' | 'fix' | 'explain';
export type AiLevel = 'unverified' | 'syntax_valid' | 'compiles' | 'tests_passed' | 'behaviour_matched';
export type AiState =
  | 'prepared' | 'proposed' | 'explained' | 'rejected' | 'failed' | 'cancelled' | 'accepted' | 'refused' | 'replaced' | 'rolled_back';

export interface AiModel {
  name: string;
  remote: boolean;
  remote_host: string | null;
  parameters: string | null;
}

export interface AiStatus {
  enabled: boolean;
  selected: string;
  ready: boolean;
  reason: string;
  destination: { remote: boolean; host: string } | null;
  providers: Array<{ provider_id: string; kind: string; available: boolean; reason: string; endpoint: string | null; models: AiModel[] }>;
  key_present: boolean;
}

export interface AiDestination {
  provider: string;
  model: string | null;
  remote: boolean;
  host: string;
}

export interface AiSummary {
  id: string;
  kind: AiKind;
  path: string;
  state: AiState;
  created_at: string;
  destination: AiDestination;
  level: AiLevel;
  error: string | null;
  elements: Array<{ name: string; kind: string }>;
  accepted_differences: boolean | null;
}

/** What one side did: the result of a call, or the run of a program. */
export type AiObservation = CallObservation | { exit_code: number; stdout?: string; stderr?: string };

export interface AiRecord extends AiSummary {
  system?: string;
  prompt?: string;
  digest: string;
  source_language: string;
  target_language: string;
  source_code: string;
  removed_secrets: number;
  warnings: string[];
  checks?: Record<string, { status: CheckStatus; messages: string[] }>;
  adjustments?: string[];
  uncertain?: string[];
  before?: string | null;
  after?: string | null;
  code?: string;
  proposal?: { code: string; changes: string[]; justification: string; assumptions: string[]; dependencies: string[] };
  explanation?: { summary: string; details: string[]; uncertainties: string[] };
  differences?: Array<{ function: string; args: unknown[] | null; differences: string[]; source: AiObservation; target: AiObservation }>;
  unverified?: Array<{ element: string; reason: string }>;
}

export interface AiOverview {
  targets: Array<{ path: string; kind: AiKind; messages: string[] }>;
  /** False when the project's target language has no AI assistance yet (JavaScript, Java, C++). */
  available: boolean;
  accepted: Array<{ path: string; elements: string[]; provider: string; model: string; level: AiLevel; accepted_at: string; failed: string[] }>;
  records: AiSummary[];
  journal: Array<{ at: string; event: string; request_id: string; path: string; provider: string; model: string; remote: boolean; host: string; input_tokens: number | null; output_tokens: number | null }>;
  running: boolean;
}

export interface AiProgress {
  progress: { state: string; request_id: string; current?: string } | null;
  running: boolean;
  error: string | null;
}

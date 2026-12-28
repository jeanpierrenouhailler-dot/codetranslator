import type {
  AppSettings,
  CompatibilityEntry,
  EngineCapabilities,
  HealthResponse,
  IRValidationResult,
  LanguageAdapterInfo,
  ProjectRecord,
  TranslationJobRecord,
  TranslationOutcome,
  UpdateState,
} from '../types/api';
import type {
  ComparisonResult,
  DemoInfo,
  ExportResult,
  FileDiff,
  ImportRequest,
  ProgressResponse,
  ProjectOverview,
  TargetLanguage,
} from '../types/project';
import type { AiProgress, AiStatus } from '../types/ai';
import type { CallCase, SandboxStatus, ValidationProgressResponse, ValidationResponse } from '../types/validation';
import type { TranslationMapping } from '../types/mapping';

const API_BASE = '/api/v1';

export class ApiError extends Error {
  status: number;
  code?: string;
  details?: string[];

  constructor(message: string, status: number, code?: string, details?: string[]) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });

  const payload = (await response.json().catch(() => null)) as Record<string, unknown> | null;
  if (!response.ok) {
    const message =
      (payload && typeof payload.error === 'string' && payload.error) ||
      (payload && typeof payload.message === 'string' && payload.message) ||
      `Erreur HTTP ${response.status}`;
    throw new ApiError(
      message,
      response.status,
      payload && typeof payload.code === 'string' ? payload.code : undefined,
      payload && Array.isArray(payload.details) ? payload.details.map(String) : undefined
    );
  }
  return payload as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/health');
}

export async function fetchCapabilities(): Promise<EngineCapabilities> {
  return requestJson<EngineCapabilities>('/translation/capabilities');
}

export async function fetchLanguages(): Promise<{ languages: LanguageAdapterInfo[]; note?: string }> {
  return requestJson('/languages');
}

export async function fetchCompatibility(): Promise<{ matrix: CompatibilityEntry[] }> {
  return requestJson('/languages/compatibility');
}

export async function fetchProjects(): Promise<{ projects: ProjectRecord[] }> {
  return requestJson('/projects');
}

export async function createProject(input: {
  name: string;
  root_path: string;
  source_language?: string | null;
  target_language?: string | null;
  description?: string;
}): Promise<ProjectRecord> {
  return requestJson('/projects', {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export async function deleteProject(id: string): Promise<{ deleted: boolean; id: string }> {
  return requestJson(`/projects/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export async function fetchHistory(limit = 50): Promise<{ jobs: TranslationJobRecord[] }> {
  return requestJson(`/history?limit=${encodeURIComponent(String(limit))}`);
}

export async function fetchSettings(): Promise<{ settings: AppSettings }> {
  return requestJson('/settings');
}

export async function updateSettings(partial: Partial<AppSettings>): Promise<{ settings: AppSettings }> {
  return requestJson('/settings', {
    method: 'PUT',
    body: JSON.stringify(partial),
  });
}

export async function fetchUpdates(): Promise<UpdateState> {
  return requestJson('/updates');
}

/** Asks the server to look for a newer published version now; nothing is downloaded. */
export async function checkUpdates(): Promise<UpdateState> {
  return requestJson('/updates/check', { method: 'POST' });
}

export async function requestAnalysis(input: {
  source_language: string;
  file_path: string;
  content: string;
}): Promise<TranslationOutcome> {
  const response = await fetch(`${API_BASE}/translation/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
  const data = (await response.json()) as TranslationOutcome;
  if (!response.ok && response.status !== 501 && response.status !== 422) {
    throw new ApiError(data.message || 'Erreur lors de l’analyse.', response.status);
  }
  return data;
}

export async function requestTranslationPreview(input: {
  source_language: string;
  target_language: string;
  file_path: string;
  content: string;
  use_ai?: boolean;
  project_id?: string | null;
}): Promise<TranslationOutcome> {
  const response = await fetch(`${API_BASE}/translation/preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
  const data = (await response.json()) as TranslationOutcome;
  if (!response.ok && response.status !== 501 && response.status !== 422) {
    throw new ApiError(data.message || 'Erreur lors de la prévisualisation.', response.status);
  }
  return data;
}

/** Correspondences source → target (read-only, no history entry). */
export async function requestTranslationMapping(input: {
  source_language: string;
  target_language: string;
  file_path: string;
  content: string;
}): Promise<TranslationMapping> {
  const response = await fetch(`${API_BASE}/translation/mapping`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
  const data = (await response.json()) as TranslationMapping & { error?: string };
  if (!response.ok && response.status !== 501) {
    throw new ApiError(data.error || 'Correspondances indisponibles.', response.status);
  }
  return data;
}

export async function fetchExampleIr(): Promise<string> {
  const response = await fetch(`${API_BASE}/ir/example`);
  if (!response.ok) {
    throw new ApiError('Impossible de charger l’exemple IR.', response.status);
  }
  const obj = await response.json();
  return JSON.stringify(obj, null, 2);
}

export async function validateIrDocument(rawJson: string): Promise<IRValidationResult> {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawJson);
  } catch (err) {
    return {
      schema_version: '0.1.0',
      valid: false,
      diagnostics: [
        {
          code: 'JSON_PARSE_ERROR',
          severity: 'error',
          source: 'client',
          message: err instanceof Error ? err.message : 'JSON invalide.',
        },
      ],
      summary: {
        dependencies: 0,
        imports: 0,
        types: 0,
        constants: 0,
        variables: 0,
        functions: 0,
        classes: 0,
      },
    };
  }

  const response = await fetch(`${API_BASE}/ir/validate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ document: parsed }),
  });
  return (await response.json()) as IRValidationResult;
}

const projectPath = (id: string, action: string) => `/projects/${encodeURIComponent(id)}/${action}`;

export async function fetchDemos(): Promise<{ demos: DemoInfo[] }> {
  return requestJson('/projects/demos');
}

export async function importProject(input: ImportRequest): Promise<{ id: string }> {
  return requestJson('/projects/import', { method: 'POST', body: JSON.stringify(input) });
}

export async function importZip(
  file: File,
  target: TargetLanguage | null,
  excludedDirs?: string[]
): Promise<{ id: string }> {
  const query = new URLSearchParams({ name: file.name });
  if (target) query.set('target_language', target);
  if (excludedDirs) query.set('excluded_dirs', excludedDirs.join(','));
  return requestJson(`/projects/import/zip?${query.toString()}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/zip' },
    body: file,
  });
}

export async function fetchOverview(id: string): Promise<ProjectOverview> {
  return requestJson(projectPath(id, 'overview'));
}

export async function fetchProgress(id: string): Promise<ProgressResponse> {
  return requestJson(projectPath(id, 'progress'));
}

export async function analyzeProject(id: string, target: TargetLanguage): Promise<{ id: string }> {
  return requestJson(projectPath(id, 'analyze'), { method: 'POST', body: JSON.stringify({ target_language: target }) });
}

export async function translateProject(id: string, resume: boolean): Promise<void> {
  await requestJson(projectPath(id, 'translate'), { method: 'POST', body: JSON.stringify({ resume }) });
}

export async function cancelProject(id: string): Promise<void> {
  await requestJson(projectPath(id, 'cancel'), { method: 'POST', body: '{}' });
}

export async function fetchComparison(id: string): Promise<ComparisonResult> {
  return requestJson(projectPath(id, 'comparison'));
}

export async function fetchDiff(id: string, path: string): Promise<FileDiff> {
  return requestJson(`${projectPath(id, 'diff')}?path=${encodeURIComponent(path)}`);
}

export async function fetchReport(id: string): Promise<{ markdown: string }> {
  return requestJson(projectPath(id, 'report'));
}

export async function exportProject(id: string, destination: string): Promise<ExportResult> {
  return requestJson(projectPath(id, 'export'), { method: 'POST', body: JSON.stringify({ destination }) });
}

export const exportZipUrl = (id: string) => `${API_BASE}${projectPath(id, 'export.zip')}`;

export async function fetchSandbox(): Promise<SandboxStatus> {
  return requestJson('/sandbox');
}

export async function validateProject(id: string, cases: CallCase[]): Promise<void> {
  await requestJson(projectPath(id, 'validate'), { method: 'POST', body: JSON.stringify({ confirm_execution: true, cases }) });
}

export async function fetchValidation(id: string): Promise<ValidationResponse> {
  return requestJson(projectPath(id, 'validation'));
}

export async function fetchValidationProgress(id: string): Promise<ValidationProgressResponse> {
  return requestJson(projectPath(id, 'validation-progress'));
}

export async function validateSnippet(
  input: { source_language: string; target_language: string; content: string; cases: CallCase[] },
  signal: AbortSignal
): Promise<ValidationResponse> {
  return requestJson('/validation/snippet', { method: 'POST', body: JSON.stringify({ ...input, confirm_execution: true }), signal });
}

export async function fetchAiStatus(settings: Partial<AppSettings> = {}): Promise<AiStatus> {
  return requestJson('/ai/status', { method: 'POST', body: JSON.stringify(settings) });
}

export async function callAi<T>(
  id: string,
  action: 'overview' | 'record' | 'prepare' | 'run' | 'accept' | 'refuse' | 'rollback' | 'clear',
  body: Record<string, unknown> = {}
): Promise<T> {
  return requestJson(projectPath(id, `ai/${action}`), { method: 'POST', body: JSON.stringify(body) });
}

export async function fetchAiProgress(id: string): Promise<AiProgress> {
  return requestJson(projectPath(id, 'ai-progress'));
}

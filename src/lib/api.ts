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
} from '../types/api';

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

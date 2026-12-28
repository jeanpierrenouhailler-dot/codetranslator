import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { fileURLToPath } from 'node:url';
import express, { type Request, type Response, type NextFunction } from 'express';
import { z } from 'zod';
import { accessGuard, developmentFiles, isLocalRequest, readAccessConfig } from './server/access.ts';
import { RELEASES_PAGE, checkForUpdates, installedRelease, isDue, type UpdateCheck } from './server/updates.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT || 3000);
const ACCESS = readAccessConfig(process.env);
const DATA_DIR = path.resolve(__dirname, 'data');
const WORKSPACE_ROOT = path.resolve(process.env.CODETRANSLATOR_WORKSPACE || path.join(DATA_DIR, 'workspaces'));
// Folders from which local projects may be imported; the home directory by default.
const IMPORT_ROOTS = process.env.CODETRANSLATOR_IMPORT_ROOTS
  ? process.env.CODETRANSLATOR_IMPORT_ROOTS.split(path.delimiter).filter(Boolean)
  : undefined;
const MAX_ARCHIVE_BYTES = 50 * 1024 * 1024;
const DB_PATH = process.env.CODETRANSLATOR_DB_PATH
  ? path.resolve(process.env.CODETRANSLATOR_DB_PATH)
  : path.resolve(DATA_DIR, 'codetranslator.sqlite');

fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });
fs.mkdirSync(WORKSPACE_ROOT, { recursive: true });

// ---------------------------------------------------------------------------
// Single-Source-of-Truth Python Engine Gateway (see ADR-003)
// Invokes `python3 -m engine.cli <action>` with argument array (no shell).
// ---------------------------------------------------------------------------
const ALLOWED_ENGINE_ACTIONS = new Set([
  'capabilities',
  'languages',
  'compatibility',
  'analyze',
  'translate',
  'translation_mapping',
  'validate_ir',
  'project_demos',
  'project_import',
  'project_analyze',
  'project_translate',
  'project_cancel',
  'project_overview',
  'project_compare',
  'project_diff',
  'project_report',
  'project_export',
  'project_sandbox',
  'project_validate',
  'project_validation',
  'project_snippet',
]);
// The assistance has its own entry point: the engine never loads it (see ADR-002).
const ALLOWED_AI_ACTIONS = new Set([
  'ai_status',
  'ai_overview',
  'ai_prepare',
  'ai_run',
  'ai_accept',
  'ai_refuse',
  'ai_rollback',
  'ai_clear',
  'ai_record',
]);
const AI_KEY_NAME = 'CODETRANSLATOR_AI_API_KEY';

interface EngineCallResult {
  http_status: number;
  body: Record<string, unknown>;
}

function callPythonEngine(
  action: string,
  payload: Record<string, unknown> = {},
  limits: { timeoutMs?: number; maxChars?: number; signal?: AbortSignal } = {}
): Promise<EngineCallResult> {
  const ai = ALLOWED_AI_ACTIONS.has(action);
  if (!ai && !ALLOWED_ENGINE_ACTIONS.has(action)) {
    return Promise.resolve({ http_status: 400, body: { error: `Action interdite : ${action}` } });
  }

  return new Promise((resolve, reject) => {
    const child = spawn('python3', ['-m', ai ? 'ai.cli' : 'engine.cli', action], {
      cwd: __dirname,
      stdio: ['pipe', 'pipe', 'pipe'],
      shell: false,
      // The engine and the tools it starts never need the keys of this server.
      env: Object.fromEntries(
        Object.entries(process.env).filter(
          ([name]) => (ai && name === AI_KEY_NAME) || !/KEY|TOKEN|SECRET|PASSW|CREDENTIAL/i.test(name)
        )
      ),
    });
    // SIGTERM lets the engine remove its temporary files; the sandbox dies with it in any case.
    const stop = () => {
      child.kill('SIGTERM');
      setTimeout(() => child.kill('SIGKILL'), 3_000).unref();
    };
    limits.signal?.addEventListener('abort', stop, { once: true });

    const timeout = setTimeout(() => {
      stop();
      reject(new Error('Délai dépassé lors de l’appel au moteur Python.'));
    }, limits.timeoutMs ?? 15_000);

    let stdout = '';
    let stderr = '';
    const maxChars = limits.maxChars ?? 2 * 1024 * 1024;
    // Decode as a stream: a chunk may end in the middle of an accented character.
    child.stdout.setEncoding('utf-8');
    child.stderr.setEncoding('utf-8');

    child.stdout.on('data', (chunk: string) => {
      stdout += chunk;
      if (stdout.length > maxChars) {
        child.kill('SIGKILL');
        reject(new Error('Réponse moteur trop volumineuse.'));
      }
    });
    child.stderr.on('data', (chunk: string) => {
      if (stderr.length < 20_000) stderr += chunk;
    });
    // An engine that stops before reading its input must not stop the server with it.
    child.stdin.on('error', () => undefined);

    child.on('error', (err) => {
      clearTimeout(timeout);
      reject(err);
    });

    child.on('close', (code) => {
      clearTimeout(timeout);
      if (code !== 0 && !stdout.trim()) {
        reject(new Error(`Moteur Python arrêté (code ${String(code)}) : ${stderr.trim()}`));
        return;
      }
      try {
        const parsed = JSON.parse(stdout) as EngineCallResult;
        resolve(parsed);
      } catch (err) {
        reject(new Error(`Réponse moteur JSON invalide : ${err instanceof Error ? err.message : String(err)}`));
      }
    });

    child.stdin.write(JSON.stringify(payload));
    child.stdin.end();
  });
}

// ---------------------------------------------------------------------------
// Local-first SQLite Persistence (matches backend/persistence/__init__.py)
// ---------------------------------------------------------------------------
const db = new DatabaseSync(DB_PATH);
db.exec('PRAGMA foreign_keys = ON;');

function utcNowIso(): string {
  return new Date().toISOString();
}

function runMigrations(): void {
  db.exec(`
    CREATE TABLE IF NOT EXISTS schema_migrations (
      version INTEGER PRIMARY KEY,
      name TEXT NOT NULL,
      applied_at TEXT NOT NULL
    );
  `);

  const appliedRows = db.prepare('SELECT version FROM schema_migrations').all();
  const appliedVersions = new Set(appliedRows.map((row) => Number(row.version)));

  if (!appliedVersions.has(1)) {
    db.exec(`
      CREATE TABLE IF NOT EXISTS projects (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        root_path TEXT NOT NULL,
        source_language TEXT,
        target_language TEXT,
        description TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS project_files (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        relative_path TEXT NOT NULL,
        detected_language TEXT,
        content_sha256 TEXT NOT NULL,
        size_bytes INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
        UNIQUE (project_id, relative_path)
      );

      CREATE TABLE IF NOT EXISTS translation_jobs (
        id TEXT PRIMARY KEY,
        project_id TEXT,
        source_language TEXT NOT NULL,
        target_language TEXT NOT NULL,
        file_path TEXT,
        status TEXT NOT NULL,
        ai_enabled INTEGER NOT NULL DEFAULT 0,
        error_message TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
      );

      CREATE TABLE IF NOT EXISTS translation_reports (
        id TEXT PRIMARY KEY,
        job_id TEXT NOT NULL,
        summary TEXT NOT NULL,
        diagnostics_json TEXT NOT NULL DEFAULT '[]',
        syntax_valid INTEGER,
        functional_valid INTEGER,
        created_at TEXT NOT NULL,
        FOREIGN KEY (job_id) REFERENCES translation_jobs(id) ON DELETE CASCADE
      );

      CREATE TABLE IF NOT EXISTS language_configurations (
        language_id TEXT PRIMARY KEY,
        enabled INTEGER NOT NULL DEFAULT 1,
        config_json TEXT NOT NULL DEFAULT '{}',
        updated_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS application_settings (
        key TEXT PRIMARY KEY,
        value_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
    `);

    db.prepare(
      'INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)'
    ).run(1, 'initial_schema', utcNowIso());
  }

  const defaults: Record<string, unknown> = {
    theme: 'system',
    ai_enabled: false,
    ai_provider: 'disabled',
    ai_model: '',
    ai_endpoint: '',
    ai_history: true,
    ai_timeout_seconds: 300,
    allow_remote_ai: false,
    locale: 'fr',
    // Off by default: the only outgoing call besides a remote AI, and only once the user turns it on.
    update_check_automatic: false,
  };
  const insertDefault = db.prepare(`
    INSERT OR IGNORE INTO application_settings (key, value_json, updated_at)
    VALUES (?, ?, ?)
  `);
  for (const [key, value] of Object.entries(defaults)) {
    insertDefault.run(key, JSON.stringify(value), utcNowIso());
  }
}

runMigrations();

// ---------------------------------------------------------------------------
// Security Helpers (strict path confinement matching backend/projects)
// ---------------------------------------------------------------------------
function validateSafeRelativePath(candidate: string): string | null {
  const trimmed = candidate.trim();
  if (!trimmed || trimmed.includes('\0')) {
    return null;
  }
  if (trimmed.startsWith('/') || trimmed.startsWith('\\') || /^[a-zA-Z]:/.test(trimmed)) {
    return null;
  }
  const segments = trimmed.split(/[\\/]+/);
  if (segments.some((segment) => segment === '..')) {
    return null;
  }
  const resolved = path.resolve(WORKSPACE_ROOT, trimmed);
  const rootPrefix = WORKSPACE_ROOT + path.sep;
  if (resolved !== WORKSPACE_ROOT && !resolved.startsWith(rootPrefix)) {
    return null;
  }
  const relative = path.relative(WORKSPACE_ROOT, resolved);
  return relative || '.';
}

// ---------------------------------------------------------------------------
// Zod Request Validation Schemas
// ---------------------------------------------------------------------------
const createProjectSchema = z.object({
  name: z.string().trim().min(1).max(120),
  root_path: z.string().trim().min(1).max(500),
  source_language: z.string().trim().max(50).nullable().optional(),
  target_language: z.string().trim().max(50).nullable().optional(),
  description: z.string().trim().max(1000).optional().default(''),
});

const analyzeSchema = z.object({
  source_language: z.string().trim().min(1).max(50),
  file_path: z.string().trim().min(1).max(500).optional().default('untitled'),
  content: z.string().max(500_000).optional().default(''),
  include_semantics: z.boolean().optional().default(true),
});

const previewTranslationSchema = z.object({
  source_language: z.string().trim().min(1).max(50),
  target_language: z.string().trim().min(1).max(50),
  file_path: z.string().trim().min(1).max(500).optional().default('untitled'),
  content: z.string().max(500_000).optional().default(''),
  use_ai: z.boolean().optional().default(false),
  project_id: z.string().uuid().nullable().optional(),
});

const settingsUpdateSchema = z.object({
  theme: z.enum(['system', 'light', 'dark']).optional(),
  ai_enabled: z.boolean().optional(),
  ai_provider: z.enum(['disabled', 'ollama', 'compatible']).optional(),
  ai_model: z.string().trim().max(200).optional(),
  ai_endpoint: z
    .string()
    .trim()
    .max(500)
    .refine((value) => value === '' || /^https?:\/\/[^\s@]+$/i.test(value), 'adresse http(s) sans identifiant attendue')
    .optional(),
  ai_history: z.boolean().optional(),
  ai_timeout_seconds: z.number().int().min(10).max(3600).optional(),
  allow_remote_ai: z.boolean().optional(),
  locale: z.enum(['fr', 'en']).optional(),
  update_check_automatic: z.boolean().optional(),
});

function readSettings(): Record<string, unknown> {
  const rows = db.prepare('SELECT key, value_json FROM application_settings').all();
  const result: Record<string, unknown> = {};
  for (const row of rows) {
    // The result of the last update check is state, not a preference: it has its own route.
    if (row.key === 'update_last_check') continue;
    result[String(row.key)] = JSON.parse(String(row.value_json));
  }
  // Placeholder providers of earlier versions never worked: they mean "disabled".
  if (!['ollama', 'compatible'].includes(String(result.ai_provider))) result.ai_provider = 'disabled';
  return result;
}

// ---------------------------------------------------------------------------
// Express App & /api/v1 Thin Gateway Router
// ---------------------------------------------------------------------------
const app = express();
app.disable('x-powered-by');

app.use((_req: Request, res: Response, next: NextFunction) => {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'same-origin');
  res.setHeader('X-Frame-Options', 'SAMEORIGIN');
  next();
});
// Before anything reads the request body.
app.use(accessGuard(ACCESS.token));
app.use(express.json({ limit: '1mb' }));

const api = express.Router();

api.get('/health', async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const capsRes = await callPythonEngine('capabilities');
    const caps = capsRes.body;
    const settings = readSettings();
    const projectCountRow = db.prepare('SELECT COUNT(*) AS count FROM projects').get();
    const jobCountRow = db.prepare('SELECT COUNT(*) AS count FROM translation_jobs').get();
    res.json({
      status: 'ok',
      service: 'codetranslator-express-gateway',
      engine_source_of_truth: 'python3 -m engine.cli',
      fastapi_reference: 'backend/api/app.py',
      engine_version: String(caps.engine_version ?? 'unknown'),
      ir_schema_version: String(caps.ir_schema_version ?? 'unknown'),
      phase: '4',
      persistence: {
        engine: 'sqlite',
        ready: true,
        projects_count: Number(projectCountRow?.count ?? 0),
        jobs_count: Number(jobCountRow?.count ?? 0),
      },
      ai_enabled: Boolean(settings.ai_enabled),
      ai_provider: String(settings.ai_provider ?? 'disabled'),
      sandbox_isolation_available: caps.supports_sandbox_execution === true,
      network_calls_allowed: (settings.ai_enabled === true && settings.allow_remote_ai === true) || settings.update_check_automatic === true,
    });
  } catch (err) {
    next(err);
  }
});

api.get('/languages', async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const out = await callPythonEngine('languages');
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

api.get('/languages/compatibility', async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const out = await callPythonEngine('compatibility');
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

api.get('/translation/capabilities', async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const out = await callPythonEngine('capabilities');
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

api.post('/translation/analyze', async (req: Request, res: Response, next: NextFunction) => {
  const parsed = analyzeSchema.safeParse(req.body);
  if (!parsed.success) {
    res.status(422).json({
      error: 'Requête d’analyse invalide.',
      details: parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`),
    });
    return;
  }

  const safeFilePath = validateSafeRelativePath(parsed.data.file_path);
  if (!safeFilePath) {
    res.status(400).json({
      error: 'Chemin de fichier refusé par la politique de sécurité.',
      code: 'PATH_SECURITY_ERROR',
    });
    return;
  }

  try {
    const out = await callPythonEngine('analyze', {
      ...parsed.data,
      file_path: safeFilePath,
    });
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

api.post('/translation/preview', async (req: Request, res: Response, next: NextFunction) => {
  const parsed = previewTranslationSchema.safeParse(req.body);
  if (!parsed.success) {
    res.status(422).json({
      error: 'Requête de traduction invalide.',
      details: parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`),
    });
    return;
  }

  const safeFilePath = validateSafeRelativePath(parsed.data.file_path);
  if (!safeFilePath) {
    res.status(400).json({
      error: 'Chemin de fichier refusé par la politique de sécurité.',
      code: 'PATH_SECURITY_ERROR',
    });
    return;
  }

  try {
    const out = await callPythonEngine('translate', {
      ...parsed.data,
      file_path: safeFilePath,
      use_ai: false,
    });

    const jobId = crypto.randomUUID();
    const now = utcNowIso();
    const status = String(out.body.status ?? 'error');
    const message = String(out.body.message ?? '');
    const validation = out.body.validation as { syntax_valid?: boolean | null; functional_valid?: boolean | null } | null;

    db.prepare(`
      INSERT INTO translation_jobs (
        id, project_id, source_language, target_language,
        file_path, status, ai_enabled, error_message, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      jobId,
      parsed.data.project_id ?? null,
      parsed.data.source_language,
      parsed.data.target_language,
      safeFilePath,
      status,
      0,
      status === 'completed' ? null : message,
      now,
      now
    );

    db.prepare(`
      INSERT INTO translation_reports (
        id, job_id, summary, diagnostics_json, syntax_valid, functional_valid, created_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?)
    `).run(
      crypto.randomUUID(),
      jobId,
      message,
      JSON.stringify(out.body.diagnostics ?? []),
      validation?.syntax_valid === true ? 1 : validation?.syntax_valid === false ? 0 : null,
      validation?.functional_valid === true ? 1 : validation?.functional_valid === false ? 0 : null,
      now
    );

    res.status(out.http_status).json({
      job_id: jobId,
      file_path: safeFilePath,
      ...out.body,
    });
  } catch (err) {
    next(err);
  }
});

/**
 * Source → target correspondences (contract translation-mapping 1.0.0, Phase UI 2). Read-only: the
 * engine translates the code again while following its generator; nothing is written to the history.
 */
api.post('/translation/mapping', async (req: Request, res: Response, next: NextFunction) => {
  const parsed = previewTranslationSchema.safeParse(req.body);
  if (!parsed.success) {
    res.status(422).json({
      error: 'Requête de correspondances invalide.',
      details: parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`),
    });
    return;
  }
  const safeFilePath = validateSafeRelativePath(parsed.data.file_path);
  if (!safeFilePath) {
    res.status(400).json({
      error: 'Chemin de fichier refusé par la politique de sécurité.',
      code: 'PATH_SECURITY_ERROR',
    });
    return;
  }
  try {
    const out = await callPythonEngine('translation_mapping', {
      source_language: parsed.data.source_language,
      target_language: parsed.data.target_language,
      file_path: safeFilePath,
      content: parsed.data.content,
    });
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

// ---------------------------------------------------------------------------
// Imported projects (Phase 2). All logic lives in engine/project (Python).
// ---------------------------------------------------------------------------
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const PROJECT_LIMITS = { timeoutMs: 180_000, maxChars: 64 * 1024 * 1024 };
const runningTranslations = new Set<string>();

function isImported(id: string): boolean {
  return UUID.test(id) && fs.existsSync(path.join(WORKSPACE_ROOT, id, 'project.json'));
}

function callProject(action: string, id: string, payload: Record<string, unknown> = {}): Promise<EngineCallResult> {
  return callPythonEngine(
    action,
    { ...payload, project_id: id, workspace_root: WORKSPACE_ROOT, allowed_roots: IMPORT_ROOTS },
    action === 'project_translate' ? { ...PROJECT_LIMITS, timeoutMs: 15 * 60_000 } : PROJECT_LIMITS
  );
}

function refuseRemote(res: Response): void {
  res.status(403).json({
    error: 'L’accès aux dossiers locaux est réservé à l’ordinateur qui exécute CodeTranslator.',
    code: 'LOCAL_ONLY',
  });
}

function recordImport(id: string, body: Record<string, unknown>): void {
  const project = body.project as {
    name: string;
    source_language: string;
    target_language: string;
    origin: { type: string; location: string };
    files: Array<{ path: string; language: string | null; sha256: string | null; size: number }>;
  };
  const now = utcNowIso();
  db.exec('BEGIN');
  try {
    db.prepare(`
      INSERT INTO projects (id, name, root_path, source_language, target_language, description, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      id,
      project.name.slice(0, 120),
      id,
      project.source_language,
      project.target_language,
      `${project.origin.type} : ${project.origin.location}`,
      now,
      now
    );
    const insert = db.prepare(`
      INSERT INTO project_files (id, project_id, relative_path, detected_language, content_sha256, size_bytes, created_at)
      VALUES (?, ?, ?, ?, ?, ?, ?)
    `);
    for (const file of project.files) {
      insert.run(crypto.randomUUID(), id, file.path, file.language, file.sha256 ?? '', file.size, now);
    }
    db.exec('COMMIT');
  } catch (err) {
    db.exec('ROLLBACK');
    fs.rmSync(path.join(WORKSPACE_ROOT, id), { recursive: true, force: true });
    throw err;
  }
}

async function importProject(res: Response, payload: Record<string, unknown>): Promise<void> {
  const id = crypto.randomUUID();
  const out = await callProject('project_import', id, payload);
  if (out.http_status !== 200) {
    res.status(out.http_status).json(out.body);
    return;
  }
  recordImport(id, out.body);
  res.status(201).json({ id });
}

const importSchema = z.object({
  kind: z.enum(['local', 'git', 'github', 'demo']),
  path: z.string().trim().max(1000).optional(),
  url: z.string().trim().max(500).optional(),
  ref: z.string().trim().max(200).optional(),
  demo: z.string().trim().max(100).optional(),
  confirm_download: z.boolean().optional(),
  name: z.string().trim().max(120).optional(),
  target_language: z.enum(['python', 'typescript', 'javascript', 'java', 'cpp', 'rust', 'kotlin']).nullable().optional(),
  options: z.object({ excluded_dirs: z.array(z.string().max(100)).max(100).optional() }).optional(),
});

api.get('/projects/demos', async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const out = await callPythonEngine('project_demos');
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

api.post('/projects/import', async (req: Request, res: Response, next: NextFunction) => {
  const parsed = importSchema.safeParse(req.body);
  if (!parsed.success) {
    res.status(422).json({
      error: 'Requête d’import invalide.',
      details: parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`),
    });
    return;
  }
  if ((parsed.data.kind === 'local' || parsed.data.kind === 'git') && !isLocalRequest(req)) {
    refuseRemote(res);
    return;
  }
  try {
    await importProject(res, parsed.data);
  } catch (err) {
    next(err);
  }
});

api.post(
  '/projects/import/zip',
  express.raw({ type: 'application/zip', limit: MAX_ARCHIVE_BYTES }),
  async (req: Request, res: Response, next: NextFunction) => {
    const query = z
      .object({
        name: z.string().trim().max(200).optional(),
        target_language: z.enum(['python', 'typescript', 'javascript', 'java', 'cpp', 'rust', 'kotlin']).optional(),
        excluded_dirs: z.string().max(5000).optional(),
      })
      .safeParse(req.query);
    if (!query.success || !Buffer.isBuffer(req.body) || req.body.length === 0) {
      res.status(422).json({ error: 'Envoyez une archive ZIP non vide (Content-Type application/zip).' });
      return;
    }
    const temporary = path.join(WORKSPACE_ROOT, `.upload-${crypto.randomUUID()}.zip`);
    try {
      fs.writeFileSync(temporary, req.body, { flag: 'wx' });
      await importProject(res, {
        kind: 'zip',
        archive_path: temporary,
        archive_name: query.data.name,
        target_language: query.data.target_language,
        options: query.data.excluded_dirs === undefined ? undefined : { excluded_dirs: query.data.excluded_dirs.split(',') },
      });
    } catch (err) {
      next(err);
    } finally {
      fs.rmSync(temporary, { force: true });
    }
  }
);

for (const [route, action] of [
  ['comparison', 'project_compare'],
  ['diff', 'project_diff'],
  ['report', 'project_report'],
  ['validation', 'project_validation'],
] as const) {
  api.get(`/projects/:id/${route}`, async (req: Request, res: Response, next: NextFunction) => {
    try {
      const out = await callProject(action, String(req.params.id), { path: String(req.query.path ?? '') });
      res.status(out.http_status).json(out.body);
    } catch (err) {
      next(err);
    }
  });
}

api.get('/projects/:id/overview', async (req: Request, res: Response, next: NextFunction) => {
  const id = String(req.params.id);
  try {
    const out = await callProject('project_overview', id);
    res.status(out.http_status).json({ ...out.body, running: runningTranslations.has(id) });
  } catch (err) {
    next(err);
  }
});

/** Read directly: this route is polled, and the engine writes the file atomically. */
api.get('/projects/:id/progress', (req: Request, res: Response) => {
  const id = String(req.params.id);
  if (!isImported(id)) {
    res.status(404).json({ error: 'Projet introuvable.' });
    return;
  }
  const file = path.join(WORKSPACE_ROOT, id, 'progress.json');
  const progress = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf-8')) : null;
  res.json({ progress, running: runningTranslations.has(id) });
});

api.post('/projects/:id/analyze', async (req: Request, res: Response, next: NextFunction) => {
  const id = String(req.params.id);
  const parsed = z.object({ target_language: z.enum(['python', 'typescript', 'javascript', 'java', 'cpp', 'rust', 'kotlin']).optional() }).safeParse(req.body ?? {});
  if (!parsed.success) {
    res.status(422).json({ error: 'Langage cible invalide.' });
    return;
  }
  if (runningTranslations.has(id)) {
    res.status(409).json({ error: 'Une traduction est en cours.', code: 'BUSY' });
    return;
  }
  runningTranslations.add(id); // the snapshot state must not change under a running translation
  try {
    const out = await callProject('project_analyze', id, parsed.data);
    if (out.http_status === 200) {
      const project = out.body.project as { source_language: string; target_language: string };
      db.prepare('UPDATE projects SET source_language = ?, target_language = ?, updated_at = ? WHERE id = ?').run(
        project.source_language,
        project.target_language,
        utcNowIso(),
        id
      );
    }
    res.status(out.http_status).json(out.http_status === 200 ? { id } : out.body);
  } catch (err) {
    next(err);
  } finally {
    runningTranslations.delete(id);
  }
});

/** True when the translation contains code proposed by an AI and accepted by the user. */
function usesAiCode(id: string): boolean {
  const file = path.join(WORKSPACE_ROOT, id, 'translation.json');
  if (!fs.existsSync(file)) return false;
  const { files } = JSON.parse(fs.readFileSync(file, 'utf-8')) as { files: Array<{ supplement?: { origin?: string } }> };
  return files.some((item) => item.supplement?.origin === 'ai');
}

function recordProjectJob(id: string, status: string, message: string | null): void {
  const project = db.prepare('SELECT source_language, target_language FROM projects WHERE id = ?').get(id);
  if (!project) return;
  const now = utcNowIso();
  db.prepare(`
    INSERT INTO translation_jobs (
      id, project_id, source_language, target_language, file_path, status, ai_enabled, error_message, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
  `).run(crypto.randomUUID(), id, String(project.source_language), String(project.target_language), '(projet)', status, usesAiCode(id) ? 1 : 0, message, now, now);
}

api.post('/projects/:id/translate', (req: Request, res: Response) => {
  const id = String(req.params.id);
  if (!isImported(id)) {
    res.status(404).json({ error: 'Projet introuvable.' });
    return;
  }
  if (runningTranslations.has(id)) {
    res.status(409).json({ error: 'Une traduction est déjà en cours.', code: 'BUSY' });
    return;
  }
  fs.rmSync(path.join(WORKSPACE_ROOT, id, 'cancel'), { force: true }); // left by a killed run
  runningTranslations.add(id);
  // Answer at once; the client follows /progress.
  callProject('project_translate', id, { resume: req.body?.resume === true })
    .then((out) => {
      const status = String(out.body.status ?? out.body.state ?? 'error');
      recordProjectJob(id, status, out.http_status === 200 ? null : String(out.body.error ?? 'Erreur moteur'));
    })
    .catch((err: Error) => {
      console.error('Project translation failed:', err.message);
      recordProjectJob(id, 'error', 'La traduction du projet a été interrompue.');
    })
    .finally(() => runningTranslations.delete(id));
  res.status(202).json({ id, state: 'running' });
});

api.post('/projects/:id/cancel', async (req: Request, res: Response, next: NextFunction) => {
  const id = String(req.params.id);
  if (!runningTranslations.has(id)) {
    res.status(409).json({ error: 'Aucune traduction en cours.', code: 'NOT_RUNNING' });
    return;
  }
  try {
    const out = await callProject('project_cancel', id);
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

// ---------------------------------------------------------------------------
// Sandboxed validation (Phase 3). This server never runs imported code itself.
// ---------------------------------------------------------------------------
const VALIDATION_LIMITS = { timeoutMs: 30 * 60_000, maxChars: 64 * 1024 * 1024 };
let validationRunning = false;

api.get('/sandbox', async (_req: Request, res: Response, next: NextFunction) => {
  try {
    const out = await callPythonEngine('project_sandbox');
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

const casesSchema = z
  .array(z.object({ path: z.string().max(500).optional(), function: z.string().max(200), args: z.array(z.unknown()).max(50) }))
  .max(200)
  .optional();
const validateSchema = z.object({ confirm_execution: z.literal(true), cases: casesSchema });

/** Shared refusals: running code is reserved to the local user, one validation at a time. */
function refuseExecution(req: Request, res: Response): boolean {
  if (!isLocalRequest(req)) {
    res.status(403).json({
      error: 'L’exécution de code est réservée à l’ordinateur qui exécute CodeTranslator.',
      code: 'LOCAL_ONLY',
    });
    return true;
  }
  if (validationRunning) {
    res.status(409).json({ error: 'Une validation est déjà en cours.', code: 'BUSY' });
    return true;
  }
  return false;
}

api.post('/projects/:id/validate', (req: Request, res: Response) => {
  const id = String(req.params.id);
  if (refuseExecution(req, res)) return;
  const parsed = validateSchema.safeParse(req.body);
  if (!parsed.success) {
    res.status(422).json({
      error: 'Confirmez l’exécution et vérifiez la liste des appels.',
      details: parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`),
    });
    return;
  }
  if (!isImported(id)) {
    res.status(404).json({ error: 'Projet introuvable.' });
    return;
  }
  if (runningTranslations.has(id)) {
    res.status(409).json({ error: 'Une opération est en cours sur ce projet.', code: 'BUSY' });
    return;
  }
  fs.rmSync(path.join(WORKSPACE_ROOT, id, 'cancel'), { force: true });
  runningTranslations.add(id);
  validationRunning = true;
  validationErrors.delete(id);
  callPythonEngine(
    'project_validate',
    { ...parsed.data, project_id: id, workspace_root: WORKSPACE_ROOT, allowed_roots: IMPORT_ROOTS },
    VALIDATION_LIMITS
  )
    .then((out) => {
      if (out.http_status !== 200) validationErrors.set(id, String(out.body.error ?? 'Erreur moteur'));
    })
    .catch((err: Error) => {
      console.error('Validation failed:', err.message);
      validationErrors.set(id, 'La validation a été interrompue.');
    })
    .finally(() => {
      runningTranslations.delete(id);
      validationRunning = false;
    });
  res.status(202).json({ id, state: 'running' });
});

const validationErrors = new Map<string, string>();

api.get('/projects/:id/validation-progress', (req: Request, res: Response) => {
  const id = String(req.params.id);
  if (!isImported(id)) {
    res.status(404).json({ error: 'Projet introuvable.' });
    return;
  }
  const file = path.join(WORKSPACE_ROOT, id, 'validation_progress.json');
  const progress = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf-8')) : null;
  res.json({ progress, running: runningTranslations.has(id), error: validationErrors.get(id) ?? null });
});

// ---------------------------------------------------------------------------
// Optional assistance (Phase 4). All rules live in `ai/` (Python).
// ---------------------------------------------------------------------------
const AI_LIMITS = { timeoutMs: 2 * 60 * 60_000, maxChars: 64 * 1024 * 1024 };
const aiErrors = new Map<string, string>();

function refuseAi(res: Response): void {
  res.status(403).json({
    error: 'L’assistance IA est réservée à l’ordinateur qui exécute CodeTranslator.',
    code: 'LOCAL_ONLY',
  });
}

function callAi(action: string, id: string | null, payload: Record<string, unknown> = {}): Promise<EngineCallResult> {
  return callPythonEngine(
    action,
    { settings: readSettings(), ...payload, project_id: id, workspace_root: WORKSPACE_ROOT, allowed_roots: IMPORT_ROOTS },
    AI_LIMITS
  );
}

/** State of the providers, for the stored settings or for the ones being edited. */
api.post('/ai/status', async (req: Request, res: Response, next: NextFunction) => {
  if (!isLocalRequest(req)) {
    refuseAi(res);
    return;
  }
  const parsed = settingsUpdateSchema.safeParse(req.body ?? {});
  if (!parsed.success) {
    res.status(422).json({ error: 'Paramètres IA invalides : vérifiez l’adresse du service.' });
    return;
  }
  try {
    const out = await callAi('ai_status', null, { settings: { ...readSettings(), ...parsed.data } });
    res.status(out.http_status).json({ ...out.body, key_present: Boolean(process.env[AI_KEY_NAME]) });
  } catch (err) {
    next(err);
  }
});

const aiRequestSchema = z.object({
  kind: z.enum(['translate', 'fix', 'explain']).optional(),
  path: z.string().max(1000).optional(),
  request_id: z.string().regex(/^[0-9a-f]{32}$/).optional(),
  based_on: z.string().regex(/^[0-9a-f]{32}$/).optional(),
  confirm_remote: z.string().max(64).optional(),
  accept_differences: z.boolean().optional(),
});

const AI_ROUTES = ['overview', 'record', 'prepare', 'run', 'accept', 'refuse', 'rollback', 'clear'] as const;
api.post('/projects/:id/ai/:action', async (req: Request, res: Response, next: NextFunction) => {
  const id = String(req.params.id);
  const action = AI_ROUTES.find((name) => name === req.params.action);
  if (!isLocalRequest(req)) {
    refuseAi(res);
    return;
  }
  const parsed = aiRequestSchema.safeParse(req.body ?? {});
  if (!action || !isImported(id) || !parsed.success) {
    res.status(parsed.success ? 404 : 422).json({ error: parsed.success ? 'Projet ou action introuvable.' : 'Demande IA invalide.' });
    return;
  }
  const readOnly = action === 'overview' || action === 'record';
  if (!readOnly && runningTranslations.has(id)) {
    res.status(409).json({ error: 'Une opération est en cours sur ce projet.', code: 'BUSY' });
    return;
  }
  if (action === 'run') {
    if (refuseExecution(req, res)) return; // the proposal is then run in the sandbox
    fs.rmSync(path.join(WORKSPACE_ROOT, id, 'cancel'), { force: true });
    runningTranslations.add(id);
    validationRunning = true;
    aiErrors.delete(id);
    callAi('ai_run', id, parsed.data)
      .then((out) => {
        if (out.http_status !== 200) aiErrors.set(id, String(out.body.error ?? 'Erreur de l’assistance'));
      })
      .catch((err: Error) => {
        console.error('AI request failed:', err.message);
        aiErrors.set(id, 'La demande à l’IA a été interrompue.');
      })
      .finally(() => {
        runningTranslations.delete(id);
        validationRunning = false;
      });
    res.status(202).json({ id, state: 'running' });
    return;
  }
  if (!readOnly) runningTranslations.add(id);
  try {
    const out = await callAi(`ai_${action}`, id, parsed.data);
    res.status(out.http_status).json(action === 'overview' ? { ...out.body, running: runningTranslations.has(id) } : out.body);
  } catch (err) {
    next(err);
  } finally {
    if (!readOnly) runningTranslations.delete(id);
  }
});

api.get('/projects/:id/ai-progress', (req: Request, res: Response) => {
  const id = String(req.params.id);
  if (!isImported(id)) {
    res.status(404).json({ error: 'Projet introuvable.' });
    return;
  }
  const file = path.join(WORKSPACE_ROOT, id, 'ai_progress.json');
  const progress = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf-8')) : null;
  res.json({ progress, running: runningTranslations.has(id), error: aiErrors.get(id) ?? null });
});

api.post('/validation/snippet', async (req: Request, res: Response, next: NextFunction) => {
  if (refuseExecution(req, res)) return;
  const parsed = validateSchema
    .extend({
      source_language: z.enum(['python', 'typescript', 'javascript', 'c', 'cpp', 'ruby', 'perl', 'java', 'php', 'r', 'matlab', 'csharp']),
      target_language: z.enum(['python', 'typescript', 'javascript', 'java', 'cpp', 'rust', 'kotlin']),
      content: z.string().min(1).max(500_000),
    })
    .safeParse(req.body);
  if (!parsed.success) {
    res.status(422).json({ error: 'Requête de validation invalide.' });
    return;
  }
  validationRunning = true;
  const abort = new AbortController();
  res.on('close', () => abort.abort()); // leaving the page stops the run
  try {
    const out = await callPythonEngine('project_snippet', parsed.data, { ...VALIDATION_LIMITS, signal: abort.signal });
    res.status(out.http_status).json(out.body);
  } catch (err) {
    if (!abort.signal.aborted) next(err);
  } finally {
    validationRunning = false;
  }
});

api.post('/projects/:id/export', async (req: Request, res: Response, next: NextFunction) => {
  const destination = typeof req.body?.destination === 'string' ? req.body.destination.trim() : '';
  if (destination && !isLocalRequest(req)) {
    refuseRemote(res);
    return;
  }
  if (runningTranslations.has(String(req.params.id))) {
    res.status(409).json({ error: 'Attendez la fin de la traduction.', code: 'BUSY' });
    return;
  }
  try {
    const out = await callProject('project_export', String(req.params.id), { destination });
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

api.get('/projects/:id/export.zip', (req: Request, res: Response) => {
  const id = String(req.params.id);
  const archive = path.join(WORKSPACE_ROOT, id, 'export.zip');
  if (!isImported(id) || !fs.existsSync(archive)) {
    res.status(404).json({ error: 'Exportez d’abord le projet.' });
    return;
  }
  const last = JSON.parse(fs.readFileSync(path.join(WORKSPACE_ROOT, id, 'last_export.json'), 'utf-8')) as { name: string };
  res.download(archive, `${last.name}.zip`, { dotfiles: 'allow' });
});

api.get('/projects', (_req: Request, res: Response) => {
  const rows = db
    .prepare(`
      SELECT p.*,
        (SELECT COUNT(*) FROM project_files f WHERE f.project_id = p.id) AS files_count
      FROM projects p
      ORDER BY p.updated_at DESC
    `)
    .all();
  res.json({ projects: rows.map((row) => ({ ...row, imported: isImported(String(row.id)) })) });
});

api.post('/projects', (req: Request, res: Response) => {
  const parsed = createProjectSchema.safeParse(req.body);
  if (!parsed.success) {
    res.status(422).json({
      error: 'Requête invalide.',
      details: parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`),
    });
    return;
  }

  const safePath = validateSafeRelativePath(parsed.data.root_path);
  if (!safePath) {
    res.status(400).json({
      error: 'Chemin de projet refusé par la politique de sécurité (traversal, chemin absolu ou caractère interdit).',
      code: 'PATH_SECURITY_ERROR',
    });
    return;
  }

  const id = crypto.randomUUID();
  const now = utcNowIso();
  db.prepare(`
    INSERT INTO projects (
      id, name, root_path, source_language, target_language, description, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
  `).run(
    id,
    parsed.data.name,
    safePath,
    parsed.data.source_language ?? null,
    parsed.data.target_language ?? null,
    parsed.data.description,
    now,
    now
  );

  const created = db.prepare('SELECT * FROM projects WHERE id = ?').get(id);
  res.status(201).json({ ...created, files_count: 0 });
});

api.get('/projects/:id', (req: Request, res: Response) => {
  const id = String(req.params.id);
  const project = db.prepare('SELECT * FROM projects WHERE id = ?').get(id);
  if (!project) {
    res.status(404).json({ error: 'Projet introuvable.' });
    return;
  }
  const files = db
    .prepare('SELECT * FROM project_files WHERE project_id = ? ORDER BY relative_path ASC')
    .all(id);
  res.json({ ...project, files });
});

api.delete('/projects/:id', (req: Request, res: Response) => {
  const id = String(req.params.id);
  if (runningTranslations.has(id)) {
    res.status(409).json({ error: 'Annulez la traduction en cours avant de supprimer ce projet.', code: 'BUSY' });
    return;
  }
  const result = db.prepare('DELETE FROM projects WHERE id = ?').run(id);
  if (Number(result.changes) === 0) {
    res.status(404).json({ error: 'Projet introuvable.' });
    return;
  }
  if (isImported(id)) {
    // Only the application's own copy is removed, never the original project.
    fs.rmSync(path.join(WORKSPACE_ROOT, id), { recursive: true, force: true });
  }
  res.json({ deleted: true, id });
});

api.get('/history', (req: Request, res: Response) => {
  const limitRaw = Number(req.query.limit ?? 50);
  const safeLimit = Number.isFinite(limitRaw) ? Math.max(1, Math.min(200, Math.floor(limitRaw))) : 50;
  const rows = db
    .prepare('SELECT * FROM translation_jobs ORDER BY created_at DESC LIMIT ?')
    .all(safeLimit);
  res.json({ jobs: rows });
});

api.get('/settings', (_req: Request, res: Response) => {
  res.json({ settings: readSettings() });
});

api.put('/settings', (req: Request, res: Response) => {
  const parsed = settingsUpdateSchema.safeParse(req.body);
  if (!parsed.success) {
    res.status(422).json({
      error: 'Paramètres invalides.',
      details: parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`),
    });
    return;
  }

  const current = readSettings();
  const changesAi = Object.entries(parsed.data).some(([key, value]) => key.includes('ai') && value !== undefined && value !== current[key]);
  if (changesAi && !isLocalRequest(req)) {
    refuseAi(res);
    return;
  }
  const changesUpdates = parsed.data.update_check_automatic !== undefined && parsed.data.update_check_automatic !== current.update_check_automatic;
  if (changesUpdates && !isLocalRequest(req)) {
    res.status(403).json({ error: 'La vérification automatique se règle depuis l’ordinateur qui exécute CodeTranslator.', code: 'LOCAL_ONLY' });
    return;
  }

  const upsert = db.prepare(`
    INSERT INTO application_settings (key, value_json, updated_at)
    VALUES (?, ?, ?)
    ON CONFLICT(key) DO UPDATE SET
      value_json = excluded.value_json,
      updated_at = excluded.updated_at
  `);

  for (const [key, value] of Object.entries(parsed.data)) {
    if (value !== undefined) {
      upsert.run(key, JSON.stringify(value), utcNowIso());
    }
  }

  if (changesUpdates && parsed.data.update_check_automatic === true) setImmediate(() => void automaticUpdateCheck());
  res.json({ settings: readSettings() });
});

// ---------------------------------------------------------------------------
// Update check (server/updates.ts): one request to the public releases of swinux-Linux, nothing downloaded.
// ---------------------------------------------------------------------------
const UPDATE_URL = process.env.CODETRANSLATOR_UPDATE_URL || undefined;
let updateRun: Promise<UpdateCheck> | null = null;

function lastUpdateCheck(): UpdateCheck | null {
  const row = db.prepare("SELECT value_json FROM application_settings WHERE key = 'update_last_check'").get();
  if (!row) return null;
  try {
    return JSON.parse(String(row.value_json)) as UpdateCheck;
  } catch {
    return null;
  }
}

function updateState() {
  return {
    installed: installedRelease(__dirname),
    automatic: readSettings().update_check_automatic === true,
    interval_hours: 24,
    releases_page: RELEASES_PAGE,
    last_check: lastUpdateCheck(),
  };
}

function runUpdateCheck(automatic: boolean): Promise<UpdateCheck> {
  updateRun ??= checkForUpdates(installedRelease(__dirname), { url: UPDATE_URL, automatic })
    .then((result) => {
      db.prepare(`
        INSERT INTO application_settings (key, value_json, updated_at) VALUES ('update_last_check', ?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
      `).run(JSON.stringify(result), utcNowIso());
      return result;
    })
    .finally(() => {
      updateRun = null;
    });
  return updateRun;
}

async function automaticUpdateCheck(): Promise<void> {
  if (readSettings().update_check_automatic !== true) return;
  if (!isDue(lastUpdateCheck()?.checked_at, Date.now())) return;
  const result = await runUpdateCheck(true);
  if (result.status === 'update_available') console.log(`Mise à jour disponible : CodeTranslator ${result.latest?.version} (${result.latest?.release_url}).`);
}

api.get('/updates', (_req: Request, res: Response) => {
  res.json(updateState());
});

api.post('/updates/check', async (_req: Request, res: Response, next: NextFunction) => {
  try {
    await runUpdateCheck(false);
    res.json(updateState());
  } catch (err) {
    next(err);
  }
});

api.get('/ir/example', (_req: Request, res: Response) => {
  const examplePath = path.resolve(__dirname, 'shared/schemas/example_ir_module.json');
  if (!fs.existsSync(examplePath)) {
    res.status(404).json({ error: 'Exemple IR introuvable.' });
    return;
  }
  const content = fs.readFileSync(examplePath, 'utf-8');
  res.type('application/json').send(content);
});

api.post('/ir/validate', async (req: Request, res: Response, next: NextFunction) => {
  try {
    const out = await callPythonEngine('validate_ir', {
      document: req.body?.document ?? req.body,
    });
    res.status(out.http_status).json(out.body);
  } catch (err) {
    next(err);
  }
});

app.use('/api/v1', api);

app.use((err: Error, _req: Request, res: Response, _next: NextFunction) => {
  if ((err as { type?: string }).type === 'entity.too.large') {
    res.status(413).json({ error: 'Contenu trop volumineux.', code: 'PROJECT_TOO_LARGE' });
    return;
  }
  const status = (err as { status?: number }).status;
  if (status !== undefined && status >= 400 && status < 500) {
    res.status(status).json({ error: 'Requête mal formée.', code: 'BAD_REQUEST' });
    return;
  }
  console.error('Unhandled server error:', err.message);
  res.status(500).json({ error: 'Erreur interne du serveur local.' });
});

async function start(): Promise<void> {
  const server = http.createServer(app);
  if (process.env.NODE_ENV === 'production') {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get(/^(?!\/api\/).*/, (_req: Request, res: Response) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  } else {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: {
        middlewareMode: true,
        // Imported projects contain tsconfig.json files: watching them would reload the page.
        watch: process.env.DISABLE_HMR === 'true' ? null : { ignored: [`${WORKSPACE_ROOT}/**`] },
        // Reloading shares this server: on its own port, Vite would listen on every interface.
        ...(process.env.DISABLE_HMR === 'true' ? { ws: false as const } : { hmr: { server } }),
        fs: { allow: [path.join(__dirname, 'src'), path.join(__dirname, 'node_modules'), path.join(__dirname, 'index.html')] },
      },
      appType: 'spa',
    });
    app.use(developmentFiles, vite.middlewares);
  }

  server.listen(PORT, ACCESS.host, () => {
    console.log(`CodeTranslator : http://localhost:${PORT}`);
    // Automatic update check: only when turned on, at most once a day; a minute after start, then every hour
    // the server looks whether a day has passed. Timers never keep the process alive.
    const firstDelay = Number(process.env.CODETRANSLATOR_UPDATE_FIRST_CHECK_MS || 60_000);
    setTimeout(() => void automaticUpdateCheck(), firstDelay).unref();
    setInterval(() => void automaticUpdateCheck(), 60 * 60 * 1000).unref();
    if (ACCESS.token !== null) {
      console.warn(
        [
          `ATTENTION : le serveur est joignable depuis le réseau (CODETRANSLATOR_HOST=${ACCESS.host}).`,
          'Le trafic n’est pas chiffré. Qui possède le lien ci-dessous lit et modifie vos projets :',
          `  http://<adresse de cette machine>:${PORT}/?token=${ACCESS.token}`,
        ].join('\n')
      );
    }
  });
  server.on('error', (err) => {
    console.error(`Impossible d’écouter sur ${ACCESS.host}:${PORT} :`, err.message);
    process.exit(1);
  });
}

start().catch((err) => {
  console.error('Failed to start CodeTranslator server:', err);
  process.exit(1);
});

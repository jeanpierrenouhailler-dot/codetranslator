import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { fileURLToPath } from 'node:url';
import express, { type Request, type Response, type NextFunction } from 'express';
import { z } from 'zod';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT || 3000);
const DATA_DIR = path.resolve(__dirname, 'data');
const WORKSPACE_ROOT = path.resolve(DATA_DIR, 'workspaces');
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
  'validate_ir',
]);

interface EngineCallResult {
  http_status: number;
  body: Record<string, unknown>;
}

function callPythonEngine(action: string, payload: Record<string, unknown> = {}): Promise<EngineCallResult> {
  if (!ALLOWED_ENGINE_ACTIONS.has(action)) {
    return Promise.resolve({ http_status: 400, body: { error: `Action interdite : ${action}` } });
  }

  return new Promise((resolve, reject) => {
    const child = spawn('python3', ['-m', 'engine.cli', action], {
      cwd: __dirname,
      stdio: ['pipe', 'pipe', 'pipe'],
      shell: false,
    });

    const timeout = setTimeout(() => {
      child.kill('SIGKILL');
      reject(new Error('Délai dépassé lors de l’appel au moteur Python.'));
    }, 15_000);

    let stdout = '';
    let stderr = '';
    const MAX_BYTES = 2 * 1024 * 1024;

    child.stdout.on('data', (chunk: Buffer) => {
      stdout += chunk.toString('utf-8');
      if (stdout.length > MAX_BYTES) {
        child.kill('SIGKILL');
        reject(new Error('Réponse moteur trop volumineuse.'));
      }
    });
    child.stderr.on('data', (chunk: Buffer) => {
      stderr += chunk.toString('utf-8');
    });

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
    allow_remote_ai: false,
    locale: 'fr',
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
  ai_provider: z.enum(['disabled', 'local-stub', 'remote-opt-in']).optional(),
  allow_remote_ai: z.boolean().optional(),
  locale: z.enum(['fr', 'en']).optional(),
});

function readSettings(): Record<string, unknown> {
  const rows = db.prepare('SELECT key, value_json FROM application_settings').all();
  const result: Record<string, unknown> = {};
  for (const row of rows) {
    result[String(row.key)] = JSON.parse(String(row.value_json));
  }
  return result;
}

// ---------------------------------------------------------------------------
// Express App & /api/v1 Thin Gateway Router
// ---------------------------------------------------------------------------
const app = express();
app.disable('x-powered-by');
app.use(express.json({ limit: '1mb' }));

app.use((_req: Request, res: Response, next: NextFunction) => {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'same-origin');
  next();
});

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
      phase: '1',
      persistence: {
        engine: 'sqlite',
        ready: true,
        projects_count: Number(projectCountRow?.count ?? 0),
        jobs_count: Number(jobCountRow?.count ?? 0),
      },
      ai_enabled: Boolean(settings.ai_enabled),
      ai_provider: String(settings.ai_provider ?? 'disabled'),
      sandbox_isolation_available: false,
      network_calls_allowed: false,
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

api.get('/projects', (_req: Request, res: Response) => {
  const rows = db
    .prepare(`
      SELECT p.*,
        (SELECT COUNT(*) FROM project_files f WHERE f.project_id = p.id) AS files_count
      FROM projects p
      ORDER BY p.updated_at DESC
    `)
    .all();
  res.json({ projects: rows });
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
  const result = db.prepare('DELETE FROM projects WHERE id = ?').run(id);
  if (Number(result.changes) === 0) {
    res.status(404).json({ error: 'Projet introuvable.' });
    return;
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

  res.json({ settings: readSettings() });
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
  console.error('Unhandled server error:', err.message);
  res.status(500).json({ error: 'Erreur interne du serveur local.' });
});

async function start(): Promise<void> {
  if (process.env.NODE_ENV === 'production') {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get(/^(?!\/api\/).*/, (_req: Request, res: Response) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  } else {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`CodeTranslator Phase 1 gateway listening on http://0.0.0.0:${PORT}`);
  });
}

start().catch((err) => {
  console.error('Failed to start CodeTranslator server:', err);
  process.exit(1);
});

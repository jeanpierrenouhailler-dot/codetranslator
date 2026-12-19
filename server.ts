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
const ENGINE_VERSION = '0.1.0-phase0';
const IR_SCHEMA_VERSION = '0.1.0';
const DATA_DIR = path.resolve(__dirname, 'data');
const WORKSPACE_ROOT = path.resolve(DATA_DIR, 'workspaces');
const DB_PATH = process.env.CODETRANSLATOR_DB_PATH
  ? path.resolve(process.env.CODETRANSLATOR_DB_PATH)
  : path.resolve(DATA_DIR, 'codetranslator.sqlite');

fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });
fs.mkdirSync(WORKSPACE_ROOT, { recursive: true });

// ---------------------------------------------------------------------------
// Local-first SQLite Persistence (matches backend/persistence/__init__.py)
// ---------------------------------------------------------------------------
const db = new DatabaseSync(DB_PATH);
db.exec('PRAGMA foreign_keys = ON;');

function utcNowIso(): string {
  return new Date().toISOString();
}

function runMigrations(): number[] {
  db.exec(`
    CREATE TABLE IF NOT EXISTS schema_migrations (
      version INTEGER PRIMARY KEY,
      name TEXT NOT NULL,
      applied_at TEXT NOT NULL
    );
  `);

  const appliedRows = db.prepare('SELECT version FROM schema_migrations').all();
  const appliedVersions = new Set(appliedRows.map((row) => Number(row.version)));
  const executed: number[] = [];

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
    executed.push(1);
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

  return executed;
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
// Registered Language Connectors (honest Phase 0 maturity declarations)
// ---------------------------------------------------------------------------
const REGISTERED_LANGUAGES = [
  {
    language_id: 'demo-exp',
    display_name: 'Connecteur de démonstration (expérimental)',
    version: '0.1.0-exp',
    status: 'experimental',
    file_extensions: ['.ctdemo'],
    capabilities: {
      detection: true,
      syntax_analysis: false,
      semantic_analysis: false,
      to_ir: false,
      from_ir: false,
      validation: false,
    },
    external_dependencies: ['tree-sitter (prévu en Phase 1)'],
    limitations: [
      'Connecteur strictement expérimental destiné à valider le contrat de registre.',
      'Aucune analyse syntaxique, conversion IR ou génération de code implémentée.',
      'Ne doit pas être présenté comme un traducteur opérationnel.',
    ],
    conformance_verified: false,
  },
];

const COMPATIBILITY_MATRIX = [
  {
    source: 'python',
    target: 'typescript',
    status: 'unavailable',
    conformance_tests_passed: false,
    notes: 'Non implémenté en Phase 0 — aucun connecteur validé.',
  },
  {
    source: 'typescript',
    target: 'python',
    status: 'unavailable',
    conformance_tests_passed: false,
    notes: 'Non implémenté en Phase 0 — aucun connecteur validé.',
  },
  {
    source: 'demo-exp',
    target: 'python',
    status: 'unavailable',
    conformance_tests_passed: false,
    notes: 'Connecteur expérimental uniquement — suite de conformité non exécutée.',
  },
  {
    source: 'python',
    target: 'rust',
    status: 'unavailable',
    conformance_tests_passed: false,
    notes: 'Planifié après validation de la Phase 1.',
  },
];

// ---------------------------------------------------------------------------
// IR v0.1.0 Validation (mirrors engine/ir/validation.py)
// ---------------------------------------------------------------------------
interface IRDiagnostic {
  code: string;
  message: string;
  severity: 'info' | 'warning' | 'error' | 'fatal';
  source: string;
  hint?: string;
}

const VALID_TYPE_KINDS = new Set(['primitive', 'named', 'generic', 'union', 'optional', 'callable', 'unknown']);
const VALID_STMT_KINDS = new Set(['expression', 'assignment', 'return', 'condition', 'loop', 'exception', 'declaration', 'raw']);
const VALID_VISIBILITIES = new Set(['public', 'protected', 'private']);

function validateIrPayload(payload: unknown): { valid: boolean; diagnostics: IRDiagnostic[]; summary: Record<string, number> } {
  const diagnostics: IRDiagnostic[] = [];
  const summary: Record<string, number> = {
    dependencies: 0,
    imports: 0,
    types: 0,
    constants: 0,
    variables: 0,
    functions: 0,
    classes: 0,
  };

  if (typeof payload !== 'object' || payload === null || Array.isArray(payload)) {
    diagnostics.push({
      code: 'IR_ROOT_NOT_OBJECT',
      message: 'La racine du document IR doit être un objet JSON.',
      severity: 'error',
      source: 'ir',
    });
    return { valid: false, diagnostics, summary };
  }

  const obj = payload as Record<string, unknown>;
  for (const field of ['schema_version', 'id', 'name', 'path', 'provenance']) {
    if (!(field in obj) || obj[field] === undefined || obj[field] === null) {
      diagnostics.push({
        code: 'IR_MISSING_FIELD',
        message: `Champ obligatoire manquant : '${field}'.`,
        severity: 'error',
        source: 'ir',
      });
    }
  }

  if (obj.schema_version !== IR_SCHEMA_VERSION) {
    diagnostics.push({
      code: 'IR_UNSUPPORTED_VERSION',
      message: `Version de schéma IR attendue '${IR_SCHEMA_VERSION}', reçue '${String(obj.schema_version)}'.`,
      severity: 'error',
      source: 'ir',
      hint: 'Appliquer une migration de schéma avant validation.',
    });
  }

  if (typeof obj.path === 'string' && (!obj.path.trim() || obj.path.includes('\0'))) {
    diagnostics.push({
      code: 'IR_INVALID_PATH',
      message: 'Le chemin du module doit être non vide et sans octet nul.',
      severity: 'error',
      source: 'ir',
    });
  }

  const seenIds = new Set<string>();
  const recordId = (val: unknown, label: string): void => {
    if (typeof val !== 'string' || !val.trim()) {
      diagnostics.push({
        code: 'IR_EMPTY_ID',
        message: `Identifiant vide ou invalide pour ${label}.`,
        severity: 'error',
        source: 'ir',
      });
      return;
    }
    if (seenIds.has(val)) {
      diagnostics.push({
        code: 'IR_DUPLICATE_ID',
        message: `Identifiant dupliqué détecté : '${val}' (${label}).`,
        severity: 'error',
        source: 'ir',
      });
      return;
    }
    seenIds.add(val);
  };

  if (typeof obj.id === 'string') {
    recordId(obj.id, 'module');
  }

  if (typeof obj.provenance === 'object' && obj.provenance !== null) {
    const prov = obj.provenance as Record<string, unknown>;
    if (typeof prov.confidence === 'number' && (prov.confidence < 0 || prov.confidence > 1)) {
      diagnostics.push({
        code: 'IR_INVALID_CONFIDENCE',
        message: `La confiance de provenance doit être comprise entre 0.0 et 1.0 (reçu : ${prov.confidence}).`,
        severity: 'error',
        source: 'ir',
      });
    }
    if (prov.ai_assisted === true && !prov.ai_provider_id) {
      diagnostics.push({
        code: 'IR_MISSING_AI_PROVIDER',
        message: 'Un élément assisté par IA doit renseigner ai_provider_id pour la traçabilité.',
        severity: 'warning',
        source: 'ir',
      });
    }
  }

  const depIds = new Set<string>();
  if (Array.isArray(obj.dependencies)) {
    summary.dependencies = obj.dependencies.length;
    for (const dep of obj.dependencies) {
      if (dep && typeof dep === 'object') {
        const d = dep as Record<string, unknown>;
        recordId(d.id, 'dependency');
        if (typeof d.id === 'string') depIds.add(d.id);
      }
    }
  }

  if (Array.isArray(obj.imports)) {
    summary.imports = obj.imports.length;
    for (const imp of obj.imports) {
      if (imp && typeof imp === 'object') {
        const i = imp as Record<string, unknown>;
        recordId(i.id, 'import');
        if (typeof i.dependency_ref === 'string' && !depIds.has(i.dependency_ref)) {
          diagnostics.push({
            code: 'IR_BROKEN_REF',
            message: `L'import '${String(i.id)}' référence la dépendance absente '${i.dependency_ref}'.`,
            severity: 'error',
            source: 'ir',
          });
        }
      }
    }
  }

  if (Array.isArray(obj.types)) {
    summary.types = obj.types.length;
    for (const t of obj.types) {
      if (t && typeof t === 'object') {
        const tr = t as Record<string, unknown>;
        recordId(tr.id, 'type');
        if (typeof tr.kind === 'string' && !VALID_TYPE_KINDS.has(tr.kind)) {
          diagnostics.push({
            code: 'IR_INVALID_TYPE_KIND',
            message: `Genre de type invalide : '${tr.kind}'.`,
            severity: 'error',
            source: 'ir',
          });
        }
      }
    }
  }

  if (Array.isArray(obj.constants)) {
    summary.constants = obj.constants.length;
    for (const c of obj.constants) {
      if (c && typeof c === 'object') recordId((c as Record<string, unknown>).id, 'constant');
    }
  }

  if (Array.isArray(obj.variables)) {
    summary.variables = obj.variables.length;
    for (const v of obj.variables) {
      if (v && typeof v === 'object') recordId((v as Record<string, unknown>).id, 'variable');
    }
  }

  if (Array.isArray(obj.functions)) {
    summary.functions = obj.functions.length;
    for (const fn of obj.functions) {
      if (fn && typeof fn === 'object') {
        const f = fn as Record<string, unknown>;
        recordId(f.id, 'function');
        if (Array.isArray(f.parameters)) {
          for (const p of f.parameters) {
            if (p && typeof p === 'object') recordId((p as Record<string, unknown>).id, 'parameter');
          }
        }
        if (Array.isArray(f.body)) {
          for (const s of f.body) {
            if (s && typeof s === 'object') {
              const st = s as Record<string, unknown>;
              recordId(st.id, 'statement');
              if (typeof st.kind === 'string' && !VALID_STMT_KINDS.has(st.kind)) {
                diagnostics.push({
                  code: 'IR_INVALID_STMT_KIND',
                  message: `Genre d'instruction invalide : '${st.kind}'.`,
                  severity: 'error',
                  source: 'ir',
                });
              }
            }
          }
        }
      }
    }
  }

  if (Array.isArray(obj.classes)) {
    summary.classes = obj.classes.length;
    for (const cls of obj.classes) {
      if (cls && typeof cls === 'object') {
        const c = cls as Record<string, unknown>;
        recordId(c.id, 'class');
        if (Array.isArray(c.methods)) {
          for (const m of c.methods) {
            if (m && typeof m === 'object') {
              const mr = m as Record<string, unknown>;
              recordId(mr.id, 'method');
              if (typeof mr.visibility === 'string' && !VALID_VISIBILITIES.has(mr.visibility)) {
                diagnostics.push({
                  code: 'IR_INVALID_VISIBILITY',
                  message: `Visibilité de méthode invalide : '${mr.visibility}'.`,
                  severity: 'error',
                  source: 'ir',
                });
              }
            }
          }
        }
      }
    }
  }

  const hasErrors = diagnostics.some((d) => d.severity === 'error' || d.severity === 'fatal');
  return { valid: !hasErrors, diagnostics, summary };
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
// Express App & /api/v1 Router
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

api.get('/health', (_req: Request, res: Response) => {
  const settings = readSettings();
  const projectCountRow = db.prepare('SELECT COUNT(*) AS count FROM projects').get();
  const jobCountRow = db.prepare('SELECT COUNT(*) AS count FROM translation_jobs').get();
  res.json({
    status: 'ok',
    service: 'codetranslator-api-bridge',
    fastapi_reference: 'backend/api/app.py',
    engine_version: ENGINE_VERSION,
    ir_schema_version: IR_SCHEMA_VERSION,
    phase: '0',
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
});

api.get('/languages', (_req: Request, res: Response) => {
  res.json({
    languages: REGISTERED_LANGUAGES,
    note: 'Aucun langage n’est marqué comme conforme tant que la suite de tests de conformité n’est pas réussie.',
  });
});

api.get('/languages/compatibility', (_req: Request, res: Response) => {
  res.json({ matrix: COMPATIBILITY_MATRIX });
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

api.get('/translation/capabilities', (_req: Request, res: Response) => {
  res.json({
    engine_version: ENGINE_VERSION,
    ir_schema_version: IR_SCHEMA_VERSION,
    phase: 'Phase 0 — Fondations architecturales',
    supports_syntax_analysis: false,
    supports_semantic_analysis: false,
    supports_translation_preview: false,
    supports_full_project_translation: false,
    supports_sandbox_execution: false,
    ai_required: false,
    registered_languages: REGISTERED_LANGUAGES.length,
  });
});

api.post('/translation/analyze', (req: Request, res: Response) => {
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

  res.status(501).json({
    status: 'unavailable',
    source_language: parsed.data.source_language,
    file_path: safeFilePath,
    message:
      'L’analyse syntaxique Tree-sitter et la conversion vers IR ne sont pas encore opérationnelles en Phase 0. Aucun résultat simulé n’est retourné.',
    ir_module: null,
    diagnostics: [
      {
        code: 'CAPABILITY_UNAVAILABLE',
        severity: 'info',
        source: 'engine',
        message: `Analyse non disponible pour '${parsed.data.source_language}' (Phase 0).`,
      },
    ],
  });
});

api.post('/translation/preview', (req: Request, res: Response) => {
  const parsed = previewTranslationSchema.safeParse(req.body);
  if (!parsed.success) {
    res.status(422).json({
      error: 'Requête de prévisualisation invalide.',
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

  const jobId = crypto.randomUUID();
  const now = utcNowIso();
  const message = `Traduction de '${parsed.data.source_language}' vers '${parsed.data.target_language}' indisponible en Phase 0. Aucune traduction factice n’a été générée.`;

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
    'unavailable',
    0,
    message,
    now,
    now
  );

  res.status(501).json({
    job_id: jobId,
    status: 'unavailable',
    source_language: parsed.data.source_language,
    target_language: parsed.data.target_language,
    file_path: safeFilePath,
    translated_code: null,
    ai_used: false,
    message,
    diagnostics: [
      {
        code: 'TRANSLATION_UNAVAILABLE',
        severity: 'info',
        source: 'engine',
        message: 'Paire de langages non validée par les tests de conformité Phase 0.',
      },
    ],
  });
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

api.post('/ir/validate', (req: Request, res: Response) => {
  const result = validateIrPayload(req.body?.document ?? req.body);
  res.status(result.valid ? 200 : 422).json({
    schema_version: IR_SCHEMA_VERSION,
    ...result,
  });
});

app.use('/api/v1', api);

app.use((err: Error, _req: Request, res: Response, _next: NextFunction) => {
  console.error('Unhandled server error:', err.message);
  res.status(500).json({ error: 'Erreur interne du serveur local.' });
});

// ---------------------------------------------------------------------------
// Mount Vite middleware in dev or serve dist/ in production
// ---------------------------------------------------------------------------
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
    console.log(`CodeTranslator Phase 0 server listening on http://0.0.0.0:${PORT}`);
  });
}

start().catch((err) => {
  console.error('Failed to start CodeTranslator server:', err);
  process.exit(1);
});
